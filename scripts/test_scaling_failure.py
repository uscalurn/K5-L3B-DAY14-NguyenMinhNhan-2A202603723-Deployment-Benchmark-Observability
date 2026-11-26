"""Exercise 5.4 failure test, separate from the supplied test_stateless.py."""
import json
from pathlib import Path
import subprocess
import time
import urllib.error
import urllib.request

ROOT = Path(__file__).resolve().parents[1]


def api(path, body=None):
    req = urllib.request.Request("http://localhost:8080" + path,
        data=None if body is None else json.dumps(body).encode(),
        headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=15) as response:
        return json.load(response)


def main():
    for _ in range(100):
        try:
            api("/ready")
            break
        except (OSError, urllib.error.HTTPError):
            time.sleep(.2)
    else:
        raise RuntimeError("Scaling stack not ready")
    first = api("/chat", {"question": "What is Docker?"})
    session = first["session_id"]
    served_by = first["served_by"]
    candidates = subprocess.check_output(["docker", "ps", "-q", "--filter",
        "label=com.docker.compose.project=k5-day14-scaling", "--filter",
        "label=com.docker.compose.service=agent"], text=True).split()
    target = None
    for container in candidates:
        health = json.loads(subprocess.check_output(["docker", "exec", container, "python", "-c",
            "import json,urllib.request; print(urllib.request.urlopen('http://localhost:8000/health').read().decode())"]))
        if health["instance_id"] == served_by:
            target = container
            break
    assert target, "Could not map response instance to a lab container"
    inspect = json.loads(subprocess.check_output(["docker", "inspect", target]))[0]
    assert inspect["Config"]["Labels"]["com.docker.compose.project"] == "k5-day14-scaling"
    results = {"session_id": session, "stopped_instance": target, "before": first, "after": []}
    subprocess.run(["docker", "stop", "-t", "10", target], check=True)
    try:
        for i in range(6):
            result = api("/chat", {"session_id": session, "question": f"Follow up {i}"})
            assert result["storage"] == "redis" and result["served_by"] != served_by
            results["after"].append(result)
        history = api(f"/chat/{session}/history")
        assert history["count"] == 14, history
        results["history"] = history
        results["health"] = api("/health")
        results["ready"] = api("/ready")
        results["stopped_exit_code"] = json.loads(subprocess.check_output(["docker", "inspect", target]))[0]["State"]["ExitCode"]
        assert results["stopped_exit_code"] == 0
        (ROOT / "evidence/part5-instance-failure.json").write_text(json.dumps(results, ensure_ascii=False, indent=2))
        print("PASS: one instance stopped; six requests succeeded; all 14 messages preserved in Redis")
    finally:
        subprocess.run(["docker", "start", target], check=True)


if __name__ == "__main__":
    main()
