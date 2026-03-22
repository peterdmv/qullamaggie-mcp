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
"""Fetch all 420 recap entries from fewmoredays.io RSS feed.

Outputs knowledge/video_dates.json:
  {
    "1": {"recap_num": 1, "date": "2019-10-01", "title": "My FIRST trading stream!", "permalink": "..."},
    ...
  }
"""

import json
import re
import time
import xml.etree.ElementTree as ET
from datetime import datetime
from pathlib import Path

import requests

KNOWLEDGE_DIR = Path(__file__).parent.parent / "knowledge"
RSS_BASE = "https://fewmoredays.io/feed/?paged={page}"
MAX_PAGES = 50  # 420 entries / 10 per page = 42 pages + buffer

# Matches: "N [some title with punctuation Month D, YYYY]"
# Date is always at the end before the closing ]
TITLE_RE = re.compile(
    r"^(\d+)\s+\[(.+?)\s+([A-Z][a-z]{2,8}\s+\d{1,2},\s*\d{4})\]\s*$"
)


def parse_date(s: str) -> str:
    """Convert 'Nov 15, 2021' → '2021-11-15'."""
    s = re.sub(r"\s+", " ", s.strip())
    for fmt in ["%b %d, %Y", "%B %d, %Y"]:
        try:
            return datetime.strptime(s, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return s  # Return as-is if parsing fails


def strip_trailing_punct(s: str) -> str:
    return s.rstrip(".!?,;: ").strip()


def parse_rss_page(xml_text: str) -> list[dict]:
    """Parse items from one RSS page."""
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as e:
        print(f"  XML parse error: {e}")
        return []

    channel = root.find("channel")
    if channel is None:
        return []

    entries = []
    for item in channel.findall("item"):
        title_el = item.find("title")
        link_el = item.find("link")
        if title_el is None or not title_el.text:
            continue

        raw_title = title_el.text.strip()
        permalink = (link_el.text or "").strip() if link_el is not None else ""

        m = TITLE_RE.match(raw_title)
        if not m:
            print(f"  WARNING: unmatched title format: {raw_title!r}")
            continue

        recap_num = int(m.group(1))
        recap_title = strip_trailing_punct(m.group(2))
        date_str = m.group(3).strip()

        entries.append({
            "recap_num": recap_num,
            "date": parse_date(date_str),
            "title": recap_title,
            "permalink": permalink,
        })

    return entries


def main():
    output_path = KNOWLEDGE_DIR / "video_dates.json"

    # Resume if partially done
    if output_path.exists():
        with open(output_path) as f:
            all_entries = json.load(f)
        print(f"Resuming: {len(all_entries)} existing entries loaded")
    else:
        all_entries = {}

    session = requests.Session()
    session.headers["User-Agent"] = "Mozilla/5.0 (compatible; qullamaggie-kb/1.0)"

    for page in range(1, MAX_PAGES + 1):
        url = RSS_BASE.format(page=page)
        try:
            r = session.get(url, timeout=15)
            r.raise_for_status()
        except Exception as e:
            print(f"Page {page}: ERROR {e}")
            break

        entries = parse_rss_page(r.text)
        if not entries:
            print(f"Page {page}: empty — done")
            break

        new_count = 0
        for e in entries:
            key = str(e["recap_num"])
            if key not in all_entries:
                new_count += 1
            all_entries[key] = e

        print(f"Page {page}: {len(entries)} entries ({new_count} new) | total={len(all_entries)}")

        # Save incrementally
        with open(output_path, "w") as f:
            json.dump(all_entries, f, indent=2, sort_keys=True, ensure_ascii=False)

        time.sleep(0.5)

    print(f"\nDone! {len(all_entries)} total recap entries saved to {output_path}")

    # Sanity check
    nums = sorted(int(k) for k in all_entries)
    if nums:
        print(f"Recap numbers: {nums[0]} – {nums[-1]}")
        gaps = [i for i in range(nums[0], nums[-1] + 1) if i not in set(nums)]
        if gaps:
            print(f"Gaps in numbering: {gaps[:20]}")


if __name__ == "__main__":
    main()
