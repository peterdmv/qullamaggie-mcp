#!/usr/bin/env python3
# Copyright 2026 Péter Dimitrov
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
"""Enrich transcripts.json with dates and ingest 60 missing stream recaps.

Steps:
1. Load knowledge/video_dates.json (420 recaps with dates from fewmoredays.io)
2. Fetch YouTube video titles for all 360 existing videos via oEmbed API
3. Match YouTube titles → recap titles to assign video_date, video_title, recap_num
4. For the 60 unmatched recaps (stream-only), scrape their page text
5. Append 60 new video entries to transcripts.json
6. Add video_date/video_title/recap_num to all existing knowledge/extracted/video_NNN.json

Run ONCE after fetch_dates.py.  Re-running is safe (cached YouTube titles are reused).
"""

import html as html_module
import json
import re
import time
from pathlib import Path

import requests

KNOWLEDGE_DIR = Path(__file__).parent.parent / "knowledge"
EXTRACTED_DIR = KNOWLEDGE_DIR / "extracted"

# --- HTML cleaning -----------------------------------------------------------
_SCRIPT_STYLE = re.compile(
    r"<(script|style)[^>]*>.*?</(script|style)>", re.DOTALL | re.IGNORECASE
)
_TAG = re.compile(r"<[^>]+>")
_CONTENT_MARKER = re.compile(r"/\s*By\s+\w+\s*", re.IGNORECASE)


def scrape_recap_text(html: str) -> str:
    """Extract the main body text from a fewmoredays.io recap page."""
    text = _SCRIPT_STYLE.sub("", html)
    text = _TAG.sub(" ", text)
    text = html_module.unescape(text)
    text = re.sub(r"\s+", " ", text).strip()

    # The main content starts after "/ By <author>" header area
    m = _CONTENT_MARKER.search(text)
    if m:
        text = text[m.end():].strip()

    # Trim trailing navigation/footer noise
    for marker in ["Leave a Comment", "Previous Post", "Next Post",
                   "Search for:", "All Rights Reserved"]:
        pos = text.find(marker)
        if 0 < pos < len(text) - 50:
            text = text[:pos].strip()
            break

    return text


# --- Title normalization for matching ----------------------------------------
_NON_WORD = re.compile(r"[^\w\s]")
_WS = re.compile(r"\s+")


_VIEWS_SUFFIX = re.compile(r"\s+[\d,]+\s+views?\s*$", re.IGNORECASE)


def normalize(t: str) -> str:
    # Strip appended view counts like "1,257 views" before normalizing
    t = _VIEWS_SUFFIX.sub("", t)
    t = t.lower()
    t = _NON_WORD.sub(" ", t)
    t = _WS.sub(" ", t).strip()
    return t


def title_match_score(a: str, b: str) -> float:
    """Jaccard similarity of word sets after normalization."""
    wa = set(normalize(a).split())
    wb = set(normalize(b).split())
    if not wa or not wb:
        return 0.0
    return len(wa & wb) / len(wa | wb)


# --- YouTube oEmbed ----------------------------------------------------------
def fetch_oembed_title(session: requests.Session, youtube_id: str) -> str | None:
    """Return YouTube video title, or None if unavailable."""
    url = (
        f"https://www.youtube.com/oembed"
        f"?url=https://www.youtube.com/watch?v={youtube_id}&format=json"
    )
    try:
        r = session.get(url, timeout=10)
        if r.status_code == 200:
            return r.json().get("title") or None
        return None  # 404 = private/deleted
    except Exception:
        return None


# ---------------------------------------------------------------------------

