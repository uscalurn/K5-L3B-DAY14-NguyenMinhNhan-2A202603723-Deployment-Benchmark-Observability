"""Reproduce CP7 using the provided load/eval scripts without changing them."""
import argparse
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import platform
import signal
import subprocess
import sys
import time
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
DEVELOP = ROOT / "06-lab-complete/benchmark-observability/develop"
EVIDENCE = ROOT / "evidence"


@contextmanager
def agent(version, port, error_rate="0.01", slow_rate="0.03"):
    env = {**os.environ, "AGENT_VERSION": version, "PORT": str(port),
           "MOCK_ERROR_RATE": error_rate, "MOCK_SLOW_RATE": slow_rate}
    with (EVIDENCE / f"benchmark-{version}-{port}.log").open("a") as log:
        proc = subprocess.Popen([sys.executable, "app.py"], cwd=DEVELOP, env=env,
            stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
        try:
            for _ in range(100):
                try:
                    with urllib.request.urlopen(f"http://localhost:{port}/health", timeout=1) as response:
                        assert json.load(response)["agent_version"] == version
                    break
                except OSError:
                    if proc.poll() is not None:
                        raise RuntimeError("Agent failed to start")
                    time.sleep(.1)
            else:
                raise RuntimeError("Agent startup timeout")
            yield
        finally:
            proc.send_signal(signal.SIGTERM)
            try:
                proc.wait(10)
            except subprocess.TimeoutExpired:
                os.killpg(proc.pid, signal.SIGKILL)
                proc.wait(5)


def command(script, *args):
    cmd = [sys.executable, script, *args]
    print("RUN:", " ".join(cmd), flush=True)
    result = subprocess.run(cmd, cwd=DEVELOP)
    print("EXIT:", result.returncode, flush=True)
    if result.returncode not in (0, 1):
        raise RuntimeError(f"Script failed: {result.returncode}")
    return result.returncode


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("phase", choices=["baseline", "fixed"])
    args = parser.parse_args()
    EVIDENCE.mkdir(exist_ok=True)
    dataset = DEVELOP / "eval/golden_dataset.jsonl"
    manifest = {"os_name": os.name, "python": sys.version, "platform": platform.platform(),
        "cpu_count": os.cpu_count(), "phase": args.phase,
        "dataset_sha256": hashlib.sha256(dataset.read_bytes()).hexdigest(),
        "mock_sha256": hashlib.sha256((DEVELOP / "utils/mock_llm.py").read_bytes()).hexdigest(),
        "load_error_rate": .01, "eval_error_rate": 0, "default_slow_rate": .03,
        "requests": 300, "timestamp_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    (EVIDENCE / f"benchmark-{args.phase}-environment.json").write_text(json.dumps(manifest, indent=2))
    if args.phase == "fixed":
        with agent("v2", 8002, error_rate="0"):
            code = command("eval/run_eval.py", "--url", "http://localhost:8002", "--min-accuracy", "1.0",
                "--baseline", "reports/eval_v2.json", "--out", "reports/eval_v2_fixed.json")
            assert code == 0, "Fixed v2 failed quality gate"
        return
    with agent("v1", 8001, error_rate="0"):
        command("eval/run_eval.py", "--url", "http://localhost:8001", "--out", "reports/eval_v1.json")
    with agent("v2", 8002, error_rate="0"):
        command("eval/run_eval.py", "--url", "http://localhost:8002", "--out", "reports/eval_v2.json",
            "--baseline", "reports/eval_v1.json")
        with urllib.request.urlopen("http://localhost:8002/metrics") as response:
            (EVIDENCE / "develop-metrics.txt").write_bytes(response.read())
    with agent("v2", 8002):
        for c in (1, 10, 50, 100):
            command("load_test.py", "--url", "http://localhost:8002", "--requests", "300",
                "--concurrency", str(c), "--out", f"reports/load_v2_c{c}.json")
    for slow_rate in ("0", "0.03", "0.1"):
        with agent("v2", 8002, slow_rate=slow_rate):
            command("load_test.py", "--url", "http://localhost:8002", "--requests", "300",
                "--concurrency", "20", "--out", f"reports/load_v2_slow_{slow_rate}.json")


if __name__ == "__main__":
    main()
