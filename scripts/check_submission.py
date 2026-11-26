"""Audit the required hand-in artifacts. Missing evidence remains a failure."""
import csv
import hashlib
import json
from pathlib import Path
import re
import subprocess

ROOT = Path(__file__).resolve().parents[1]
CHECKS = []


def check(name, passed, detail=""):
    CHECKS.append({"name": name, "passed": bool(passed), "detail": detail})


def read(path):
    data = (ROOT / path).read_bytes()
    return data.decode("utf-16") if data.startswith((b"\xff\xfe", b"\xfe\xff")) else data.decode("utf-8-sig")


def data(path):
    return json.loads(read(path))


def main():
    for name in ("MISSION_ANSWERS.md", "DEPLOYMENT.md", "BENCHMARK_REPORT.md", "FINAL_STATUS.md"):
        check(name, (ROOT / name).is_file())
    for filename in ("dashboard.png", "running.png", "test.png", "grafana-dashboard.png",
                     "jaeger-slow-trace.png", "jaeger-error-trace.png", "prometheus-alert-firing.png"):
        path = ROOT / "screenshots" / filename
        check("Screenshot " + filename, path.is_file() and path.read_bytes().startswith(b"\x89PNG\r\n\x1a\n"))
    for c in (1, 10, 50, 100):
        name = f"load_v2_c{c}.json"
        report = data("reports/" + name)
        check(name + " workload", report["concurrency"] == c and report["total_requests"] == 300)
    for rate in ("0", "0.03", "0.1"):
        report = data(f"reports/load_v2_slow_{rate}.json")
        check("Slow-rate workload " + rate, report["concurrency"] == 20 and report["total_requests"] == 300)
    for name in ("eval_v1.json", "eval_v2.json", "eval_v2_fixed.json"):
        report = data("reports/" + name)
        check(name + " complete dataset", report["total"] == len(report["results"]) == 23)
    fixed = data("reports/eval_v2_fixed.json")
    check("Fixed v2 gate", fixed["passed"] == 23 and fixed["quality_gate"]["passed"] and not fixed["quality_gate"]["regressions"])
    for path in (ROOT / "reports").glob("*.json"):
        original = ROOT / "06-lab-complete/benchmark-observability/develop/reports" / path.name
        check("JSON copy " + path.name, path.read_bytes() == original.read_bytes())
    for n in (1, 3):
        name = f"scale_{n}_stats.csv"
        original = ROOT / "06-lab-complete/benchmark-observability/production/benchmark-results" / name
        copy = ROOT / "benchmark-results" / name
        check("CSV copy " + name, original.read_bytes() == copy.read_bytes())
        with copy.open(encoding="utf-8") as source:
            rows = list(csv.DictReader(source))
        row = next(row for row in rows if row["Name"] == "/ask")
        check("Locust requests " + str(n), int(row["Request Count"]) > 0)
    observations = data("evidence/scale-replica-observations.json")
    check("Scale replica count monitored", {row["expected_replicas"] for row in observations} == {1, 3} and
          all(len(row["actual_containers"]) == row["expected_replicas"] for row in observations))
    check("Production readiness full", "PASS 12/12" in read("evidence/production-readiness-final.txt") and
          "44/44 checks passed" in read("evidence/production-readiness-final.txt"))
    check("Cloud four self-tests", data("evidence/cloud-self-test.json")["passed"])
    check("Public repository", data("evidence/repository-public.json")["private"] is False)
    alerts = data("evidence/alert-observations.json")
    check("Two simultaneous firing alerts", any({"AgentHighErrorRate", "AgentHighLatencyP95"} <=
          {a["labels"]["alertname"] for a in sample["alerts"] if a["state"] == "firing"} for sample in alerts["samples"]))
    for kind, trace in data("evidence/trace-summary.json").items():
        check("Log matches " + kind + " trace", bool(trace["logs"]) and
              all(row["trace_id"] == trace["trace_id"] for row in trace["logs"]))
    protected = ["06-lab-complete/check_production_ready.py",
                 "06-lab-complete/benchmark-observability/develop/eval/golden_dataset.jsonl"]
    diff = subprocess.run(["git", "diff", "--exit-code", "HEAD", "--", *protected], cwd=ROOT, capture_output=True)
    check("Grader and dataset unchanged", diff.returncode == 0)
    files = subprocess.check_output(["git", "ls-files", "--cached", "--others", "--exclude-standard"], cwd=ROOT, text=True).splitlines()
    bad_files = [name for name in files if re.search(r"(^|/)(\.env(?!\.example)[^/]*|\.venv[^/]*|node_modules|__pycache__)(/|$)", name)]
    check("No secrets/dependency folders tracked or unignored", not bad_files, ", ".join(bad_files))
    bad_links = []
    for name in ("README.md", "MISSION_ANSWERS.md", "DEPLOYMENT.md", "BENCHMARK_REPORT.md", "FINAL_STATUS.md"):
        text = read(name)
        for target in re.findall(r"\]\(([^)]+)\)", text):
            if "://" in target or target.startswith("#"):
                continue
            path = target.split("#")[0]
            if not (ROOT / path).exists():
                bad_links.append(name + ": " + path)
    check("Submission Markdown local links", not bad_links, "; ".join(bad_links))
    baseline = data("evidence/benchmark-baseline-environment.json")
    dataset = ROOT / protected[1]
    check("Dataset hash matches benchmark", hashlib.sha256(dataset.read_bytes()).hexdigest() == baseline["dataset_sha256"])
    check("No pending report placeholders", all("<!--" not in read(name) for name in
          ("MISSION_ANSWERS.md", "BENCHMARK_REPORT.md", "DEPLOYMENT.md")))
    result = {"passed": all(row["passed"] for row in CHECKS), "checks": CHECKS,
              "passed_count": sum(row["passed"] for row in CHECKS), "total": len(CHECKS)}
    (ROOT / "evidence/submission-check.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    for row in CHECKS:
        print(("PASS " if row["passed"] else "FAIL ") + row["name"] + (": " + row["detail"] if row["detail"] else ""))
    print(f"Result: {result['passed_count']}/{result['total']}; missing evidence remains incomplete")
    raise SystemExit(0 if result["passed"] else 1)


if __name__ == "__main__":
    main()
