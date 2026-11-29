"""Publish one image post to the PuddleRunner Instagram Business account.

Uses the same META_TOKEN as Facebook (a Page token for the Puddle Runner Page,
made with instagram_basic and instagram_content_publish). The Instagram account
must be a Business account linked to that Page.

Instagram's API only takes an image by public URL. The image is first uploaded
to the Facebook Page as an unpublished photo (not shown on the Page) and its
Facebook CDN address is handed to Instagram, so no extra hosting is needed.
"""
from __future__ import annotations

import time
from pathlib import Path
from typing import Any

import requests

from publish_facebook import GRAPH, TIMEOUT, FacebookError, _check, page_info


class InstagramError(FacebookError):
    """Raised when the Instagram Graph API rejects a request."""


def account_info() -> dict[str, str]:
    """Return the Instagram account id, username and the Page token to use (read-only)."""
    page = page_info()
    resp = requests.get(
        f"{GRAPH}/{page['id']}",
        params={"fields": "instagram_business_account{id,username}", "access_token": page["token"]},
        timeout=TIMEOUT,
    )
    body = _check(resp, "Instagram lookup")
    ig = body.get("instagram_business_account")
    if not ig:
        raise InstagramError(
            "No Instagram Business account is linked to the Puddle Runner Page, or the token lacks "
            "instagram_basic. Link the account to the Page and remake the token with the Instagram permissions."
        )
    return {"id": ig["id"], "username": ig.get("username", ""), "token": page["token"], "page_id": page["id"]}


def _hosted_url(image: Path, page_id: str, token: str) -> str:
    """Upload the image to the Page as an unpublished photo and return its public CDN URL."""
    with image.open("rb") as fh:
        resp = requests.post(
            f"{GRAPH}/{page_id}/photos",
            data={"published": "false", "temporary": "true", "access_token": token},
            files={"source": (image.name, fh, "image/jpeg")},
            timeout=TIMEOUT,
        )
    photo_id = _check(resp, "Image upload")["id"]
    info = _check(
        requests.get(f"{GRAPH}/{photo_id}", params={"fields": "images", "access_token": token}, timeout=TIMEOUT),
        "Image URL lookup",
    )
    images = sorted(info.get("images", []), key=lambda i: i.get("width", 0), reverse=True)
    if not images:
        raise InstagramError("Facebook returned no URL for the uploaded image")
    return images[0]["source"]


def _wait_ready(container_id: str, token: str, attempts: int = 20) -> None:
    """Poll the media container until Instagram has processed the image."""
    for _ in range(attempts):
        body = _check(
            requests.get(f"{GRAPH}/{container_id}", params={"fields": "status_code,status", "access_token": token}, timeout=TIMEOUT),
            "Container status",
        )
        code = body.get("status_code")
        if code == "FINISHED":
            return
        if code in {"ERROR", "EXPIRED"}:
            raise InstagramError(f"Instagram could not process the image: {body.get('status')}")
        time.sleep(3)
    raise InstagramError("Instagram took too long to process the image")


NOT_READY_SUBCODE = 2207027  # "The media is not ready for publishing, please wait for a moment"


def _publish_container(account_id: str, container_id: str, token: str, attempts: int = 6) -> dict[str, Any]:
    """Publish a processed container, waiting and retrying while Instagram says it is not ready yet.

    Instagram sometimes reports a container as FINISHED a few seconds before
    media_publish will accept it.
    """
    for attempt in range(attempts):
        resp = requests.post(
            f"{GRAPH}/{account_id}/media_publish",
            data={"creation_id": container_id, "access_token": token},
            timeout=TIMEOUT,
        )
        not_ready = False
        if resp.status_code == 400:
            try:
                not_ready = resp.json().get("error", {}).get("error_subcode") == NOT_READY_SUBCODE
            except ValueError:
                not_ready = False
        if not_ready and attempt < attempts - 1:
            time.sleep(10)
            continue
        return _check(resp, "Media publish")
    raise InstagramError("Instagram never accepted the media for publishing")


def publish(text: str, image: Path) -> str:
    """Post the image with its caption to Instagram and return the post URL."""
    acct = account_info()
    token = acct["token"]
    image_url = _hosted_url(image, acct["page_id"], token)
    container: dict[str, Any] = _check(
        requests.post(f"{GRAPH}/{acct['id']}/media", data={"image_url": image_url, "caption": text, "access_token": token}, timeout=TIMEOUT),
        "Media container",
    )
    _wait_ready(container["id"], token)
    media = _publish_container(acct["id"], container["id"], token)
    link = _check(
        requests.get(f"{GRAPH}/{media['id']}", params={"fields": "permalink", "access_token": token}, timeout=TIMEOUT),
        "Permalink lookup",
    )
    return link.get("permalink") or f"https://www.instagram.com/{acct['username']}/"
