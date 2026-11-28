"""Publish one image post to the PuddleRunner Facebook Page with the Graph API.

Needs one environment variable, stored as a GitHub Actions secret:
  META_TOKEN  a Page access token for the Page (non-expiring when made from a
              long-lived user token, see the setup guide)
The Page id is read from the token, so no other configuration is needed.
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import requests

GRAPH_VERSION = os.environ.get("META_GRAPH_VERSION", "v23.0")
GRAPH = f"https://graph.facebook.com/{GRAPH_VERSION}"
TIMEOUT = 90


class FacebookError(RuntimeError):
    """Raised when the Graph API rejects a request; the message carries Meta's response."""


def _token() -> str:
    """Return the Page token from the environment."""
    token = os.environ.get("META_TOKEN", "").strip()
    if not token:
        raise FacebookError("Missing secret: META_TOKEN")
    return token


def _check(resp: requests.Response, step: str) -> dict[str, Any]:
    """Return the JSON body or raise with Meta's error text."""
    if resp.status_code >= 300:
        raise FacebookError(f"{step} failed: HTTP {resp.status_code} {resp.text[:800]}")
    return resp.json()


def page_info() -> dict[str, str]:
    """Return the id and name of the Page the token belongs to (read-only check)."""
    resp = requests.get(f"{GRAPH}/me", params={"fields": "id,name", "access_token": _token()}, timeout=TIMEOUT)
    return _check(resp, "Page lookup")


def publish(text: str, image: Path) -> str:
    """Post the image with its caption to the Page and return the post URL."""
    page = page_info()
    with image.open("rb") as fh:
        resp = requests.post(
            f"{GRAPH}/{page['id']}/photos",
            data={"message": text, "published": "true", "access_token": _token()},
            files={"source": (image.name, fh, "image/jpeg")},
            timeout=TIMEOUT,
        )
    body = _check(resp, "Photo post")
    post_id = body.get("post_id") or body.get("id")
    return f"https://www.facebook.com/{post_id}"
