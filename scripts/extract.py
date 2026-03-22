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
"""Extract Qullamaggie transcripts from DOCX files into structured JSON."""

import json
import re
import sys
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path

NAMESPACE = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
YOUTUBE_URL_RE = re.compile(r"https?://(?:www\.)?youtube\.com/watch\?v=([A-Za-z0-9_-]+)")


def extract_paragraphs(docx_path: Path) -> list[str]:
    """Extract all paragraph texts from a DOCX file."""
    with zipfile.ZipFile(docx_path) as z:
        tree = ET.parse(z.open("word/document.xml"))
    root = tree.getroot()
    paragraphs = root.findall(".//w:p", NAMESPACE)
    result = []
    for p in paragraphs:
        texts = p.findall(".//w:t", NAMESPACE)
        text = "".join(t.text or "" for t in texts)
        result.append(text)
    return result


def parse_docx(docx_path: Path, start_video_id: int) -> list[dict]:
    """Parse a single DOCX file into video transcript entries."""
    paragraphs = extract_paragraphs(docx_path)
    if not paragraphs:
        return []

    # First paragraph is the title header, skip it
    # Remaining paragraphs alternate: URL, transcript, URL, transcript, ...
    videos = []
    i = 1  # skip title
    while i < len(paragraphs) - 1:
        url_text = paragraphs[i].strip()
        transcript_text = paragraphs[i + 1].strip()

        match = YOUTUBE_URL_RE.search(url_text)
        if not match:
            i += 1
            continue

        youtube_id = match.group(1)
        video_id = start_video_id + len(videos)
        words = transcript_text.split()

        videos.append({
            "id": video_id,
            "youtube_url": url_text,
            "youtube_id": youtube_id,
            "source_file": docx_path.stem,
            "raw_text": transcript_text,
            "word_count": len(words),
            "char_count": len(transcript_text),
        })
        i += 2

    return videos


def main():
    source_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("/home/openclaw/git/qullamaggie")
    output_dir = Path(sys.argv[2]) if len(sys.argv) > 2 else Path("/home/openclaw/git/qullamaggie-mcp/knowledge")
    output_dir.mkdir(parents=True, exist_ok=True)

    # Find all DOCX files, sorted by part number
    docx_files = sorted(source_dir.glob("Qullamaggie_Part*_of_20.docx"))
    if not docx_files:
        print(f"No DOCX files found in {source_dir}", file=sys.stderr)
        sys.exit(1)

    print(f"Found {len(docx_files)} DOCX files")

    all_videos = []
    total_words = 0

    for docx_path in docx_files:
        start_id = len(all_videos) + 1
        videos = parse_docx(docx_path, start_id)
        file_words = sum(v["word_count"] for v in videos)
        total_words += file_words
        all_videos.extend(videos)
        print(f"  {docx_path.name}: {len(videos)} videos, {file_words:,} words")

    output = {
        "videos": all_videos,
        "metadata": {
            "total_videos": len(all_videos),
            "total_words": total_words,
            "total_chars": sum(v["char_count"] for v in all_videos),
            "source_files": len(docx_files),
        },
    }

    output_path = output_dir / "transcripts.json"
    with open(output_path, "w") as f:
        json.dump(output, f, indent=2, ensure_ascii=False)

    print(f"\nExtracted {len(all_videos)} videos, {total_words:,} words")
    print(f"Output: {output_path}")


if __name__ == "__main__":
    main()
