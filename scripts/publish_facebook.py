"""Publish one image post to the PuddleRunner Facebook Page with the Graph API.

Needs one environment variable, stored as a GitHub Actions secret:
  META_TOKEN  a Page access token for the Page (non-expiring when made from a
              long-lived user token, see the setup guide). A user token also
              works: the Page token is then fetched from /me/accounts at run
              time, but the run stops working when that user token expires.
META_PAGE_ID (optional) defaults to the Puddle Runner Page.
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import requests

GRAPH_VERSION = os.environ.get("META_GRAPH_VERSION", "v27.0")
GRAPH = f"https://graph.facebook.com/{GRAPH_VERSION}"
TIMEOUT = 90
PAGE_ID = os.environ.get("META_PAGE_ID", "1557904994061740")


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
    """Return id, name, Page token and token kind for the Puddle Runner Page (read-only).

    If META_TOKEN is already the Page token, /me is the Page. If it is a user
    token, the Page token is looked up in /me/accounts.
    """
    token = _token()
    me = _check(requests.get(f"{GRAPH}/me", params={"fields": "id,name", "access_token": token}, timeout=TIMEOUT), "Token lookup")
    if me["id"] == PAGE_ID:
        return {"id": me["id"], "name": me["name"], "token": token, "kind": "page"}
    accounts = _check(
        requests.get(f"{GRAPH}/me/accounts", params={"fields": "id,name,access_token", "access_token": token}, timeout=TIMEOUT),
        "Page list",
    )
    for page in accounts.get("data", []):
        if page.get("id") == PAGE_ID:
            return {"id": page["id"], "name": page["name"], "token": page["access_token"], "kind": "user"}
    names = ", ".join(f"{p.get('name')} ({p.get('id')})" for p in accounts.get("data", [])) or "none"
    raise FacebookError(f"Token belongs to '{me['name']}' and cannot reach Page {PAGE_ID}. Pages it can manage: {names}")


def publish(text: str, image: Path) -> str:
    """Post the image with its caption to the Page and return the post URL."""
    page = page_info()
    with image.open("rb") as fh:
        resp = requests.post(
            f"{GRAPH}/{page['id']}/photos",
            data={"message": text, "published": "true", "access_token": page["token"]},
            files={"source": (image.name, fh, "image/jpeg")},
            timeout=TIMEOUT,
        )
    body = _check(resp, "Photo post")
    post_id = body.get("post_id") or body.get("id")
    return f"https://www.facebook.com/{post_id}"
