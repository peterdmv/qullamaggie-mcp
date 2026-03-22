# Qullamaggie MCP

An [MCP](https://modelcontextprotocol.io/) server that gives Claude structured access to Kristjan Kullamägi's ([@Qullamaggie](https://twitter.com/Qullamaggie)) trading wisdom, extracted from 437 stream sessions (Oct 2019 – Dec 2021).

The knowledge base covers ~2.5M words of trading commentary: entry and exit rules, setup criteria, quantitative thresholds, ticker discussions, and market regime observations — all queryable without loading full transcripts.

---

## Knowledge base

| Index | Contents |
|-------|----------|
| `knowledge/rules.json` | 3,980 deduplicated trading rules, ranked by frequency |
| `knowledge/setups.json` | 84 setup types with entry/exit criteria and keywords |
| `knowledge/criteria.json` | 193 quantitative thresholds (dollar volume, ADR%, float, etc.) |
| `knowledge/ticker_index.json` | 1,214 tickers with per-video context (direction, setup, outcome) |
| `knowledge/topic_index.json` | 2,419 topics mapped to source video IDs |
| `knowledge/transcripts.json` | Full raw text for all 437 sessions with dates |
| `knowledge/extracted/` | Per-video structured extraction (437 JSON files) |

Sources: 360 YouTube transcripts (speech-to-text) + 77 stream-only recaps from [fewmoredays.io](https://fewmoredays.io).

---

## MCP Tools

| Tool | Description |
|------|-------------|
| `query_trading_rules(category?, keyword?)` | Search rules by category (`entry`, `exit`, `risk_management`, `position_sizing`, `psychology`, `screening`, `market_regime`) and/or keyword |
| `get_setup_criteria(setup_type)` | Full criteria for a setup: `episodic_pivot`, `breakout`, `power_earnings_gap`, `flag_pattern`, `parabolic_short`, `gap_and_go`, `base_breakout`, `ipo_breakout` |
| `lookup_ticker(ticker)` | All sessions where a ticker was discussed, with setup type, direction, and outcome |
| `search_transcripts(query, max_results?)` | Full-text search across all raw transcripts |
| `load_transcript(video_id)` | Load a complete session transcript by ID (1–437) |
| `get_market_regime_rules(regime?)` | Rules filtered by market condition (`bull`, `bear`, `choppy`, etc.) |
| `analyze_setup(ticker, price_action_summary)` | Cross-reference described price action against all known setups, rules, and historical examples |

### Recommended workflow

```
1. get_setup_criteria    — does the price action match a known setup?
2. query_trading_rules   — what are the entry/exit/risk rules?
3. lookup_ticker         — has he traded this stock before?
4. load_transcript       — only when exact quotes or full context needed
```

---

## Installation

### Option A — HTTP server via Docker Compose (recommended)

Runs as a persistent daemon accessible from any device on your network or Tailscale tailnet.

```bash
git clone https://github.com/peterdmv/qullamaggie-mcp.git
cd qullamaggie-mcp
docker compose up -d
```

The server listens on port `9871`. MCP endpoint: `http://<host-ip>:9871/mcp`

Connect from **Claude Code** (`.mcp.json`):

```json
{
  "mcpServers": {
    "qullamaggie": {
      "type": "streamable-http",
      "url": "http://localhost:9871/mcp"
    }
  }
}
```

Connect from **Claude Desktop** (`%APPDATA%\Claude\claude_desktop_config.json` on Windows):

```json
{
  "mcpServers": {
    "qullamaggie": {
      "type": "streamable-http",
      "url": "http://<host-ip>:9871/mcp"
    }
  }
}
```

Connect from **claude.ai web**: Settings → Connectors → Add custom connector → `http://<host-ip>:9871/mcp`

### Option B — Stdio via Docker (local only)

One-shot container, launched on demand by the MCP client. No port exposed.

```bash
git clone https://github.com/peterdmv/qullamaggie-mcp.git
cd qullamaggie-mcp
docker build -t qullamaggie-mcp:latest .
```

Register in Claude Code (`.mcp.json`):

```json
{
  "mcpServers": {
    "qullamaggie": {
      "command": "docker",
      "args": ["run", "--rm", "-i", "qullamaggie-mcp:latest"]
    }
  }
}
```

### Option C — Run directly with uv

```bash
git clone https://github.com/peterdmv/qullamaggie-mcp.git
cd qullamaggie-mcp
uv run server.py
```

Register:

```json
{
  "mcpServers": {
    "qullamaggie": {
      "command": "uv",
      "args": ["run", "/path/to/qullamaggie-mcp/server.py"]
    }
  }
}
```

### Tailscale

If your server is on a [Tailscale](https://tailscale.com) tailnet, replace `<host-ip>` with the server's Tailscale IP (e.g. `100.x.x.x`) or its MagicDNS hostname. All tailnet peers can then connect to the same server instance.

---

## Pipeline scripts

The knowledge base is pre-built and committed. These scripts are only needed to extend or rebuild it.

| Script | Purpose |
|--------|---------|
| `scripts/extract.py` | Parse DOCX transcript files → `knowledge/transcripts.json` |
| `scripts/fetch_dates.py` | Scrape fewmoredays.io RSS → `knowledge/video_dates.json` (420 recap dates) |
| `scripts/enrich_transcripts.py` | Match YouTube titles to recaps, ingest stream-only sessions |
| `scripts/extract_missing.py` | LLM extraction for stream-only sessions (requires `ANTHROPIC_API_KEY`) |
| `scripts/build_indexes.py` | Rebuild all indexes from `knowledge/extracted/` |

To rebuild indexes after adding new extractions:

```bash
python scripts/build_indexes.py
```

---

## Disclaimer

This project is an independent fan effort. All trading commentary is attributed to Kristjan Kullamägi (Qullamaggie). Nothing here constitutes financial advice.

---

## License

Apache 2.0 — see [LICENSE](LICENSE).
