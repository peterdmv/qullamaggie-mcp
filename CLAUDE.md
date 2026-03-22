# Qullamaggie Trading Knowledge Base

MCP server providing structured access to Kristjan Kullamägi's (Qullamaggie) trading wisdom extracted from 360 YouTube video transcripts (~2.24M words).

## Architecture

Three-layer knowledge access:
1. **Structured indexes** (primary) — Pre-extracted rules, setups, criteria, ticker references as JSON
2. **Selective transcript loading** (drill-down) — Load specific video transcripts for exact quotes/context
3. **Full-text search** (fallback) — Keyword search across raw transcripts

## Pipeline

1. `scripts/extract.py` — Parse 20 DOCX files → `knowledge/transcripts.json` (360 videos)
2. LLM extraction sessions — Extract structured knowledge → `knowledge/extracted/video_NNN.json`
3. `scripts/build_indexes.py` — Consolidate extractions → `knowledge/{rules,setups,criteria,ticker_index,topic_index}.json`

## MCP Tools

- `query_trading_rules(category?, keyword?)` — Search trading rules by category/keyword
- `get_setup_criteria(setup_type)` — Get criteria for a setup (episodic_pivot, breakout, etc.)
- `lookup_ticker(ticker)` — Historical discussion of a specific stock
- `search_transcripts(query, max_results?)` — Full-text search across transcripts
- `load_transcript(video_id)` — Load a full video transcript (1-360)
- `get_market_regime_rules(regime?)` — Rules for different market conditions
- `analyze_setup(ticker, price_action_summary)` — Cross-reference price action against all knowledge

## Analysis Workflow

When analyzing a stock:
1. Call `get_setup_criteria` for potentially matching setup types
2. Call `query_trading_rules` for entry/exit/risk rules
3. Call `lookup_ticker` for historical context
4. Call `load_transcript` only when exact quotes or deeper context needed

## Docker

```bash
docker compose build
docker compose run --rm qullamaggie-mcp  # test locally
```

Register in Claude Code:
```json
"mcpServers": {
  "qullamaggie": {
    "command": "docker",
    "args": ["run", "--rm", "-i", "qullamaggie-mcp:latest"]
  }
}
```
