"""Render post images from content/posts.yaml.

Each post becomes two JPEGs in out/:
  <id>-x.jpg   1600 x 900  (X)
  <id>-ig.jpg  1080 x 1350 (Instagram and Facebook, 4:5 portrait)

Usage:
  python scripts/render.py            # render every post
  python scripts/render.py p01 p02    # render selected posts
"""
from __future__ import annotations

import os
import re
import sys
from pathlib import Path
from typing import Any

import yaml
from jinja2 import Environment, FileSystemLoader, select_autoescape
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "out"
ASSETS = ROOT / "assets"

WIND_ICON = (
    '<svg viewBox="0 0 32 32" fill="none" stroke="currentColor" stroke-width="2.4" '
    'stroke-linecap="round"><path d="M4 11h18c7 0 7-8 1-8M2 17h27M7 23h12c7 0 7 7 1 7"/></svg>'
)

# Credit lines required by the photo licences (see assets/photos/SOURCES.md).
PHOTO_CREDITS: dict[str, str] = {
    "hero-fog.jpg": "Photo: Kimmo Räisänen, CC BY 2.0",
    "run-clear.jpg": "Photo: Robin McConnell, CC BY 2.0",
    "run-partly.jpg": "Photo: Robin McConnell, CC BY 2.0",
    "run-overcast.jpg": "Photo: Shixart1985, CC BY 2.0",
    "run-fog.jpg": "Photo: Alison Christine, CC BY 2.0",
    "run-rain.jpg": "Photo: Marlin Keesler, CC BY 2.0",
    "run-rain-night.jpg": "Photo: Dominik Schröder, CC0",
    "run-snow.jpg": "Photo: BLM Alaska, public domain",
    "run-night.jpg": "Photo: Leandro Neumann Ciuffo, CC BY 2.0",
    "run-heat.jpg": "Photo: Sgt. Bobby Yarbrough, public domain",
    "runner.jpg": "Photo: Shixart1985, CC BY 2.0",
}

# Background themes from the PuddleRunner palette (static/style.css in the app).
# Posts rotate through THEME_CYCLE unless a post sets `theme:` in posts.yaml.
THEMES: dict[str, dict[str, str]] = {
    "teal": {"bg": "#123f43", "ink": "#f2f7f4", "muted": "#b9d3cf", "eyebrow": "#ff7a45",
             "stat": "#ff5a1f", "url": "#dcebba", "mark_bg": "#dcebba", "mark_ink": "#0d2e31"},
    "cream": {"bg": "#f5f6f2", "ink": "#14211f", "muted": "#4c5a57", "eyebrow": "#a33208",
              "stat": "#ff5a1f", "url": "#123f43", "mark_bg": "#123f43", "mark_ink": "#dcebba"},
    "lime": {"bg": "#dcebba", "ink": "#123f43", "muted": "#2f6243", "eyebrow": "#a33208",
             "stat": "#a33208", "url": "#123f43", "mark_bg": "#123f43", "mark_ink": "#dcebba"},
    "orange": {"bg": "#ff5a1f", "ink": "#1a0c04", "muted": "#3d1606", "eyebrow": "#fff0e8",
               "stat": "#ffffff", "url": "#123f43", "mark_bg": "#123f43", "mark_ink": "#dcebba"},
}
THEME_CYCLE = ["teal", "cream", "lime", "orange"]

# Shrinks text a step at a time until it fits: one-line headlines (city names) to the card width,
# then the headline and stat until the whole text block fits the card height.
FIT_SCRIPT = """() => {
  const box = document.querySelector('.text');
  const parts = [document.querySelector('h1'), document.querySelector('.stat')].filter(Boolean);
  for (const el of document.querySelectorAll('h1.one-line, .stat, .t-value')) {
    const room = () => el.parentElement.clientWidth;
    for (let i = 0; i < 40 && el.scrollWidth > room() + 1; i++) {
      el.style.fontSize = (parseFloat(getComputedStyle(el).fontSize) * 0.95) + 'px';
    }
  }
  for (let i = 0; i < 40 && box.scrollHeight > box.clientHeight + 1; i++) {
    for (const el of parts) el.style.fontSize = (parseFloat(getComputedStyle(el).fontSize) * 0.95) + 'px';
  }
}"""