def main():
    # 1. Load recap metadata
    dates_path = KNOWLEDGE_DIR / "video_dates.json"
    if not dates_path.exists():
        raise SystemExit("ERROR: Run fetch_dates.py first to generate video_dates.json")
    with open(dates_path) as f:
        video_dates: dict[str, dict] = json.load(f)
    print(f"Loaded {len(video_dates)} recap entries from video_dates.json")

    # 2. Load transcripts
    transcripts_path = KNOWLEDGE_DIR / "transcripts.json"
    with open(transcripts_path) as f:
        transcripts = json.load(f)
    videos: list[dict] = transcripts["videos"]
    print(f"Loaded {len(videos)} existing videos")

    session = requests.Session()
    session.headers["User-Agent"] = "Mozilla/5.0 (compatible; qullamaggie-kb/1.0)"

    # 3. Fetch / cache YouTube titles
    yt_titles_path = KNOWLEDGE_DIR / "youtube_titles.json"
    if yt_titles_path.exists():
        with open(yt_titles_path) as f:
            yt_titles: dict[str, str | None] = json.load(f)
        print(f"Loaded {len(yt_titles)} cached YouTube titles")
    else:
        yt_titles = {}

    needs_fetch = [v for v in videos if v.get("youtube_id") and v["youtube_id"] not in yt_titles]
    if needs_fetch:
        print(f"Fetching {len(needs_fetch)} YouTube titles via oEmbed…")
        for i, v in enumerate(needs_fetch):
            yt_id = v["youtube_id"]
            title = fetch_oembed_title(session, yt_id)
            yt_titles[yt_id] = title
            if (i + 1) % 30 == 0:
                print(f"  {i + 1}/{len(needs_fetch)}")
                with open(yt_titles_path, "w") as f:
                    json.dump(yt_titles, f, ensure_ascii=False)
            time.sleep(0.15)
        with open(yt_titles_path, "w") as f:
            json.dump(yt_titles, f, ensure_ascii=False)
        print(f"Cached {len(yt_titles)} titles to {yt_titles_path}")

    # 4. Build recap lookup: normalized_title → recap_info
    recap_by_norm: dict[str, dict] = {}
    for key, info in video_dates.items():
        recap_by_norm[normalize(info["title"])] = info

    # 5. Match each existing video to a recap entry
    matched_recap_nums: set[int] = set()

    for v in videos:
        yt_id = v.get("youtube_id", "")
        yt_title = yt_titles.get(yt_id) if yt_id else None

        matched_info = None
        if yt_title:
            norm_yt = normalize(yt_title)
            # Exact normalized match
            if norm_yt in recap_by_norm:
                matched_info = recap_by_norm[norm_yt]
            else:
                # Fuzzy: Jaccard similarity ≥ 0.75
                best_score, best_info = 0.0, None
                for norm_recap, info in recap_by_norm.items():
                    score = title_match_score(yt_title, info["title"])
                    if score > best_score:
                        best_score, best_info = score, info
                if best_score >= 0.75:
                    matched_info = best_info

        if matched_info:
            v["video_date"] = matched_info["date"]
            v["video_title"] = matched_info["title"]
            v["recap_num"] = matched_info["recap_num"]
            matched_recap_nums.add(matched_info["recap_num"])
        else:
            v["video_date"] = None
            v["video_title"] = yt_title  # Keep YouTube title if we have it
            v["recap_num"] = None

    matched = sum(1 for v in videos if v.get("video_date"))
    print(f"\nMatched {matched}/{len(videos)} existing videos to recap dates")

    # 6. Identify missing recaps (on fewmoredays.io but not in YouTube KB)
    all_recap_nums = {int(k) for k in video_dates}
    missing_nums = sorted(all_recap_nums - matched_recap_nums)
    print(f"Missing (stream-only) recaps: {len(missing_nums)}")
    if missing_nums:
        print(f"  First 10: {missing_nums[:10]}")

    # Save for reference
    missing_path = KNOWLEDGE_DIR / "missing_recaps.json"
    with open(missing_path, "w") as f:
        json.dump(missing_nums, f, indent=2)

    # 7. Scrape missing recap pages and create new video entries
    next_id = max(v["id"] for v in videos) + 1
    new_entries: list[dict] = []

    print(f"\nScraping {len(missing_nums)} missing recap pages…")
    for i, recap_num in enumerate(missing_nums):
        info = video_dates[str(recap_num)]
        permalink = info["permalink"]
        print(f"  [{i + 1}/{len(missing_nums)}] recap #{recap_num}: {info['title'][:60]}")

        try:
            r = session.get(permalink, timeout=15)
            r.raise_for_status()
            body_text = scrape_recap_text(r.text)
        except Exception as e:
            print(f"    ERROR scraping: {e}")
            body_text = f"[Content unavailable: {e}]"

        words = body_text.split()
        new_entries.append({
            "id": next_id,
            "recap_num": recap_num,
            "youtube_url": None,
            "youtube_id": None,
            "source_file": None,
            "source": "fewmoredays.io",
            "video_date": info["date"],
            "video_title": info["title"],
            "raw_text": body_text,
            "word_count": len(words),
            "char_count": len(body_text),
        })
        next_id += 1

        if i < len(missing_nums) - 1:
            time.sleep(1.0)

    # 8. Append new entries and save transcripts.json
    videos.extend(new_entries)
    transcripts["metadata"]["total_videos"] = len(videos)
    transcripts["metadata"]["total_words"] = sum(v["word_count"] for v in videos)
    transcripts["metadata"]["total_chars"] = sum(v["char_count"] for v in videos)

    with open(transcripts_path, "w") as f:
        json.dump(transcripts, f, indent=2, ensure_ascii=False)
    print(f"\nSaved transcripts.json: {len(videos)} total videos "
          f"({len(new_entries)} new stream-only entries added)")

    # 9. Patch existing video_NNN.json files with date fields
    updated = 0
    for v in videos:
        vid = v["id"]
        json_path = EXTRACTED_DIR / f"video_{vid:03d}.json"
        if not json_path.exists():
            continue
        with open(json_path) as f:
            extracted = json.load(f)
        extracted["video_date"] = v.get("video_date")
        extracted["video_title"] = v.get("video_title")
        extracted["recap_num"] = v.get("recap_num")
        with open(json_path, "w") as f:
            json.dump(extracted, f, indent=2, ensure_ascii=False)
        updated += 1

    print(f"Updated {updated} extracted video_NNN.json files with date fields")

    # 10. Print summary of videos that need LLM extraction
    print(f"\n{'=' * 60}")
    print(f"ACTION REQUIRED: Run LLM extraction on {len(new_entries)} new videos")
    print(f"  Video IDs: {new_entries[0]['id']} – {new_entries[-1]['id']}" if new_entries else "")
    print(f"  These are stream-only recaps from fewmoredays.io")
    print(f"  Generate knowledge/extracted/video_NNN.json for each")
    print(f"  Then re-run scripts/build_indexes.py to rebuild all indexes")


if __name__ == "__main__":
    main()
