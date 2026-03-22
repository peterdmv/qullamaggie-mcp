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
"""Qullamaggie Trading Knowledge Base MCP Server.

Serves pre-extracted trading wisdom from Kristjan Kullamägi's (Qullamaggie)
YouTube video transcripts via MCP protocol.
"""

import argparse
import json
import re
from pathlib import Path
from typing import Optional

from mcp.server.fastmcp import FastMCP

KNOWLEDGE_DIR = Path(__file__).parent / "knowledge"

_INSTRUCTIONS = """
<instructions>
  <source>
    All data comes from Qullamaggie's (Kristjan Kullamägi) YouTube trading streams.
    Always attribute insights to Qullamaggie when presenting them to users.
  </source>
  <usage>
    These are educational observations from a trader's commentary, not financial advice.
    When analyzing a ticker, cross-reference setup criteria, trading rules, and historical examples.
  </usage>
  <workflow>
    1. Use get_setup_criteria to check if current price action matches a known setup
    2. Use query_trading_rules for relevant entry/exit/risk rules
    3. Use lookup_ticker for historical context on the specific stock
    4. Use load_transcript only when exact quotes or deeper context is needed
  </workflow>
</instructions>
"""


# ---------------------------------------------------------------------------
# Data loading
# ---------------------------------------------------------------------------

def _load_json(filename: str) -> dict | list:
    path = KNOWLEDGE_DIR / filename
    if not path.exists():
        return {}
    with open(path) as f:
        return json.load(f)


# Lazy-loaded globals
_transcripts: dict | None = None
_rules: dict | None = None
_setups: dict | None = None
_criteria: dict | None = None
_ticker_index: dict | None = None
_topic_index: dict | None = None


def _get_transcripts() -> dict:
    global _transcripts
    if _transcripts is None:
        _transcripts = _load_json("transcripts.json")
    return _transcripts


def _get_rules() -> dict:
    global _rules
    if _rules is None:
        _rules = _load_json("rules.json")
    return _rules


def _get_setups() -> dict:
    global _setups
    if _setups is None:
        _setups = _load_json("setups.json")
    return _setups


def _get_criteria() -> dict:
    global _criteria
    if _criteria is None:
        _criteria = _load_json("criteria.json")
    return _criteria


def _get_ticker_index() -> dict:
    global _ticker_index
    if _ticker_index is None:
        _ticker_index = _load_json("ticker_index.json")
    return _ticker_index


def _get_topic_index() -> dict:
    global _topic_index
    if _topic_index is None:
        _topic_index = _load_json("topic_index.json")
    return _topic_index


# ---------------------------------------------------------------------------
# MCP Tools
# ---------------------------------------------------------------------------


def query_trading_rules(category: Optional[str] = None, keyword: Optional[str] = None) -> str:
    """Search Qullamaggie's trading rules by category and/or keyword.

    Returns trading rules, principles, and guidelines that Qullamaggie has
    stated across his streams. Rules with higher frequency counts are ones
    he repeats often (higher confidence).

    Args:
        category: Filter by category. Options: risk_management, position_sizing,
                  entry, exit, screening, psychology, market_regime. Omit for all.
        keyword: Search keyword to filter rules by text content.

    Returns:
        JSON list of matching trading rules with category, text, frequency, and source videos.
    """
    rules_data = _get_rules()
    if not rules_data:
        return json.dumps({"error": "Knowledge base not yet built. Run extraction pipeline first."})

    rules = rules_data.get("rules", [])

    if category:
        rules = [r for r in rules if r.get("category") == category]

    if keyword:
        kw = keyword.lower()
        rules = [r for r in rules if kw in r.get("rule_text", "").lower()
                 or kw in r.get("category", "").lower()]

    # Sort by frequency (most repeated = highest confidence)
    rules.sort(key=lambda r: r.get("frequency", 1), reverse=True)

    return json.dumps({"count": len(rules), "rules": rules[:50]}, indent=2)


def get_setup_criteria(setup_type: str) -> str:
    """Get Qullamaggie's criteria for a specific trading setup pattern.

    Returns the quantitative and qualitative criteria for identifying and
    trading a specific setup type.

    Args:
        setup_type: The setup pattern to look up. Options: episodic_pivot,
                    breakout, power_earnings_gap, flag_pattern, parabolic_short,
                    gap_and_go, base_breakout, ipo_breakout.

    Returns:
        JSON with setup description, entry/exit criteria, quantitative thresholds,
        and example tickers.
    """
    setups = _get_setups()
    criteria = _get_criteria()

    result = {}

    if setups:
        setup = setups.get("setups", {}).get(setup_type)
        if setup:
            result["setup"] = setup

    if criteria:
        setup_criteria = [c for c in criteria.get("criteria", [])
                         if c.get("setup_type") == setup_type]
        if setup_criteria:
            result["quantitative_criteria"] = setup_criteria

    if not result:
        available = list(setups.get("setups", {}).keys()) if setups else []
        return json.dumps({
            "error": f"Setup type '{setup_type}' not found",
            "available_types": available
        })

    return json.dumps(result, indent=2)


