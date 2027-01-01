#!/usr/bin/env python3
"""Snapshot the About page's optional Blogger cards. No browser scripts or JSONP.

    python3 scripts/blog_feed.py dashboard/dist/data/blog.json
"""

import argparse
from datetime import datetime
from html.parser import HTMLParser
from http.client import HTTPException
import json
from pathlib import Path
import re
from urllib.request import Request, urlopen


BLOG = "https://khanmjk-outlet.blogspot.com"
POST_URL = re.compile(re.escape(BLOG) + r"/[0-9]{4}/[0-9]{2}/[A-Za-z0-9_%-]+\.html")
IMAGE_URL = re.compile(r"https://(?:blogger\.googleusercontent\.com|[1-4]\.bp\.blogspot\.com)/[^\s<>\\]+")
PAGE_SIZE = 25
MAX_PAGES = 4
MAX_BYTES = 4 * 1024 * 1024
TIMEOUT = 5


class PlainText(HTMLParser):
    """Keep visible text only. Never emit HTML, inline code, or style rules."""

    def __init__(self):
        super().__init__()
        self.parts = []
        self.hidden = []

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style", "template", "noscript", "iframe", "svg"}:
            self.hidden.append(tag)

    def handle_endtag(self, tag):
        if self.hidden and self.hidden[-1] == tag:
            self.hidden.pop()

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(data)


def plain(value, limit):
    parser = PlainText()
    parser.feed(value)
    parser.close()
    text = " ".join(" ".join(parser.parts).split())
    text = text.replace("<", "").replace(">", "")
    return text if len(text) <= limit else text[:limit - 1].rstrip() + "…"


def card(entry):
    """Project only the fields rendered by About. Never copy a raw feed item."""
    categories = entry.get("category", [])
    if categories and not any(c.get("term", "").lower() == "personametry" for c in categories):
        return None
    url = next((link["href"] for link in entry.get("link", [])
                if link.get("rel") == "alternate" and POST_URL.fullmatch(link.get("href", ""))), None)
    if not url:
        return None
    published = entry["published"]["$t"]
    datetime.fromisoformat(published.replace("Z", "+00:00"))
    title = plain(entry["title"]["$t"], 240)
    if not title:
        return None
    body = entry.get("summary", {}).get("$t") or entry.get("content", {}).get("$t", "")
    post = {
        "id": {"$t": plain(entry.get("id", {}).get("$t", url), 256)},
        "title": {"$t": title},
        "summary": {"$t": plain(body, 180)},
        "published": {"$t": published},
        "link": [{"rel": "alternate", "href": url}],
    }
    image = entry.get("media$thumbnail", {}).get("url", "")
    if isinstance(image, str) and len(image) <= 2048 and IMAGE_URL.fullmatch(image):
        post["media$thumbnail"] = {"url": image}
    return post


def fetch_posts(label):
    posts = {}
    start = 1
    for _ in range(MAX_PAGES):
        url = (f"{BLOG}/feeds/posts/default/-/{label}"
               f"?alt=json&max-results={PAGE_SIZE}&start-index={start}")
        request = Request(url, headers={"Accept": "application/json", "User-Agent": "Personametry/1"})
        with urlopen(request, timeout=TIMEOUT) as response:
            raw = response.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES:
            raise ValueError("Oversized Blogger response")
        feed = json.loads(raw)["feed"]
        entries = feed.get("entry", [])
        if not isinstance(entries, list) or len(entries) > PAGE_SIZE:
            raise ValueError("Invalid Blogger page")
        before = len(posts)
        for entry in entries:
            try:
                post = card(entry)
            except (AttributeError, KeyError, TypeError, ValueError):
                continue
            if post:
                posts[post["id"]["$t"]] = post
        start += len(entries)
        total = feed.get("openSearch$totalResults", {}).get("$t")
        if not entries or len(posts) == before or (total is not None and start > int(total)):
            break
        if total is None and len(entries) < PAGE_SIZE:
            break
    return list(posts.values())


def write_feed(destination):
    posts = []
    for label in ("personametry", "Personametry"):
        try:
            posts = fetch_posts(label)
        except (OSError, HTTPException, AttributeError, KeyError, TypeError, ValueError, RecursionError):
            continue
        if posts:
            break
    if not posts:
        print("::warning title=About page blog unavailable::No valid Personametry posts. "
              f"Check {BLOG}/feeds/posts/default/-/personametry?alt=json and the label, "
              "then rerun the build. Publishing an empty article list.")
    result = {"feed": {"entry": posts, "openSearch$totalResults": {"$t": str(len(posts))}}}
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(result) + "\n", encoding="utf-8")
    return len(posts)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    count = write_feed(parser.parse_args().destination)
    print(f"Validated article cards for About — {count}")
