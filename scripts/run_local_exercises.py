"""Run supplied Part 1/4/5 examples in isolated POSIX processes.

Run inside k5-day14-tools with the repository mounted at /workspace.
Credentials are used in memory, and redacted from saved curl/response output.
"""
import json
import os
from pathlib import Path
import secrets
import signal
import subprocess
import sys
import threading
import time
import urllib.request
import urllib.error

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "evidence"


def request(path, payload=None, headers=None):
    req = urllib.request.Request("http://127.0.0.1:8000" + path,
        data=None if payload is None else json.dumps(payload).encode(),
        headers={"Content-Type": "application/json", **(headers or {})})
    try:
        resp = urllib.request.urlopen(req, timeout=10)
    except urllib.error.HTTPError as exc:
        resp = exc
    with resp:
        return resp.status, dict(resp.headers), resp.read().decode()


def curl(path, payload=None, headers=None):
    # Use actual curl -i output. Sensitive request headers are never printed.
    cmd = ["curl", "-sS", "-i", "--max-time", "10"]
    if payload is not None:
        cmd += ["-X", "POST", "-H", "Content-Type: application/json", "-d", json.dumps(payload)]
    for name, value in (headers or {}).items():
        cmd += ["-H", name + ": " + value]
    return subprocess.check_output(cmd + ["http://127.0.0.1:8000" + path], text=True)


def run(folder, exercise, env, work):
    with (EVIDENCE / (exercise + "-server.log")).open("w") as log:
        cmd = [sys.executable, "app.py"] if folder in (
            "01-localhost-vs-production/production", "05-scaling-reliability/develop"
        ) else [sys.executable, "-m", "uvicorn", "app:app", "--host", "127.0.0.1", "--port", "8000"]
        proc = subprocess.Popen(cmd, cwd=ROOT / folder, env={**os.environ, **env},
            stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
        try:
            for _ in range(100):
                try:
                    request("/openapi.json")
                    break
                except OSError:
                    if proc.poll() is not None:
                        raise RuntimeError(f"{folder} exited: {proc.returncode}")
                    time.sleep(.1)
            work(proc)
        finally:
            if proc.poll() is None:
                proc.send_signal(signal.SIGTERM)
                try:
                    proc.wait(15)
                except subprocess.TimeoutExpired:
                    os.killpg(proc.pid, signal.SIGKILL)
                    proc.wait(5)
            # Only this process group belongs to this runner.
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass


def main():
    EVIDENCE.mkdir(exist_ok=True)
    def part1_dev(proc):
        # Contract: query parameter, POST with an empty body.
        result = subprocess.check_output(["curl", "-sS", "-i", "-X", "POST",
            "http://127.0.0.1:8000/ask?question=Hello"], text=True)
        (EVIDENCE / "part1-develop.txt").write_text(result)
        assert "200 OK" in result
    run("01-localhost-vs-production/develop", "part1-develop", {}, part1_dev)
    # Remove the deliberately printed fake key from demo log evidence.
    demo_log = EVIDENCE / "part1-develop-server.log"
    demo_log.write_text("\n".join(line for line in demo_log.read_text().splitlines() if "Using key:" not in line) + "\n")

    def part1_prod(proc):
        output = ""
        for path, body, expected in [("/health", None, 200), ("/ready", None, 200),
                ("/ask", {"question": "Hello"}, 200), ("/ask", {}, 422)]:
            assert request(path, body)[0] == expected
            output += f"\n{path}\n" + curl(path, body)
        (EVIDENCE / "part1-production.txt").write_text(output)
    run("01-localhost-vs-production/production", "part1-production", {}, part1_prod)

    key = secrets.token_urlsafe(24)
    def api_key(proc):
        output = ""
        for label, headers, expected in [("Missing key", {}, 401), ("Wrong key", {"X-API-Key": "invalid"}, 403),
                ("Valid key (redacted)", {"X-API-Key": key}, 200)]:
            assert request("/ask", {"question": "Hello"}, headers)[0] == expected
            output += label + "\n" + curl("/ask", {"question": "Hello"}, headers) + "\n"
        (EVIDENCE / "part4-api-key.txt").write_text(output)
    run("04-api-gateway/develop", "part4-api-key", {"AGENT_API_KEY": key}, api_key)

    def jwt_work(proc):
        output = ""
        bad = request("/auth/token", {"username": "student", "password": "invalid"})
        assert bad[0] == 401
        output += "Invalid login\n" + curl("/auth/token", {"username": "student", "password": "invalid"})
        status, _, body = request("/auth/token", {"username": "student", "password": "demo123"})
        assert status == 200
        token = json.loads(body)["access_token"]
        output += '\nPOST /auth/token: HTTP 200; access_token=[REDACTED]; hint=[REDACTED]\n'
        headers = {"Authorization": "Bearer " + token}
        output += "\nNo authentication\n" + curl("/ask", {"question": "Hello"})
        output += "\nInvalid JWT\n" + curl("/ask", {"question": "Hello"}, {"Authorization": "Bearer invalid"})
        output += "\nInvalid input\n" + curl("/ask", {"question": ""}, headers)
        codes = []
        for i in range(20):
            # Capture one actual request per iteration; do not double-count curl.
            result = curl("/ask", {"question": f"Test {i+1}"}, headers)
            codes.append(int(result.split()[1]))
            output += f"\nRequest {i+1}\n{result}"
        assert codes == [200] * 10 + [429] * 10, codes
        output += "\nUser access to admin endpoint\n" + curl("/admin/stats", headers=headers)
        output += "\nActual usage\n" + curl("/me/usage", headers=headers)
        (EVIDENCE / "part4-jwt-rate-limit.txt").write_text(output)
    run("04-api-gateway/production", "part4-jwt", {"JWT_SECRET": secrets.token_urlsafe(40)}, jwt_work)

    def shutdown(proc):
        results = {"health": request("/health")[0], "ready": request("/ready")[0]}
        def call():
            results["in_flight_status"] = request("/ask?question=Long+task", {})[0]
        thread = threading.Thread(target=call)
        thread.start()
        time.sleep(.05)
        proc.send_signal(signal.SIGTERM)
        thread.join(10)
        results["exit_code"] = proc.wait(15)
        results["os_name"] = os.name
        assert results["in_flight_status"] == 200 and results["exit_code"] == 0, results
        (EVIDENCE / "part5-graceful.json").write_text(json.dumps(results, indent=2))
    run("05-scaling-reliability/develop", "part5-develop", {}, shutdown)
    print("Part 1, Part 4, Part 5 develop: all assertions passed (POSIX)")


if __name__ == "__main__":
    main()
