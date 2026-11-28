"""Validate the post bank and build platform text.

Run: python scripts/check_posts.py
Checks ids, required fields, photo credits, X length (links count as 23
characters), Instagram caption length, and the no-em-dash rule.
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

from render import PHOTO_CREDITS, load_posts  # noqa: E402

SITE = "https://puddlerunner.com/"
UTM_BASE = f"{SITE}?utm_source={{source}}&utm_medium=social&utm_campaign=launch&utm_content={{id}}"
X_LIMIT = 280
X_LINK_LENGTH = 23  # X counts every link as 23 characters
IG_LIMIT = 2200


def link(post: dict[str, Any], source: str) -> str:
    """Return the tracked link for a post on one platform."""
    return UTM_BASE.format(source=source, id=post["id"])


DEFAULT_TAGS = "#running"


def x_text(post: dict[str, Any]) -> str:
    """Return the full X post text: copy, hashtags, then the tracked link."""
    body = post["x"].strip()
    tags = post.get("tags", DEFAULT_TAGS)
    if tags:
        body = f"{body}\n\n{tags}"
    if post.get("link", True) is False:
        return body
    return f"{body}\n{post.get('link_url') or link(post, 'x')}"


def x_length(post: dict[str, Any]) -> int:
    """Return the length X will count for the post."""
    tags = post.get("tags", DEFAULT_TAGS)
    base = len(post["x"].strip()) + (len(tags) + 2 if tags else 0)
    return base if post.get("link", True) is False else base + 1 + X_LINK_LENGTH


def facebook_text(post: dict[str, Any]) -> str:
    """Return the Facebook caption: the longer caption text, then the tracked link."""
    url = post.get("link_url") or link(post, "facebook")
    url = url.replace("utm_source=x&", "utm_source=facebook&")
    return f"{str(post['caption']).strip()}\n\n{url}"


IG_TAGS = "#running #runners #runningweather"


def instagram_text(post: dict[str, Any]) -> str:
    """Return the Instagram caption: links are not clickable there, so point to the bio link."""
    return f"{str(post['caption']).strip()}\n\nPlan your run: link in bio (puddlerunner.com)\n\n{IG_TAGS}"


def check(posts: list[dict[str, Any]]) -> list[str]:
    """Return a list of problems; empty means the bank is valid."""
    problems: list[str] = []
    seen: set[str] = set()
    for post in posts:
        pid = post.get("id", "?")
        if pid in seen:
            problems.append(f"{pid}: duplicate id")
        seen.add(pid)
        for field in ("pillar", "layout", "eyebrow", "headline", "x", "caption"):
            if not post.get(field):
                problems.append(f"{pid}: missing {field}")
        if post.get("layout") == "photo" and post.get("photo") not in PHOTO_CREDITS:
            problems.append(f"{pid}: photo has no credit line")
        if post.get("layout") == "stat" and not post.get("stat"):
            problems.append(f"{pid}: stat layout needs a stat")
        if post.get("x") and x_length(post) > X_LIMIT:
            problems.append(f"{pid}: X text is {x_length(post)} characters (limit {X_LIMIT})")
        if len(str(post.get("caption", ""))) > IG_LIMIT:
            problems.append(f"{pid}: caption over {IG_LIMIT} characters")
        for field in ("x", "caption", "headline", "body"):
            if "—" in str(post.get(field, "")):
                problems.append(f"{pid}: em dash in {field}")
    return problems


if __name__ == "__main__":
    bank = load_posts()
    issues = check(bank)
    for post in bank:
        print(f"{post['id']}  X {x_length(post):>3}/280  {post['pillar']:<8} {post['layout']}")
    print("\n".join(issues) if issues else f"\nAll {len(bank)} posts pass.")
    sys.exit(1 if issues else 0)
