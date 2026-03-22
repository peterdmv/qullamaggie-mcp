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
"""Build consolidated indexes from per-video knowledge extractions.

Reads all knowledge/extracted/video_NNN.json files and produces:
- knowledge/rules.json        - Deduplicated trading rules by category
- knowledge/setups.json       - Setup type definitions with criteria
- knowledge/criteria.json     - Quantitative screening criteria
- knowledge/ticker_index.json - Ticker -> video references
- knowledge/topic_index.json  - Topic -> video IDs
"""

import json
import re
from collections import Counter, defaultdict
from pathlib import Path

KNOWLEDGE_DIR = Path(__file__).parent.parent / "knowledge"
EXTRACTED_DIR = KNOWLEDGE_DIR / "extracted"


def load_date_map() -> dict[int, str]:
    """Load video_id -> video_date from transcripts.json."""
    transcripts_path = KNOWLEDGE_DIR / "transcripts.json"
    if not transcripts_path.exists():
        return {}
    with open(transcripts_path) as f:
        data = json.load(f)
    return {
        v["id"]: v.get("video_date")
        for v in data.get("videos", [])
    }


def load_extractions() -> list[dict]:
    """Load all per-video extraction files."""
    files = sorted(EXTRACTED_DIR.glob("video_*.json"))
    if not files:
        print(f"No extraction files found in {EXTRACTED_DIR}")
        return []

    extractions = []
    for f in files:
        with open(f) as fh:
            extractions.append(json.load(fh))

    print(f"Loaded {len(extractions)} extraction files")
    return extractions


def normalize_rule(text: str) -> str:
    """Normalize rule text for deduplication."""
    text = text.lower().strip()
    text = re.sub(r"\s+", " ", text)
    # Remove trailing punctuation
    text = text.rstrip(".")
    return text


def build_rules(extractions: list[dict], date_map: dict[int, str]) -> dict:
    """Build consolidated, deduplicated rules index."""
    # Group rules by normalized text
    rule_groups: dict[str, list[dict]] = defaultdict(list)

    for ext in extractions:
        video_id = ext.get("video_id")
        for rule in ext.get("trading_rules", []):
            rule_text = rule.get("rule_text", "").strip()
            if not rule_text or len(rule_text) < 10:
                continue
            norm = normalize_rule(rule_text)
            rule_groups[norm].append({
                "original_text": rule_text,
                "category": rule.get("category", "general"),
                "confidence": rule.get("confidence", "implicit"),
                "video_id": video_id,
            })

    # Deduplicate: keep the longest/best version, count frequency
    rules = []
    for norm_text, group in rule_groups.items():
        # Pick the longest original text as canonical
        canonical = max(group, key=lambda r: len(r["original_text"]))
        # Most common category
        categories = [r["category"] for r in group]
        category = Counter(categories).most_common(1)[0][0]
        # Collect source videos
        video_ids = sorted(set(r["video_id"] for r in group if r["video_id"]))
        # Any explicit confidence?
        has_explicit = any(r["confidence"] == "explicit" for r in group)

        source_videos = [
            {"id": vid, "date": date_map.get(vid)}
            for vid in video_ids
        ]
        rules.append({
            "rule_text": canonical["original_text"],
            "category": category,
            "confidence": "explicit" if has_explicit else "implicit",
            "frequency": len(group),
            "source_videos": source_videos,
        })

    # Sort by frequency descending
    rules.sort(key=lambda r: r["frequency"], reverse=True)

    result = {
        "total_rules": len(rules),
        "categories": dict(Counter(r["category"] for r in rules)),
        "rules": rules,
    }

    print(f"  Rules: {len(rules)} unique (from {sum(r['frequency'] for r in rules)} total mentions)")
    return result


def build_setups(extractions: list[dict], date_map: dict[int, str]) -> dict:
    """Build consolidated setup definitions."""
    setup_groups: dict[str, list[dict]] = defaultdict(list)

    for ext in extractions:
        video_id = ext.get("video_id")
        for setup in ext.get("setups_described", []):
            setup_type = setup.get("setup_type", "").strip().lower().replace(" ", "_")
            if not setup_type:
                continue
            setup["video_id"] = video_id
            setup_groups[setup_type].append(setup)

    setups = {}
    for setup_type, instances in setup_groups.items():
        # Merge descriptions
        descriptions = [s.get("description", "") for s in instances if s.get("description")]
        entry_criteria = [s.get("entry_criteria", "") for s in instances if s.get("entry_criteria")]
        exit_criteria = [s.get("exit_criteria", "") for s in instances if s.get("exit_criteria")]
        keywords = []
        for s in instances:
            keywords.extend(s.get("keywords", []))
        keywords = sorted(set(keywords))

        video_ids = sorted(set(s["video_id"] for s in instances if s.get("video_id")))
        source_videos = [
            {"id": vid, "date": date_map.get(vid)}
            for vid in video_ids
        ]

        setups[setup_type] = {
            "description": max(descriptions, key=len) if descriptions else "",
            "entry_criteria": list(set(entry_criteria)),
            "exit_criteria": list(set(exit_criteria)),
            "keywords": keywords,
            "frequency": len(instances),
            "source_videos": source_videos,
        }

    result = {
        "total_setup_types": len(setups),
        "setups": dict(sorted(setups.items(), key=lambda x: x[1]["frequency"], reverse=True)),
    }

    print(f"  Setups: {len(setups)} types")
    return result


