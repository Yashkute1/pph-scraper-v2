"""Say whether the Scrape workflow should be started now. Used by .github/workflows/heartbeat.yml.

GitHub starts only one or two of the hourly scheduled scrapes a day, so a heartbeat job that stays running asks this
every 20 minutes and starts a scrape itself. A scrape is due when the newest one published on the `scrapes` branch is
5 hours old or more (or there is none, or its time cannot be read) and no scrape is running or queued.

    python -m tools.heartbeat     # prints "go" or "wait"; reads GH_TOKEN and GITHUB_REPOSITORY"""
import base64
import json
import os
import subprocess
from datetime import datetime, timedelta, timezone

AGE = timedelta(hours=5)


def due(created, now, busy):
    if busy:
        return False
    try:
        at = datetime.fromisoformat(str(created).replace("Z", "+00:00"))
    except ValueError:
        return True
    return now - at >= AGE


def _api(path):
    out = subprocess.run(["gh", "api", path], capture_output=True, text=True, timeout=60)
    return json.loads(out.stdout) if out.returncode == 0 else None


def main():
    repo = os.environ["GITHUB_REPOSITORY"]
    run = _api(f"repos/{repo}/contents/run.json?ref=scrapes")
    created = None
    if run and run.get("content"):
        try:
            created = json.loads(base64.b64decode(run["content"]))["created"]
        except (ValueError, KeyError):
            created = None
    busy = False
    for status in ("in_progress", "queued", "waiting", "pending"):
        runs = _api(f"repos/{repo}/actions/workflows/scrape.yml/runs?status={status}&per_page=1")
        if runs is None or runs.get("total_count"):
            busy = True  # cannot tell, or one is going: do not start another
            break
    print(f"last published scrape: {created or 'none'}; scrape running: {busy}", flush=True)
    print("go" if due(created, datetime.now(timezone.utc), busy) else "wait")


if __name__ == "__main__":
    main()
