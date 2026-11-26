"""Run the four exact CP6 curl checks without printing the API key."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import shutil
import subprocess
import time
import urllib.error
import urllib.request

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", required=True)
    parser.add_argument("--key-file", required=True)
    args = parser.parse_args()
    base = args.base.rstrip("/")
    key = Path(args.key_file).read_text(encoding="utf-8").strip()
    for _ in range(90):
        try:
            with urllib.request.urlopen(base + "/ready", timeout=10) as response:
                if response.status == 200:
                    break
        except (OSError, urllib.error.HTTPError):
            pass
        time.sleep(2)
    else:
        raise RuntimeError("Cloud /ready did not become 200")
    curl = shutil.which("curl.exe") or shutil.which("curl")
    results = []
    cases = [("health", "/health", False, False, 200), ("ready", "/ready", False, False, 200),
             ("ask_no_key", "/ask", True, False, 401), ("ask_valid_key", "/ask", True, True, 200)]
    for label, path, post, authenticated, expected in cases:
        body_path = ROOT / ".tools" / (label + ".body")
        cmd = [curl, "-sS", "--max-time", "30", "-o", str(body_path), "-w", "%{http_code}", base + path]
        if post:
            payload = ROOT / ".tools/cloud-request.json"
            payload.write_text('{"question":"Hello"}', encoding="utf-8")
            cmd += ["-X", "POST", "-H", "Content-Type: application/json", "--data-binary", "@" + str(payload)]
        if authenticated:
            cmd += ["-H", "X-API-Key: " + key]
        result = subprocess.run(cmd, text=True, capture_output=True)
        assert result.returncode == 0, result.stderr
        actual = int(result.stdout)
        body = json.loads(body_path.read_text(encoding="utf-8"))
        results.append({"case": label, "method": "POST" if post else "GET", "path": path,
            "expected": expected, "actual": actual, "body": body, "passed": actual == expected})
        print(f"{label}: {actual} (expected {expected})", flush=True)
    report = {"base": base, "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "tests": results, "passed": all(row["passed"] for row in results)}
    (ROOT / "evidence/cloud-self-test.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    assert report["passed"], report


if __name__ == "__main__":
    main()