FORMATS = {
    "x": {"w": 1600, "h": 900, "wide": True, "s": 1.0},
    "ig": {"w": 1080, "h": 1350, "wide": False, "s": 1.0},
}


def load_posts() -> list[dict[str, Any]]:
    """Return the post list from content/posts.yaml."""
    data = yaml.safe_load((ROOT / "content" / "posts.yaml").read_text(encoding="utf-8"))
    posts = data["posts"]
    for index, post in enumerate(posts):
        post.setdefault("theme", THEME_CYCLE[index % len(THEME_CYCLE)])
        # YAML plain scalars keep "\\n" literally; turn it into a real line break.
        post["headline"] = str(post["headline"]).replace("\\n", "\n")
    return posts


def headline_size(post: dict[str, Any], wide: bool) -> int:
    """Pick a headline font size that fits the longest line in the layout."""
    longest = max(len(line) for line in post["headline"].split("\n"))
    if wide:
        width = 840 if post["layout"] == "photo" else 1300
    else:
        width = 920
    # Manrope at 750 weight averages about 0.52 em per character.
    size = int(width / (longest * 0.52))
    if post.get("pillar") == "live":
        cap = 130 if wide else 96  # city name: one line, never wraps
    elif post["layout"] == "stat":
        cap = 104
    elif post["layout"] == "photo":
        cap = 104 if wide else 112
    else:
        cap = 150 if wide else 124
    return max(48, min(cap, size))


def stat_size(post: dict[str, Any], wide: bool) -> int:
    """Pick a size for the large figure on stat cards."""
    width = 1300 if wide else 920
    cap = (260 if wide else 250) if post.get("pillar") == "live" else 200
    return max(90, min(cap, int(width / (max(1, len(str(post.get("stat", "")))) * 0.6))))


def render_html(post: dict[str, Any], fmt: str) -> str:
    """Build the HTML for one post in one format."""
    spec = FORMATS[fmt]
    env = Environment(loader=FileSystemLoader(ROOT / "templates"), autoescape=select_autoescape(["html"]))
    photo = post.get("photo")
    return env.get_template("card.html").render(
        post=post,
        theme=THEMES[post["theme"]],
        headline=post["headline"],
        fonts=(ASSETS / "fonts").as_uri(),
        photo_url=(ASSETS / "photos" / photo).as_uri() if photo else "",
        credit=PHOTO_CREDITS.get(photo or "", ""),
        wind=WIND_ICON,
        hsize=headline_size(post, spec["wide"]),
        ssize=stat_size(post, spec["wide"]),
        **spec,
    )


def render(ids: list[str] | None = None) -> list[Path]:
    """Render the selected bank posts (all when ids is empty) and return the files written."""
    return render_posts([p for p in load_posts() if not ids or p["id"] in ids])


def render_posts(posts: list[dict[str, Any]]) -> list[Path]:
    """Render post dicts (from the bank or built live) and return the files written."""
    OUT.mkdir(exist_ok=True)
    written: list[Path] = []
    with sync_playwright() as pw:
        executable = os.environ.get("CHROMIUM_PATH")  # optional override for local runs
        browser = pw.chromium.launch(executable_path=executable) if executable else pw.chromium.launch()
        for post in posts:
            post.setdefault("theme", "teal")
            if post["layout"] == "photo" and post.get("photo") not in PHOTO_CREDITS:
                raise ValueError(f"{post['id']}: photo {post.get('photo')!r} has no credit line")
            for fmt, spec in FORMATS.items():
                page = browser.new_page(viewport={"width": spec["w"], "height": spec["h"]})
                html_path = OUT / f"{post['id']}-{fmt}.html"
                html_path.write_text(render_html(post, fmt), encoding="utf-8")
                page.goto(html_path.as_uri(), wait_until="networkidle")
                page.evaluate("document.fonts.ready")
                page.evaluate(FIT_SCRIPT)
                target = OUT / f"{post['id']}-{fmt}.jpg"
                page.screenshot(path=str(target), type="jpeg", quality=90)
                html_path.unlink()
                page.close()
                written.append(target)
        browser.close()
    return written


if __name__ == "__main__":
    for path in render([a for a in sys.argv[1:] if re.fullmatch(r"p\d+", a)]):
        print(path.relative_to(ROOT))