def build_criteria(extractions: list[dict], date_map: dict[int, str]) -> dict:
    """Build consolidated quantitative criteria index."""
    all_criteria = []

    for ext in extractions:
        video_id = ext.get("video_id")
        for criterion in ext.get("quantitative_criteria", []):
            criterion["video_id"] = video_id
            all_criteria.append(criterion)

    # Group by setup_type + metric for deduplication
    groups: dict[str, list[dict]] = defaultdict(list)
    for c in all_criteria:
        key = f"{c.get('setup_type', 'general')}|{c.get('metric', 'unknown')}"
        groups[key].append(c)

    consolidated = []
    for key, group in groups.items():
        # Keep the most specific (has a threshold value)
        best = max(group, key=lambda c: 1 if c.get("threshold") else 0)
        best["frequency"] = len(group)
        raw_ids = sorted(set(c.get("video_id") for c in group if c.get("video_id")))
        best["source_videos"] = [{"id": vid, "date": date_map.get(vid)} for vid in raw_ids]
        best.pop("video_id", None)
        consolidated.append(best)

    result = {
        "total_criteria": len(consolidated),
        "criteria": consolidated,
    }

    print(f"  Criteria: {len(consolidated)} unique thresholds")
    return result


def build_ticker_index(extractions: list[dict], date_map: dict[int, str]) -> dict:
    """Build ticker -> mentions index."""
    index: dict[str, list[dict]] = defaultdict(list)

    for ext in extractions:
        video_id = ext.get("video_id")
        for mention in ext.get("tickers_discussed", []):
            ticker = mention.get("ticker", "").upper().strip()
            if not ticker or len(ticker) > 6:
                continue
            index[ticker].append({
                "video_id": video_id,
                "video_date": date_map.get(video_id),
                "direction": mention.get("direction"),
                "setup_type": mention.get("setup_type"),
                "outcome": mention.get("outcome"),
                "notes": mention.get("notes", ""),
            })

    # Sort by number of mentions
    sorted_index = dict(sorted(index.items(), key=lambda x: len(x[1]), reverse=True))

    print(f"  Tickers: {len(sorted_index)} unique")
    return sorted_index


def build_topic_index(extractions: list[dict]) -> dict:
    """Build topic -> video IDs index."""
    index: dict[str, list[int]] = defaultdict(list)

    for ext in extractions:
        video_id = ext.get("video_id")
        for topic in ext.get("topics", []):
            topic_norm = topic.lower().strip()
            if topic_norm and video_id:
                index[topic_norm].append(video_id)

    # Deduplicate video IDs and sort by frequency
    for topic in index:
        index[topic] = sorted(set(index[topic]))

    sorted_index = dict(sorted(index.items(), key=lambda x: len(x[1]), reverse=True))

    print(f"  Topics: {len(sorted_index)} unique")
    return sorted_index


def main():
    print("Building indexes from extraction files...\n")

    date_map = load_date_map()
    print(f"  Date map: {sum(1 for v in date_map.values() if v)} dated videos out of {len(date_map)}")

    extractions = load_extractions()
    if not extractions:
        print("No extractions found. Run knowledge extraction first.")
        return

    rules = build_rules(extractions, date_map)
    setups = build_setups(extractions, date_map)
    criteria = build_criteria(extractions, date_map)
    ticker_index = build_ticker_index(extractions, date_map)
    topic_index = build_topic_index(extractions)

    # Write all indexes
    outputs = {
        "rules.json": rules,
        "setups.json": setups,
        "criteria.json": criteria,
        "ticker_index.json": ticker_index,
        "topic_index.json": topic_index,
    }

    for filename, data in outputs.items():
        path = KNOWLEDGE_DIR / filename
        with open(path, "w") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
        print(f"\nWrote {path}")

    print("\nDone!")


if __name__ == "__main__":
    main()
