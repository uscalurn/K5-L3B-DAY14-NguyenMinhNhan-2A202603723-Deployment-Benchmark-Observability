"""CP8 scale benchmark; --no-deps prevents Compose resetting deploy.replicas."""
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import time

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "evidence"
COMPOSE = ["docker", "compose", "-p", "k5-day14-observability", "-f",
    str(ROOT / "06-lab-complete/benchmark-observability/production/docker-compose.yml")]


def instances():
    ids = subprocess.check_output(["docker", "ps", "-q", "--filter",
        "label=com.docker.compose.project=k5-day14-observability", "--filter",
        "label=com.docker.compose.service=agent"], text=True).split()
    return ids


def main():
    observations = []
    for replicas in (1, 3):
        subprocess.run(COMPOSE + ["up", "-d", "--scale", f"agent={replicas}"], check=True)
        time.sleep(15)
        assert len(instances()) == replicas
        started = time.time()
        with (OUT / f"locust-scale-{replicas}.txt").open("w", encoding="utf-8") as log:
            proc = subprocess.Popen(COMPOSE + ["run", "--no-deps", "--rm", "locust", "-f",
                "/mnt/locust/locustfile.py", "--host", "http://nginx", "--headless", "-u", "100",
                "-r", "10", "-t", "2m", "--csv", f"/mnt/results/scale_{replicas}"],
                stdout=log, stderr=subprocess.STDOUT)
            while proc.poll() is None:
                actual = instances()
                observations.append({"expected_replicas": replicas, "actual_containers": actual,
                    "elapsed_s": round(time.time()-started, 2),
                    "timestamp_utc": datetime.now(timezone.utc).isoformat()})
                assert len(actual) == replicas, actual
                (OUT / "scale-replica-observations.json").write_text(json.dumps(observations, indent=2))
                time.sleep(5)
            assert proc.returncode in (0, 1), proc.returncode
        print(f"Scale {replicas} completed, Locust exit {proc.returncode}", flush=True)


if __name__ == "__main__":
    main()
