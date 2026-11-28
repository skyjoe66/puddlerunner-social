"""Publish one image post to X with the v2 API (OAuth 1.0a user context).

Needs four environment variables, stored as GitHub Actions secrets:
  X_API_KEY, X_API_SECRET, X_ACCESS_TOKEN, X_ACCESS_TOKEN_SECRET
"""
from __future__ import annotations

import os
from pathlib import Path

import requests
from requests_oauthlib import OAuth1

API = "https://api.x.com/2"
TIMEOUT = 60


class XError(RuntimeError):
    """Raised when X rejects a request; the message carries X's response."""


def _auth() -> OAuth1:
    """Build OAuth 1.0a credentials from the environment."""
    names = ["X_API_KEY", "X_API_SECRET", "X_ACCESS_TOKEN", "X_ACCESS_TOKEN_SECRET"]
    missing = [n for n in names if not os.environ.get(n)]
    if missing:
        raise XError(f"Missing secrets: {', '.join(missing)}")
    return OAuth1(*(os.environ[n] for n in names))


def _check(resp: requests.Response, step: str) -> dict:
    """Return the JSON body or raise with X's error text."""
    if resp.status_code >= 300:
        raise XError(f"{step} failed: HTTP {resp.status_code} {resp.text[:800]}")
    return resp.json()


def upload_image(path: Path, auth: OAuth1) -> str:
    """Upload a JPEG and return its media id."""
    with path.open("rb") as fh:
        resp = requests.post(
            f"{API}/media/upload",
            auth=auth,
            files={"media": (path.name, fh, "image/jpeg")},
            data={"media_category": "tweet_image", "media_type": "image/jpeg"},
            timeout=TIMEOUT,
        )
    body = _check(resp, "Media upload")
    media_id = (body.get("data") or {}).get("id") or body.get("media_id_string")
    if not media_id:
        raise XError(f"Media upload returned no id: {body}")
    return str(media_id)


def create_post(text: str, media_id: str, auth: OAuth1) -> str:
    """Create the post and return its id."""
    resp = requests.post(
        f"{API}/tweets",
        auth=auth,
        json={"text": text, "media": {"media_ids": [media_id]}},
        timeout=TIMEOUT,
    )
    return str(_check(resp, "Create post")["data"]["id"])


def publish(text: str, image: Path) -> str:
    """Upload the image, post it with the text, and return the post URL."""
    auth = _auth()
    post_id = create_post(text, upload_image(image, auth), auth)
    return f"https://x.com/PuddleRunnerApp/status/{post_id}"