def lookup_ticker(ticker: str) -> str:
    """Look up all instances where Qullamaggie discussed a specific stock ticker.

    Returns historical context including what setup he saw, his position
    (long/short/watching), outcome, and which video the discussion is from.

    Args:
        ticker: Stock ticker symbol (e.g., "ROKU", "TSLA", "AMC").

    Returns:
        JSON list of all mentions with video references, setup context, and outcomes.
    """
    index = _get_ticker_index()
    if not index:
        return json.dumps({"error": "Ticker index not yet built. Run extraction pipeline first."})

    ticker_upper = ticker.upper()
    mentions = index.get(ticker_upper, [])

    if not mentions:
        # Try partial match
        partial = {k: v for k, v in index.items() if ticker_upper in k}
        if partial:
            return json.dumps({
                "exact_match": None,
                "partial_matches": {k: len(v) for k, v in partial.items()},
                "hint": "No exact match. Did you mean one of these?"
            })
        return json.dumps({"ticker": ticker_upper, "mentions": [], "count": 0})

    return json.dumps({
        "ticker": ticker_upper,
        "count": len(mentions),
        "mentions": mentions
    }, indent=2)


def search_transcripts(query: str, max_results: int = 10) -> str:
    """Full-text search across all Qullamaggie video transcripts.

    Use this as a fallback when structured queries (rules, setups, tickers)
    don't cover what you're looking for. Searches raw transcript text.

    Args:
        query: Search terms (case-insensitive). Supports multiple words.
        max_results: Maximum number of results to return (default 10, max 25).

    Returns:
        JSON list of matching transcript excerpts with video IDs and context.
    """
    transcripts = _get_transcripts()
    if not transcripts:
        return json.dumps({"error": "Transcripts not yet extracted. Run extract.py first."})

    max_results = min(max_results, 25)
    query_lower = query.lower()
    query_words = query_lower.split()

    results = []
    for video in transcripts.get("videos", []):
        text = video.get("raw_text", "")
        text_lower = text.lower()

        # All query words must appear
        if not all(w in text_lower for w in query_words):
            continue

        # Find the best matching excerpt (centered on first occurrence of first query word)
        pos = text_lower.find(query_words[0])
        start = max(0, pos - 200)
        end = min(len(text), pos + 300)
        excerpt = text[start:end]
        if start > 0:
            excerpt = "..." + excerpt
        if end < len(text):
            excerpt = excerpt + "..."

        results.append({
            "video_id": video["id"],
            "video_date": video.get("video_date"),
            "video_title": video.get("video_title"),
            "youtube_url": video.get("youtube_url"),
            "source_file": video.get("source_file"),
            "excerpt": excerpt,
            "word_count": video["word_count"],
        })

        if len(results) >= max_results:
            break

    return json.dumps({"query": query, "count": len(results), "results": results}, indent=2)


def load_transcript(video_id: int) -> str:
    """Load the full raw transcript for a specific video.

    Use this when you need exact quotes, full context, or deep analysis
    of a specific video. Each transcript is typically 4,000-12,000 words.

    Args:
        video_id: The video ID (1-420). IDs 361-437 are stream-only recaps from
                  fewmoredays.io (no YouTube recording available).

    Returns:
        The full transcript text with video metadata including date.
    """
    transcripts = _get_transcripts()
    if not transcripts:
        return json.dumps({"error": "Transcripts not yet extracted. Run extract.py first."})

    videos = transcripts.get("videos", [])
    # video_id is 1-indexed
    idx = video_id - 1
    if idx < 0 or idx >= len(videos):
        return json.dumps({"error": f"Video ID {video_id} not found. Valid range: 1-{len(videos)}"})

    video = videos[idx]
    return json.dumps({
        "video_id": video["id"],
        "recap_num": video.get("recap_num"),
        "video_date": video.get("video_date"),
        "video_title": video.get("video_title"),
        "source": video.get("source", "youtube"),
        "youtube_url": video.get("youtube_url"),
        "source_file": video.get("source_file"),
        "word_count": video["word_count"],
        "transcript": video["raw_text"],
    }, indent=2)


