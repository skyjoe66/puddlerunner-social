"""Pick the next post, render its images, and publish it.

Usage:
  python scripts/run_daily.py --dry-run           # render and print, publish nothing
  python scripts/run_daily.py                     # publish the next unposted post to X, Facebook and Instagram
  python scripts/run_daily.py --post-id p05       # publish a specific post
  python scripts/run_daily.py --platforms facebook --post-id p05   # one platform only

Facebook is posted only when META_TOKEN is set, so the job keeps working on X alone.

Posted items are recorded in state/posted.json, which the workflow commits back
to the repo so the next run picks the following post. When every post has run,
the bank starts again from the post published longest ago.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

from check_posts import X_LIMIT, check, facebook_text, instagram_text, link, x_length, x_text  # noqa: E402
from render import OUT, load_posts, render_posts  # noqa: E402
import live  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
STATE = ROOT / "state" / "posted.json"
PLATFORMS = ("x", "facebook")
LIVE_WEEKDAYS = {0, 2, 4}  # Monday, Wednesday, Friday in Eastern time
EASTERN = ZoneInfo("America/New_York")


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
    parser.add_argument("--city", default="", help="city key for a live post (for example nyc); blank uses the rotation")
    parser.add_argument("--when", choices=["today", "tomorrow"], default="today",
                        help="which day a live post covers; use tomorrow for evening posts")
    parser.add_argument("--platforms", default="x,facebook,instagram",
                        help="comma list of platforms to post to (facebook and instagram need META_TOKEN)")
    args = parser.parse_args()
    wanted = {p.strip() for p in args.platforms.split(",") if p.strip()}
    use_facebook = "facebook" in wanted and bool(os.environ.get("META_TOKEN"))
    use_instagram = "instagram" in wanted and bool(os.environ.get("META_TOKEN"))
    if ("facebook" in wanted and not use_facebook) or ("instagram" in wanted and not use_instagram):
        print("META_TOKEN not set: skipping Facebook and Instagram.")

    posts = load_posts()
    problems = check(posts)
    if problems:
        print("Post bank has problems:\n- " + "\n- ".join(problems))
        return 1

    state = load_state()
    log = state.setdefault("x", [])
    automatic = not args.post_id and not args.city and "x" in wanted
    if automatic and not args.dry_run and _posted_today(log):
        # One automatic post per day. GitHub's schedule and the backup scheduler can both start a run;
        # runs queue one at a time (workflow concurrency group), so the second sees the first one's log.
        # A run that names a post (--post-id) or a city (--city) is a deliberate extra post and still goes out.
        print("A post already went out to X today (Eastern time): skipping this run.")
        return 0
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
            try:
                city = live.city_by_key(args.city) if args.city else live.next_city(log)
            except live.LiveError as exc:
                print(exc)
                return 1
            try:
                post = live.build(city, live.fetch_plan(city), now_et.date().isoformat(), args.when)
            except live.LiveError as exc:
                if args.city:  # a city asked for by name must not silently become a bank post
                    print(f"Live post for {city['name']} failed: {exc}")
                    return 1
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
    fb_image = OUT / f"{post['id']}-ig.jpg"  # 4:5 portrait fills more of the Facebook feed
    text = x_text(post)
    if "x" in wanted:
        print(f"X post {post['id']} ({post['pillar']})\n---\n{text}\n---\nImage: {image.relative_to(ROOT)}")
    if use_facebook:
        print(f"Facebook post {post['id']}\n---\n{facebook_text(post)}\n---\nImage: {fb_image.relative_to(ROOT)}")
    if use_instagram:
        print(f"Instagram post {post['id']}\n---\n{instagram_text(post)}\n---\nImage: {fb_image.relative_to(ROOT)}")

    if args.dry_run:
        if use_facebook:
            from publish_facebook import page_info
            info = page_info()
            print(f"Facebook token OK: posts would go to Page '{info.get('name')}' (id {info.get('id')})")
            if info.get("kind") == "user":
                print("Note: META_TOKEN is a user token. It works, but it expires; save the Page token from me/accounts instead.")
        if use_instagram:
            from publish_instagram import account_info
            from publish_facebook import FacebookError as _FbErr
            try:
                ig = account_info()
                print(f"Instagram token OK: posts would go to @{ig['username']} (id {ig['id']})")
            except _FbErr as exc:
                print(f"Instagram not ready: {exc}")
                return 1
        print("Dry run: nothing published.")
        return 0

    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    failures = 0
    if "x" in wanted:
        from publish_x import publish  # imported late so dry runs need no secrets
        url = publish(text, image)
        log.append({"id": post["id"], "at": now, "url": url})
        _save(state)
        print(f"Published to X: {url}")
        print(f"Tracked link: {post.get('link_url') or link(post, 'x')}")
    if use_facebook:
        from publish_facebook import FacebookError, publish as publish_facebook
        try:
            url = publish_facebook(facebook_text(post), fb_image)
            state.setdefault("facebook", []).append({"id": post["id"], "at": now, "url": url})
            _save(state)
            print(f"Published to Facebook: {url}")
        except FacebookError as exc:  # X already went out; report and fail the run without undoing it
            print(f"Facebook post failed: {exc}")
            failures += 1
    if use_instagram:
        from publish_facebook import FacebookError as _FbErr
        from publish_instagram import publish as publish_instagram
        try:
            url = publish_instagram(instagram_text(post), fb_image)
            state.setdefault("instagram", []).append({"id": post["id"], "at": now, "url": url})
            _save(state)
            print(f"Published to Instagram: {url}")
        except _FbErr as exc:
            print(f"Instagram post failed: {exc}")
            failures += 1
    return 1 if failures else 0


def _posted_today(log: list[dict[str, Any]]) -> bool:
    """Return True if the X log has an entry dated today in Eastern time."""
    today = datetime.now(EASTERN).date()
    for entry in log:
        try:
            if datetime.fromisoformat(entry["at"]).astimezone(EASTERN).date() == today:
                return True
        except (KeyError, TypeError, ValueError):
            continue
    return False


def _save(state: dict[str, list[dict[str, Any]]]) -> None:
    """Write the posting log."""
    STATE.parent.mkdir(exist_ok=True)
    STATE.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    sys.exit(main())
