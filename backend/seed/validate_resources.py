"""Confirm every video ID in resources.json through YouTube oEmbed and drop the ones that fail.

oEmbed answers 200 only for videos that exist and may be embedded. Run while online:
    python backend/seed/validate_resources.py
If YouTube cannot be reached at all, the file is left untouched.
"""
import json
import sys
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

PATH = Path(__file__).with_name("resources.json")


def check(resource):
    """Return (resource or None, reachable)."""
    watch = "https://www.youtube.com/watch?v=" + resource["youtube_id"]
    url = "https://www.youtube.com/oembed?format=json&url=" + urllib.parse.quote(watch, safe="")
    try:
        with urllib.request.urlopen(url, timeout=20) as response:
            info = json.load(response)
    except urllib.error.HTTPError:
        return None, True
    except (urllib.error.URLError, TimeoutError, ValueError):
        return resource, False
    return {**resource, "title": info["title"], "channel": info.get("author_name")}, True


def main():
    resources = json.loads(PATH.read_text(encoding="utf-8"))
    with ThreadPoolExecutor(6) as pool:
        results = list(pool.map(check, resources))
    if not all(reachable for _, reachable in results):
        print("YouTube could not be reached for some videos; resources.json left unchanged.")
        return 1
    kept = [r for r, _ in results if r]
    PATH.write_text(json.dumps(kept, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"Verified {len(kept)} videos, dropped {len(resources) - len(kept)}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
