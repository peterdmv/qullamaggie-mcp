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
"""Run LLM extraction on the 77 new stream-only video entries (IDs 361-437).

Requires: ANTHROPIC_API_KEY environment variable set.

Reads raw_text from knowledge/transcripts.json for each new video,
calls Claude to extract structured trading knowledge, and saves
knowledge/extracted/video_NNN.json for each.

Re-running is safe: already-extracted files are skipped unless --force is passed.
After this script completes, run scripts/build_indexes.py to rebuild all indexes.
"""

import json
import os
import sys
import time
from pathlib import Path

import anthropic

KNOWLEDGE_DIR = Path(__file__).parent.parent / "knowledge"
EXTRACTED_DIR = KNOWLEDGE_DIR / "extracted"

EXTRACTION_PROMPT = """\
You are extracting structured trading knowledge from a recap of Qullamaggie's (Kristjan Kullamägi) live trading stream.

This recap was written by a third party (fewmoredays.io) summarizing the stream. Extract all trading knowledge exactly as Qullamaggie expressed it.

Return a JSON object with these fields:

{
  "video_id": <integer>,
  "youtube_url": null,
  "topics": ["list of topic strings, snake_case"],
  "tickers_discussed": [
    {
      "ticker": "SYMBOL",
      "direction": "long|short|watching",
      "setup_type": "episodic_pivot|breakout|flag_pattern|base_breakout|parabolic_short|earnings_gap|other",
      "outcome": "win|loss|stopped_out|still_holding|watching|unknown",
      "notes": "specific context about this trade/mention"
    }
  ],
  "trading_rules": [
    {
      "rule_text": "specific actionable rule Qullamaggie stated or implied",
      "category": "entry|exit|risk_management|position_sizing|psychology|screening|market_regime",
      "confidence": "explicit|implicit"
    }
  ],
  "setups_described": [
    {
      "setup_type": "name",
      "description": "what this setup looks like",
      "entry_criteria": "when/how to enter",
      "exit_criteria": "when/how to exit",
      "keywords": ["relevant", "keywords"]
    }
  ],
  "quantitative_criteria": [
    {
      "setup_type": "general|specific_setup_name",
      "metric": "dollar_volume|adr_percent|float|etc",
      "threshold": "specific value",
      "operator": "min|max|equals",
      "direction": "minimum|maximum|target"
    }
  ],
  "trade_examples": [
    {
      "ticker": "SYMBOL",
      "setup_type": "setup name",
      "direction": "long|short",
      "outcome": "win|loss|stopped_out",
      "lesson": "key lesson from this trade"
    }
  ],
  "market_regime_notes": "string describing market conditions Qullamaggie mentioned",
  "key_quotes": ["direct quotes or paraphrases of key insights"]
}

Rules:
- Extract ONLY what is in the text — do not invent trades or rules
- For tickers: only include stocks actually discussed, not just mentioned in passing
- For trading_rules: extract specific actionable principles, not general commentary
- Return valid JSON only, no markdown fences
- If a field has no content, use empty array [] or empty string ""

Video metadata:
  video_id: {video_id}
  date: {video_date}
  title: {video_title}
  source: fewmoredays.io recap (summarized by third party, not full transcript)

Recap text:
{raw_text}
"""


def extract_video(client: anthropic.Anthropic, video: dict) -> dict:
    """Call Claude to extract structured knowledge from one video."""
    prompt = EXTRACTION_PROMPT.format(
        video_id=video["id"],
        video_date=video.get("video_date", "unknown"),
        video_title=video.get("video_title", ""),
        raw_text=video["raw_text"],
    )

    message = client.messages.create(
        model="claude-haiku-4-5-20251001",
        max_tokens=4096,
        messages=[{"role": "user", "content": prompt}],
    )

    content = message.content[0].text.strip()
    # Strip markdown code fences if present
    if content.startswith("```"):
        content = content.split("\n", 1)[1]
        if content.endswith("```"):
            content = content.rsplit("```", 1)[0]

    extracted = json.loads(content)

    # Ensure required top-level fields and add metadata
    extracted["video_id"] = video["id"]
    extracted["video_date"] = video.get("video_date")
    extracted["video_title"] = video.get("video_title")
    extracted["recap_num"] = video.get("recap_num")
    extracted["source"] = "fewmoredays.io"

    return extracted


def main():
    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        print("ERROR: ANTHROPIC_API_KEY environment variable not set")
        print("  Export it with: export ANTHROPIC_API_KEY=sk-ant-...")
        sys.exit(1)

    force = "--force" in sys.argv

    # Load transcripts to get new video entries
    with open(KNOWLEDGE_DIR / "transcripts.json") as f:
        transcripts = json.load(f)

    new_videos = [
        v for v in transcripts["videos"]
        if v.get("source") == "fewmoredays.io"
    ]
    print(f"Found {len(new_videos)} stream-only videos to extract")

    # Filter to ones not yet extracted
    todo = []
    for v in new_videos:
        out_path = EXTRACTED_DIR / f"video_{v['id']:03d}.json"
        if out_path.exists() and not force:
            continue
        todo.append(v)

    if not todo:
        print("All videos already extracted. Use --force to re-extract.")
        return

    print(f"Extracting {len(todo)} videos (skipping {len(new_videos) - len(todo)} already done)")

    client = anthropic.Anthropic(api_key=api_key)
    EXTRACTED_DIR.mkdir(exist_ok=True)

    success, errors = 0, 0
    for i, video in enumerate(todo):
        out_path = EXTRACTED_DIR / f"video_{video['id']:03d}.json"
        print(f"  [{i + 1}/{len(todo)}] video_{video['id']:03d} recap#{video.get('recap_num')} "
              f"{video.get('video_date')} | {video.get('video_title', '')[:50]}")

        try:
            extracted = extract_video(client, video)
            with open(out_path, "w") as f:
                json.dump(extracted, f, indent=2, ensure_ascii=False)
            success += 1
        except json.JSONDecodeError as e:
            print(f"    JSON parse error: {e}")
            errors += 1
        except anthropic.APIError as e:
            print(f"    API error: {e}")
            errors += 1
            time.sleep(5)
        except Exception as e:
            print(f"    Error: {e}")
            errors += 1

        # Polite rate limiting
        if i < len(todo) - 1:
            time.sleep(0.5)

    print(f"\nDone: {success} extracted, {errors} errors")
    if success > 0:
        print("Now run: python scripts/build_indexes.py")


if __name__ == "__main__":
    main()
