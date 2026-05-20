# WhatsApp Lead Automation — AI-Powered Sales System

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-blue)
![Node.js 18+](https://img.shields.io/badge/Node.js-18%2B-green)

An end-to-end WhatsApp sales automation system that finds leads, sends cold DMs, follows up automatically, and closes deals using AI-powered Hormozi-style sales tactics — entirely self-hosted.

---

## 🏗 Architecture

```
┌─────────────────────────────────────────────────────────────────────┐
│                      WhatsApp Lead Automation                       │
├─────────────────────────────────────────────────────────────────────┤
│                                                                     │
│  ┌─────────────┐     ┌──────────────┐     ┌─────────────────────┐  │
│  │  Google Maps │     │   leads.csv  │     │   contacted_numbers │  │
│  │   Scraper    │────▶│  (CSV DB)    │◀────│   .txt (blocklist)  │  │
│  │  (watchdog)  │     │              │     │                     │  │
│  └─────────────┘     └──────┬───────┘     └─────────────────────┘  │
│                              │                                      │
│              ┌───────────────┴───────────────┐                      │
│              │      cold_outreach.py          │                      │
│              │   (3 DMs/day, 300s gap)        │                      │
│              └───────────────┬───────────────┘                      │
│                              │                                      │
│                              ▼                                      │
│              ┌───────────────────────────────┐                      │
│              │     WhatsApp Bridge           │                      │
│              │  (Baileys — connects to WA)   │                      │
│              │  LID mapping, /send, /health  │                      │
│              └────────────┬──────────────────┘                      │
│                           │                                         │
│              ┌────────────┴────────────┐                            │
│              ▼                        ▼                             │
│  ┌────────────────────┐   ┌──────────────────────┐                  │
│  │  webhook_receiver  │   │  auto_followup.py    │                  │
│  │  .py (port 3001)   │   │  (Day 2/4/7/9 seq)   │                  │
│  └─────────┬──────────┘   └──────────────────────┘                  │
│            │                                                        │
│            ▼                                                        │
│  ┌────────────────────┐                                             │
│  │ hormozi_ai_closer  │                                             │
│  │ .py (Gemini AI)    │────▶ Telegram Deal Alert (on close)        │
│  └────────────────────┘                                             │
│                                                                     │
└─────────────────────────────────────────────────────────────────────┘
```

## ✨ Features

| Feature | Description |
|---------|-------------|
| **Cold DM Outreach** | Sends 3 personalized DMs/day with 300s gap between messages (warmup-safe) |
| **AI-Powered Replies** | Google Gemini responds to leads using Hormozi closing tactics (value stacking, reversal, assumptive close) |
| **4-Step Follow-Up** | Automated follow-up sequence at Day 2 / Day 4 / Day 7 / Day 9 |
| **Auto-Scrape Watchdog** | Automatically scrapes Google Maps for new leads when cold stock drops below 40 |
| **Telegram Deal Alerts** | Instant Telegram notification when a lead gives business details (potential close) |
| **3-Layer Dedup** | Never message the same person twice — CSV status + outreach.log history + manual blocklist |
| **Fully Configurable** | All business-specific values in a single `config.yaml` — no hardcoded data |

## 📋 Prerequisites

- **Node.js** 18+ (for WhatsApp Baileys bridge)
- **Python** 3.10+ (for all automation scripts)
- **npm packages**: `@whiskeysockets/baileys`, `pino`
- **Python packages**: `pyyaml`
- **Google Gemini API key** ([get one free](https://aistudio.google.com/apikey))
- **Telegram Bot Token** ([create via @BotFather](https://t.me/botfather))
- **WhatsApp phone number** (dedicated number recommended)

## 🚀 Quick Start

### 1. Clone and setup
```bash
git clone https://github.com/your-org/whatsapp-lead-automation.git
cd whatsapp-lead-automation
chmod +x setup.sh
./setup.sh
```

### 2. Install Node.js dependencies
```bash
npm install @whiskeysockets/baileys pino
```

### 3. Install Python dependencies
```bash
pip install pyyaml
```

### 4. Configure your business
Edit `config.yaml` with your business details:
```yaml
business:
  name: "{{BUSINESS_NAME}}"
  price: "₹4,000"
  sample_sites:
    - "{{SAMPLE_LINK_1}}"
    - "{{SAMPLE_LINK_2}}"

gemini:
  api_key: "{{GEMINI_API_KEY}}"

telegram:
  bot_token: "{{TELEGRAM_BOT_TOKEN}}"
  chat_id: "{{TELEGRAM_CHAT_ID}}"
```

### 5. Start the WhatsApp Bridge
```bash
node src/bridge.js
```
Scan the QR code with WhatsApp on your phone.

### 6. Start the webhook receiver & set up cron
```bash
# In a separate terminal:
python3 src/webhook_receiver.py

# Set up cron jobs:
crontab -e
# Add:
0 9 * * * /path/to/whatsapp-lead-automation/cron/warmup_daily_outreach.sh
*/30 10-21 * * * /path/to/whatsapp-lead-automation/cron/auto_followup_sequence.sh
```

## ⚙️ Per-Business Configuration

| Placeholder | config.yaml Key | Description | Example |
|-------------|----------------|-------------|---------|
| `{{BUSINESS_NAME}}` | `business.name` | Your company/brand name | "My Design Studio" |
| `{{PRICE}}` | `business.price` | Price display string | "₹4,000" |
| `{{SAMPLE_LINK_1}}` | `business.sample_sites[0]` | First sample website URL | "https://example1.com" |
| `{{SAMPLE_LINK_2}}` | `business.sample_sites[1]` | Second sample website URL | "https://example2.com" |
| `{{GEMINI_API_KEY}}` | `gemini.api_key` | Google Gemini API key | "AIza..." |
| `{{TELEGRAM_BOT_TOKEN}}` | `telegram.bot_token` | Telegram bot token from @BotFather | "123:ABC" |
| `{{TELEGRAM_CHAT_ID}}` | `telegram.chat_id` | Your Telegram user chat ID | "123456789" |

## 📁 File Reference

| File | Purpose |
|------|---------|
| `src/bridge.js` | WhatsApp Baileys bridge — manages connection, LID mapping, /send and /health endpoints |
| `src/webhook_receiver.py` | HTTP server (port 3001) that forwards incoming messages to the AI closer |
| `src/hormozi_ai_closer.py` | AI sales agent using Google Gemini with Hormozi closing tactics |
| `src/cold_outreach.py` | Sends cold DMs to eligible leads (3/day with 300s gap) |
| `src/auto_followup.py` | 4-step follow-up sequence (Day 2/4/7/9) |
| `src/outreach_guard.py` | 3-layer dedup protection — CSV, log history, and blocklist |
| `src/auto_scrape_watchdog.py` | Automatic Google Maps scraper when cold leads run low |
| `src/gen_pipeline_data.py` | Generates pipeline dashboard data with token cost estimates |
| `config.yaml` | Single configuration file for all business-specific values |
| `leads.csv` | Lead database — name, niche, area, phone, status, follow-up tracking |
| `contacted_numbers.txt` | Manual blocklist — numbers you never want to contact |
| `cron/warmup_daily_outreach.sh` | Cron wrapper for cold outreach |
| `cron/auto_followup_sequence.sh` | Cron wrapper for automated follow-ups |

## 🐛 Troubleshooting

| Issue | Check |
|-------|-------|
| No reply to leads | Webhook receiver running? Bridge connected? Lead in CSV? |
| Gemini 503 errors | Built-in retry (3 attempts). Check API key quota. |
| Double-sending | Run `python3 src/outreach_guard.py` to see blocked numbers |
| Bridge won't connect | Delete `session/` dir and re-pair |
| Follow-ups not sending | Check `initial_contact_date` in CSV. Run with `--dry-run` |
| No Telegram alerts | Bot token and chat ID correct? Send `/start` to bot first. |

See [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md) for full details.

## 🙏 Credits

Built with:
- **[WhiskeySockets/Baileys](https://github.com/WhiskeySockets/Baileys)** — WhatsApp Web API for Node.js
- **[Google Gemini](https://ai.google.dev/)** — AI-powered sales conversations
- **[Telegram Bot API](https://core.telegram.org/bots/api)** — Deal alert notifications
- **[Playwright](https://playwright.dev/)** — Google Maps scraping
- Sales methodology inspired by **Alex Hormozi** — `$100M Offers` and `$100M Leads`

## 📄 License

MIT — use freely, modify, and distribute. No attribution required but appreciated.
