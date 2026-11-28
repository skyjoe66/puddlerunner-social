"""Pick the next post, render its images, and publish it.

Usage:
  python scripts/run_daily.py --dry-run           # render and print, publish nothing
  python scripts/run_daily.py                     # publish the next unposted post to X
  python scripts/run_daily.py --post-id p05       # publish a specific post

Posted items are recorded in state/posted.json, which the workflow commits back
to the repo so the next run picks the following post. When every post has run,
the bank starts again from the post published longest ago.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

from check_posts import X_LIMIT, check, link, x_length, x_text  # noqa: E402
from render import OUT, load_posts, render_posts  # noqa: E402
import live  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
STATE = ROOT / "state" / "posted.json"
PLATFORMS = ("x",)
LIVE_WEEKDAYS = {0, 2, 4}  # Monday, Wednesday, Friday in Eastern time
EASTERN = ZoneInfo("America/New_York")  # instagram and facebook are added once the Meta token exists


def load_state() -> dict[str, list[dict[str, Any]]]:
    """Read the posting log, creating an empty one if missing."""
    if STATE.exists():
        return json.loads(STATE.read_text(encoding="utf-8"))
    return {p: [] for p in PLATFORMS}


def next_post(posts: list[dict[str, Any]], log: list[dict[str, Any]]) -> dict[str, Any]:
    """Return the first post never published, else the one published longest ago."""
    done = [entry["id"] for entry in log]
    for post in posts:
        if post["id"] not in done:
            return post
    last_seen = {pid: i for i, pid in enumerate(done)}
    return min(posts, key=lambda p: last_seen[p["id"]])


def main() -> int:
    """Run one daily cycle and return a process exit code."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--post-id", default="")
    parser.add_argument("--kind", choices=["auto", "live", "bank"], default="auto",
                        help="auto: live city post on Mon/Wed/Fri, bank post otherwise")
    args = parser.parse_args()

    posts = load_posts()
    problems = check(posts)
    if problems:
        print("Post bank has problems:\n- " + "\n- ".join(problems))
        return 1

    state = load_state()
    log = state.setdefault("x", [])
    if args.post_id:
        matches = [p for p in posts if p["id"] == args.post_id]
        if not matches:
            print(f"No post with id {args.post_id}")
            return 1
        post = matches[0]
    else:
        now_et = datetime.now(EASTERN)
        want_live = args.kind == "live" or (args.kind == "auto" and now_et.weekday() in LIVE_WEEKDAYS)
        post = None
        if want_live:
            city = live.next_city(log)
            try:
                post = live.build(city, live.fetch_plan(city), now_et.date().isoformat())
            except live.LiveError as exc:
                print(f"Live post for {city['name']} failed, using the bank instead: {exc}")
        if post is None:
            post = next_post(posts, log)

    if x_length(post) > X_LIMIT and post.get("x_short"):
        post["x"] = post["x_short"]
    if x_length(post) > X_LIMIT:
        print(f"Post {post['id']} is {x_length(post)} characters, over the X limit")
        return 1

    render_posts([post])
    image = OUT / f"{post['id']}-x.jpg"
    text = x_text(post)
    print(f"Post {post['id']} ({post['pillar']})\n---\n{text}\n---\nImage: {image.relative_to(ROOT)}")

    if args.dry_run:
        print("Dry run: nothing published.")
        return 0

    from publish_x import publish  # imported late so dry runs need no secrets

    url = publish(text, image)
    log.append({"id": post["id"], "at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "url": url})
    STATE.parent.mkdir(exist_ok=True)
    STATE.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")
    print(f"Published: {url}")
    print(f"Tracked link: {post.get('link_url') or link(post, 'x')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
