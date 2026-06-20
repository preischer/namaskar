# namaskar

Flight intelligence agents powered by [Seats.aero](https://seats.aero) and Claude.

## What it does

- **Search agent** — ask Claude in plain English to find award flights; it calls the Seats.aero API via tool use and summarises results
- **Price tracker** — periodically scrapes watched routes, stores history in SQLite, and fires alerts when points drop below your thresholds
- **History viewer** — see the best points prices per date across all past scrapes

## Setup

### 1. Install

```bash
pip install -e .
```

### 2. Set credentials

**Local dev** — copy `.env.example` to `.env` and fill in your keys:
```bash
cp .env.example .env
```

**Cloud Claude container** — add these as environment variables in your environment config:
- `SEATS_AERO_API_KEY` — your Seats.aero partner API key
- `ANTHROPIC_API_KEY` — your Anthropic API key (needed only for the `search` command)

Optional alert variables:
- `ALERT_EMAIL` — destination email for deal alerts
- `SMTP_USER` / `SMTP_PASSWORD` / `SMTP_HOST` — SMTP credentials for email
- `ALERT_WEBHOOK_URL` — Slack/Discord webhook URL
- `ALERT_THRESHOLD_ECONOMY` / `ALERT_THRESHOLD_BUSINESS` / `ALERT_THRESHOLD_FIRST` — points thresholds

## Usage

### Natural-language search (uses Claude)

```bash
namaskar search "Find business class awards from JFK to NRT in February 2027 under 80000 points"
```

### Track a route and alert on deals

```bash
# Single scrape pass
namaskar track -o JFK -d LHR -c business --days 180 --once

# Continuous polling every hour
namaskar track -o JFK -d NRT -c first --days 120 --interval 3600
```

### View price history

```bash
namaskar history -o JFK -d LHR -c business
```

### List available routes

```bash
namaskar routes
```

## Project structure

```
src/namaskar/
├── api/seats_aero.py      # Seats.aero Partner API client
├── agents/
│   ├── flight_search.py   # Claude agentic loop with tool use
│   └── price_tracker.py   # Deterministic scraper + alert engine
├── db/store.py            # SQLite persistence
├── alerts/notifier.py     # Console / email / webhook alerts
└── cli.py                 # Click CLI
```
