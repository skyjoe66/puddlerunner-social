"""Keep a daily record of how late GitHub's scheduler starts the daily post.

GitHub's schedule is the primary scheduler. It is allowed to run late. A backup run is started by
hand or by a scheduled task only when the primary has not posted 5 hours after its scheduled time.

The workflow calls this script in two cases:

    python scripts/log_schedule.py --event schedule   # GitHub's scheduler started this run
    python scripts/log_schedule.py --event backup     # the backup started this run

Each day gets one row in state/schedule_log.csv:

    date                    the day the run was scheduled for (Eastern time)
    scheduled_eastern       when GitHub was asked to start, read from the cron line in the workflow
    github_started_eastern  when GitHub's scheduler really started, or "no run" if it has not
    delay_minutes           github_started minus scheduled, in whole minutes
    posted_by               github, backup, or manual (who put the day's post out)
"""

from __future__ import annotations

import argparse
import csv
import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
WORKFLOW = ROOT / ".github" / "workflows" / "daily-post.yml"
LOG = ROOT / "state" / "schedule_log.csv"
POSTED = ROOT / "state" / "posted.json"
EASTERN = ZoneInfo("America/New_York")
FIELDS = ["date", "scheduled_eastern", "github_started_eastern", "delay_minutes", "posted_by"]
NO_RUN = "no run"
CRON = re.compile(r'^\s*-\s*cron:\s*"(\d{1,2}) (\d{1,2}) \* \* \*"', re.MULTILINE)


class ScheduleError(Exception):
    """The workflow file has no daily cron line this script can read."""


def cron_time(workflow_text: str) -> tuple[int, int]:
    """Return (hour, minute) in UTC from the workflow's daily cron line."""
    match = CRON.search(workflow_text)
    if not match:
        raise ScheduleError('No daily cron line like `- cron: "10 12 * * *"` in the workflow file.')
    minute, hour = int(match.group(1)), int(match.group(2))
    if hour > 23 or minute > 59:
        raise ScheduleError(f"Cron time {hour}:{minute} is not a real time of day.")
    return hour, minute


def scheduled_for(now: datetime, hour: int, minute: int) -> datetime:
    """Return the most recent scheduled start at or before now (UTC)."""
    slot = now.astimezone(timezone.utc).replace(hour=hour, minute=minute, second=0, microsecond=0)
    if slot > now:
        slot -= timedelta(days=1)
    return slot


def posted_on(day: str, posted: dict[str, list[dict[str, str]]]) -> bool:
    """Return True if the X log has a post dated `day` (YYYY-MM-DD) in Eastern time."""
    for entry in posted.get("x", []):
        try:
            if datetime.fromisoformat(entry["at"]).astimezone(EASTERN).date().isoformat() == day:
                return True
        except (KeyError, TypeError, ValueError):
            continue
    return False


def clock(moment: datetime, day: str) -> str:
    """Format a time in Eastern, adding the date when it falls on a different day than `day`."""
    local = moment.astimezone(EASTERN)
    text = local.strftime("%-I:%M %p")
    if local.date().isoformat() != day:
        text = f"{local.strftime('%b')} {local.day} {text}"
    return text


def update(
    rows: list[dict[str, str]],
    event: str,
    now: datetime,
    hour: int,
    minute: int,
    posted: dict[str, list[dict[str, str]]],
) -> dict[str, str]:
    """Add or update the row for the current scheduled day and return it."""
    slot = scheduled_for(now, hour, minute)
    day = slot.astimezone(EASTERN).date().isoformat()
    row = next((r for r in rows if r["date"] == day), None)
    if row is None:
        row = {
            "date": day,
            "scheduled_eastern": clock(slot, day),
            "github_started_eastern": NO_RUN,
            "delay_minutes": "",
            "posted_by": "",
        }
        rows.append(row)
        rows.sort(key=lambda r: r["date"])
    already_out = posted_on(day, posted)
    if event == "schedule":
        row["github_started_eastern"] = clock(now, day)
        row["delay_minutes"] = str(int((now - slot).total_seconds() // 60))
        if not row["posted_by"]:
            row["posted_by"] = "manual" if already_out else "github"
    elif not row["posted_by"] and not already_out:
        row["posted_by"] = "backup"
    return row


def read_rows(path: Path = LOG) -> list[dict[str, str]]:
    """Read the log, or return an empty list if it does not exist yet."""
    if not path.exists():
        return []
    with path.open(newline="", encoding="utf-8") as handle:
        return [{field: (line.get(field) or "") for field in FIELDS} for line in csv.DictReader(handle)]


def write_rows(rows: list[dict[str, str]], path: Path = LOG) -> None:
    """Write the log with its header row."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def main() -> int:
    """Record this run in the schedule log."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--event", choices=["schedule", "backup"], required=True)
    args = parser.parse_args()
    try:
        hour, minute = cron_time(WORKFLOW.read_text(encoding="utf-8"))
    except ScheduleError as error:
        # The log is a record, not a gate: never stop the day's post because of it.
        print(f"Schedule log skipped: {error}")
        return 0
    posted = json.loads(POSTED.read_text(encoding="utf-8")) if POSTED.exists() else {}
    rows = read_rows()
    row = update(rows, args.event, datetime.now(timezone.utc), hour, minute, posted)
    write_rows(rows)
    print("Schedule log: " + ", ".join(f"{field}={row[field] or '-'}" for field in FIELDS))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
