# Weaver — SwagWatch pSEO Marketing Bot

Finds trending fashion images on Pinterest, matches them against the SwagWatch product catalog, creates branded composites, and pins them to SwagWatch boards for Pinterest SEO.

## How it works

```
Trending Pinterest (API) ──► Engine Discovery ──► Visual Search ──► Composer ──► Pin
      every 2h             detect garments          match per region        brand overlay    per board
```

Each cycle:
1. Fetches trending fashion pins from Pinterest
2. Runs SwagWatch **discovery** (garment detection + embedding) on each new image
3. Runs **visual search** per region (US, CA, GB, etc.) to find matching products
4. Gathers up to **3 best matches per region** across all detected garment segments
5. Composites a branded **split-screen image** (source outfit top 65%, match grid bottom 35%)
6. **Pins** the branded image to the region's board — linking back to the best product match

## Setup

### Prerequisites

- Python ≥ 3.11
- A running SwagWatch engine instance with discovery + visual search enabled
- A Pinterest Business account with API v5 access

### Install

```bash
cd weaver
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python3 render_logo.py      # pre-render the logo SVG to PNG
```

### Configure

Copy `.env.example` to `.env` and fill in:

```bash
cp .env.example .env
```

| Variable | Description |
|---|---|
| `ENGINE_URL` | SwagWatch engine base URL (default: `http://localhost:3001`) |
| `ENGINE_API_KEY` | Registered customer API key for the engine |
| `PINTEREST_ACCESS_TOKEN` | Pinterest API v5 OAuth Bearer token |
| `PINTEREST_BOARDS` | Comma-separated `REGION=BOARD_ID` pairs, e.g. `US=123,CA=456,GB=789` |
| `RUN_INTERVAL_HOURS` | How often to run (default: 2) |
| `PINTEREST_TRENDING_TOPIC` | Topic to fetch trending pins for (default: `fashion`) |

### Pinterest API Token

1. Create or log into a **Pinterest Business** account at https://business.pinterest.com
2. Go to **Settings → App Development → Create app**
3. Get your **Access Token** from the OAuth 2.0 flow
4. Create **boards** for each target region (e.g. "SwagWatch US", "SwagWatch Canada")
5. Copy each board's ID from the board URL: `pinterest.com/username/board-name/` → the ID is in the URL or API response
6. Set `PINTEREST_ACCESS_TOKEN` and `PINTEREST_BOARDS` in `.env`

### Get an Engine API Key

The engine requires a customer API key with access to `discovery` and `visual.search` features.
Generate one for Weaver via your B2B admin interface.

## Usage

### Run once (test)

```bash
source .venv/bin/activate
python -m weaver.main --run-once
```

### Dry run (no pinning)

```bash
python -m weaver.main --run-once --dry-run
```

This logs every step — discovery results, visual search matches, image dimensions — without actually calling Pinterest's create-pin endpoint.

### Run as a daemon (standalone loop)

```bash
python -m weaver.main
```

This starts an infinite loop, running every `RUN_INTERVAL_HOURS` (default 2).

## Production Deployment (systemd)

Deploy Weaver as a **systemd timer + oneshot service** on your server. This is cleaner than a sleep loop — systemd handles scheduling, logging, and restart-on-failure.

### 1. Choose a deployment directory

On the Optiplex, this might be alongside the engine:

```bash
sudo mkdir -p /opt/swagwatch/weaver
sudo chown -R weaver:weaver /opt/swagwatch/weaver
```

Or keep it in the project checkout:

```bash
WEAVER_DIR=/home/user/Documents/SwagWatch_App/weaver
```

### 2. Set up the environment

```bash
cd $WEAVER_DIR
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python3 render_logo.py
cp .env.example .env
# then edit .env with your credentials
```

### 3. Create the systemd user

```bash
sudo useradd --system --no-create-home --shell /usr/sbin/nologin weaver
```

### 4. Install the unit files

Edit `deploy/weaver.service` — replace `WEAVER_DIR_PLACEHOLDER` with the actual path:

```bash
sed 's|WEAVER_DIR_PLACEHOLDER|/opt/swagwatch/weaver|g' deploy/weaver.service | \
  sudo tee /etc/systemd/system/weaver.service
sudo cp deploy/weaver.timer /etc/systemd/system/
sudo systemctl daemon-reload
```

### 5. Enable and start the timer

```bash
sudo systemctl enable weaver.timer
sudo systemctl start weaver.timer
```

This runs Weaver every 2 hours (at `00:00`, `02:00`, `04:00`, etc. UTC).

### 6. Manual test

```bash
sudo systemctl start weaver
sudo journalctl -u weaver -f --output cat
```

### 7. Check the schedule

```bash
sudo systemctl list-timers weaver.timer
```

## Logs

```bash
# Follow live
sudo journalctl -u weaver -f

# Last 100 lines
sudo journalctl -u weaver -n 100 --no-pager

# Filter by date
sudo journalctl -u weaver --since "1 hour ago"
```

## Image Layout

Each composite pin is a 1200×1800 PNG (2:3 aspect ratio):

```
Original Pinterest image (centre-cropped, 1200×1170)
┌──────────────────────────────────────────┐
│                                          │
│           "Wow, that outfit"             │
│                                          │
├──────────────────────────────────────────┤
│ ┌──────────┐ ┌──────────┐ ┌──────────┐  │
│ │  Match 1  │ │  Match 2  │ │  Match 3  │  │
│ │  Name     │ │  Name     │ │  Name     │  │
│ │  Brand    │ │  Brand    │ │  Brand    │  │
│ │  $Price   │ │  $Price   │ │  $Price   │  │
│ └──────────┘ └──────────┘ └──────────┘  │
│         [ Get the dupes → ]             │
└──────────────────────────────────────────┘
```

## Project Structure

```
weaver/
├── weaver/
│   ├── __init__.py
│   ├── main.py               # Entry point + scheduler loop
│   ├── config.py              # Pydantic-settings config from .env
│   ├── pinterest_client.py    # Pinterest API v5 (trending + create pin)
│   ├── engine_client.py       # SwagWatch engine (discovery + visual search)
│   ├── composer.py            # Image compositing with Pillow
│   └── pipeline.py            # Orchestration: image → match → compose → pin
├── assets/
│   ├── logo.svg               # SwagWatch logo (source)
│   └── logo.png               # Pre-rendered PNG (run render_logo.py)
├── deploy/
│   ├── weaver.service         # systemd oneshot service unit
│   └── weaver.timer           # systemd timer (every 2 hours)
├── pyproject.toml
├── requirements.txt
├── .env.example
├── .env                       # (gitignored — local config)
├── state.json                 # (auto-generated — tracks processed pins)
├── render_logo.py             # SVG→PNG converter for systemd deployments
└── README.md
```

## pSEO Strategy

Each pin is optimised for Pinterest search:
- **Title**: `Product Name — by Brand — $Price | SwagWatch`
- **Description**: Product details + "Shop at SwagWatch — the smart outfit search engine"
- **Link**: Direct product URL (with affiliate tracking if configured, or product page)
- **Image**: 2:3 aspect ratio, split-screen with source outfit + product match grid
- **CTA**: "Get the dupes →" button — drives clicks from bargain-hunters
- **Frequency**: 1–3 new pins every 2 hours (one per configured region)

The split-screen layout is the key pSEO differentiator: users see the expensive original
outfit and immediately see affordable alternatives — the contrast is what drives the click.

## Limitations (MVP)

- Single source: Pinterest trending pins (one topic)
- No dedup against previously pinned products (only against source pin IDs)
- No analytics / pin-performance tracking yet
- No fallback if the trending API rate-limits