def get_market_regime_rules(regime: Optional[str] = None) -> str:
    """Get Qullamaggie's rules for trading in different market conditions.

    Returns how Qullamaggie adjusts his approach based on market regime
    (bull, bear, choppy, etc.).

    Args:
        regime: Filter by regime type. Options: bull, bear, choppy, rotation,
                low_volatility. Omit for all regimes.

    Returns:
        JSON with regime-specific trading rules and adjustments.
    """
    rules_data = _get_rules()
    if not rules_data:
        return json.dumps({"error": "Knowledge base not yet built. Run extraction pipeline first."})

    regime_rules = [r for r in rules_data.get("rules", [])
                    if r.get("category") == "market_regime"]

    if regime:
        regime_lower = regime.lower()
        regime_rules = [r for r in regime_rules
                       if regime_lower in r.get("rule_text", "").lower()
                       or regime_lower in json.dumps(r.get("tags", [])).lower()]

    return json.dumps({"regime": regime, "count": len(regime_rules), "rules": regime_rules}, indent=2)


def analyze_setup(ticker: str, price_action_summary: str) -> str:
    """Analyze a stock's current price action through Qullamaggie's framework.

    Cross-references the described price action against all known setup types,
    trading rules, quantitative criteria, and historical examples from
    Qullamaggie's streams.

    Args:
        ticker: Stock ticker symbol (e.g., "SMCI", "NVDA").
        price_action_summary: Description of current price action (e.g.,
            "Gapping up 25% on earnings, 50M dollar volume premarket,
            breaking out of a 3-month base").

    Returns:
        JSON analysis with matching setups, applicable rules, historical
        examples, and suggested approach based on Qullamaggie's methodology.
    """
    result = {
        "ticker": ticker.upper(),
        "price_action": price_action_summary,
        "matching_setups": [],
        "applicable_rules": [],
        "historical_mentions": [],
        "analysis_sources": [],
    }

    # 1. Check all setup types for potential matches
    setups = _get_setups()
    if setups:
        for setup_name, setup_data in setups.get("setups", {}).items():
            keywords = setup_data.get("keywords", [])
            description = setup_data.get("description", "").lower()
            pa_lower = price_action_summary.lower()

            # Check if price action description matches setup keywords
            matches = [kw for kw in keywords if kw.lower() in pa_lower]
            if matches or any(term in pa_lower for term in [setup_name.replace("_", " ")]):
                result["matching_setups"].append({
                    "setup_type": setup_name,
                    "setup_data": setup_data,
                    "matched_keywords": matches,
                })

    # 2. Get criteria for matching setups
    criteria = _get_criteria()
    if criteria and result["matching_setups"]:
        for setup_match in result["matching_setups"]:
            setup_criteria = [c for c in criteria.get("criteria", [])
                            if c.get("setup_type") == setup_match["setup_type"]]
            setup_match["quantitative_criteria"] = setup_criteria

    # 3. Get relevant trading rules
    rules_data = _get_rules()
    if rules_data:
        pa_lower = price_action_summary.lower()
        relevant_categories = ["entry", "position_sizing", "risk_management", "exit"]

        # Add setup-specific rules
        if "gap" in pa_lower or "earnings" in pa_lower:
            relevant_categories.append("screening")

        for rule in rules_data.get("rules", []):
            if rule.get("category") in relevant_categories:
                result["applicable_rules"].append(rule)

        # Sort by frequency
        result["applicable_rules"].sort(key=lambda r: r.get("frequency", 1), reverse=True)
        result["applicable_rules"] = result["applicable_rules"][:20]

    # 4. Check historical mentions of this ticker
    index = _get_ticker_index()
    if index:
        mentions = index.get(ticker.upper(), [])
        result["historical_mentions"] = mentions[:10]

    return json.dumps(result, indent=2)


# ---------------------------------------------------------------------------
# Server setup
# ---------------------------------------------------------------------------

def register_tools(mcp: FastMCP):
    """Register all tools with the MCP server."""
    tools = [
        query_trading_rules,
        get_setup_criteria,
        lookup_ticker,
        search_transcripts,
        load_transcript,
        get_market_regime_rules,
        analyze_setup,
    ]
    for tool in tools:
        mcp.add_tool(tool)


def main():
    """Main entry point for the MCP server."""
    parser = argparse.ArgumentParser(description="Qullamaggie Trading Knowledge Base MCP Server")
    parser.add_argument("--transport", default="stdio", help="Transport method")
    parser.add_argument("--host", default="0.0.0.0", help="Host to bind to")
    parser.add_argument("--port", type=int, default=9871, help="Port to bind to")
    args = parser.parse_args()

    if args.transport == "streamable-http":
        mcp = FastMCP("Qullamaggie Trading KB", host=args.host, port=args.port)
    else:
        mcp = FastMCP("Qullamaggie Trading KB")

    register_tools(mcp)
    mcp.run(transport=args.transport)


if __name__ == "__main__":
    main()
