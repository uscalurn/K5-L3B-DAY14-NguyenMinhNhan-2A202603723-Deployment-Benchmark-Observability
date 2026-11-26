"""Collect actual Prometheus/Jaeger APIs and trace-correlated JSON logs."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import time
import urllib.parse
import urllib.request
import urllib.error

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "evidence"
COMPOSE = ["docker", "compose", "-p", "k5-day14-observability", "-f",
    str(ROOT / "06-lab-complete/benchmark-observability/production/docker-compose.yml")]


def get(url):
    with urllib.request.urlopen(url, timeout=15) as response:
        return json.load(response)


def save(name, value):
    (OUT / name).write_text(json.dumps(value, indent=2, ensure_ascii=False), encoding="utf-8")


def metrics():
    save("prometheus-targets.json", get("http://localhost:9090/api/v1/targets"))
    queries = {
        "p95_seconds": 'histogram_quantile(0.95, sum by (le) (rate(http_request_duration_seconds_bucket{job="agent",route="/ask"}[1m])))',
        "avg_seconds": 'sum(rate(http_request_duration_seconds_sum{job="agent",route="/ask"}[1m]))/sum(rate(http_request_duration_seconds_count{job="agent",route="/ask"}[1m]))',
        "rps_by_instance": 'sum by (instance) (rate(http_requests_total{job="agent",route="/ask"}[1m]))',
        "error_rate": 'sum(rate(http_requests_total{job="agent",route="/ask",status=~"5.."}[1m]))/sum(rate(http_requests_total{job="agent",route="/ask"}[1m]))',
        "tokens_per_second": 'sum by (type) (rate(llm_tokens_total{job="agent"}[1m]))',
    }
    save("observability-queries.json", {name: get("http://localhost:9090/api/v1/query?" + urllib.parse.urlencode({"query": query})) for name, query in queries.items()})


def traces():
    logs = subprocess.check_output(COMPOSE + ["logs", "--no-color", "--no-log-prefix", "agent"], text=True, encoding="utf-8")
    entries = []
    for line in logs.splitlines():
        try:
            entries.append(json.loads(line))
        except ValueError:
            pass
    (OUT / "observability-agent.jsonl").write_text("\n".join(json.dumps(row, ensure_ascii=False) for row in entries) + "\n", encoding="utf-8")
    # Jaeger 2.23 serves OTLP JSON from API v3. Select actual trace IDs from
    # correlated logs, then retrieve the stored spans rather than inventing data.
    candidates = {
        "slow": sorted((row for row in entries if row.get("event") == "llm_call"), key=lambda row: row["llm_ms"], reverse=True),
        "error": [row for row in reversed(entries) if row.get("event") == "llm_error"],
    }
    chosen = {}
    for kind, rows in candidates.items():
        for row in rows:
            try:
                chosen[kind] = get("http://localhost:16686/api/v3/traces/" + row["trace_id"])
                break
            except urllib.error.HTTPError as exc:
                # Docker restart preserves logs but Jaeger's transient storage
                # loses old traces. Select only spans still actually stored.
                if exc.code != 404:
                    raise
        else:
            raise RuntimeError(f"No stored {kind} trace matches the collected logs")
    summary = {}
    for kind, trace in chosen.items():
        if trace is None:
            raise RuntimeError("No error trace found")
        resource_spans = trace["result"]["resourceSpans"]
        spans = [s for resource in resource_spans for scope in resource["scopeSpans"] for s in scope["spans"]]
        tid = spans[0]["traceId"]
        related = [row for row in entries if row.get("trace_id") == tid]
        assert related, f"No matching JSON log for {tid}"
        save(f"jaeger-{kind}-trace.json", trace)
        elapsed = max(int(s["endTimeUnixNano"]) for s in spans) - min(int(s["startTimeUnixNano"]) for s in spans)
        llm_spans = [s for s in spans if s["name"].startswith("chat ")]
        span = max(llm_spans, key=lambda s: int(s["endTimeUnixNano"]) - int(s["startTimeUnixNano"]))
        llm_duration = int(span["endTimeUnixNano"]) - int(span["startTimeUnixNano"])
        if kind == "error":
            assert span.get("status", {}).get("code") == 2
            assert any(event["name"] == "exception" for event in span.get("events", []))
        summary[kind] = {"trace_id": tid, "duration_ms": elapsed/1_000_000,
            "llm_span": span["name"], "llm_duration_ms": llm_duration/1_000_000,
            "llm_percent": llm_duration/elapsed*100, "logs": related,
            "url": f"http://localhost:16686/trace/{tid}"}
    save("trace-summary.json", summary)
    print(json.dumps({k: v["url"] for k, v in summary.items()}))


def watch_alerts():
    started = json.loads((OUT / "chaos-start.json").read_text())["started_epoch"]
    samples, firing = [], {}
    for _ in range(70):
        result = get("http://localhost:9090/api/v1/alerts")
        now = time.time()
        alerts = result["data"]["alerts"]
        samples.append({"elapsed_s": round(now-started, 2), "alerts": alerts})
        for alert in alerts:
            if alert["state"] == "firing":
                firing.setdefault(alert["labels"]["alertname"], round(now-started, 2))
        save("alert-observations.json", {"started_epoch": started, "first_firing_seconds": firing, "samples": samples})
        current = {a["labels"]["alertname"] for a in alerts if a["state"] == "firing"}
        if {"AgentHighErrorRate", "AgentHighLatencyP95"} <= current:
            print("Both alerts firing:", firing, flush=True)
            return
        time.sleep(5)
    raise RuntimeError("Two alerts did not fire within observation period")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=["metrics", "traces", "alerts"])
    mode = parser.parse_args().mode
    {"metrics": metrics, "traces": traces, "alerts": watch_alerts}[mode]()
