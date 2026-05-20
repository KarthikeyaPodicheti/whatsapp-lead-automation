#!/usr/bin/env python3
"""Generates pipeline_data.json for the web dashboard — now with system status + costs."""
import csv, json, datetime, os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
LEADS_CSV = str(BASE_DIR / "leads.csv")
OUTPUT = str(BASE_DIR / "pipeline_data.json")
STATE_FILE = str(BASE_DIR / "reply_state.json")

with open(LEADS_CSV) as f:
    rows = list(csv.DictReader(f))

total = len(rows)
cold = sum(1 for r in rows if r['status'] == 'cold')
sent = sum(1 for r in rows if r['status'] == 'sent')
followup_1 = sum(1 for r in rows if r['status'] == 'followup_1')
followup_2 = sum(1 for r in rows if r['status'] == 'followup_2')
replied = sum(1 for r in rows if r['status'] == 'replied')
closed = sum(1 for r in rows if r['status'] == 'closed')
failed = sum(1 for r in rows if r['status'] == 'failed')
existing_website = sum(1 for r in rows if r['status'] == 'existing_website')

revenue = closed * 4000
target = 100000
progress_pct = round(revenue / target * 100, 1)

today = datetime.date.today().isoformat()
sent_today = sum(1 for r in rows if r['last_contact_date'] == today)

# Niche breakdown (cold leads only)
niches = {}
for r in rows:
    n = r.get('niche', '').strip()
    if n:
        niches[n] = niches.get(n, 0) + 1

# Load reply state for closed deals count
closed_count = 0
auto_replied_count = 0
if os.path.exists(STATE_FILE):
    try:
        with open(STATE_FILE) as f:
            st = json.load(f)
            closed_count = len(st.get('closed', []))
            auto_replied_count = len(st.get('replied', {}))
    except:
        pass

# Token cost estimates (DeepSeek V4 Flash via OpenRouter)
# Pricing: $0.112/M input, $0.224/M output | 1 USD ≈ ₹95.98
INPUT_COST_PER_M = 0.112 * 95.98   # ₹10.75/M
OUTPUT_COST_PER_M = 0.224 * 95.98  # ₹21.50/M

# Cost per check (no replies): ~1550 tokens total → ₹0.017
cost_check = round((1500 * INPUT_COST_PER_M + 50 * OUTPUT_COST_PER_M) / 1_000_000, 3)

# Cost per reply handled: ~2400 tokens → ₹0.03
cost_per_reply = round((2000 * INPUT_COST_PER_M + 400 * OUTPUT_COST_PER_M) / 1_000_000, 3)

# Cost per outreach run: ~3800 tokens → ₹0.05
cost_outreach = round((3000 * INPUT_COST_PER_M + 800 * OUTPUT_COST_PER_M) / 1_000_000, 3)

# Daily estimate: 12 checks + few replies + 1 outreach
daily_low = round(cost_check * 12 + cost_outreach, 2)          # ~₹0.25
daily_high = round(cost_check * 12 + cost_per_reply * 10 + cost_outreach, 2)  # ~₹0.55
monthly_estimate = round(daily_low * 30, 0)

data = {
    # Pipeline stats
    "total": total, "cold": cold, "sent": sent,
    "followup_1": followup_1, "followup_2": followup_2,
    "replied": replied, "closed": closed, "failed": failed,
    "existing_website": existing_website,
    "revenue": revenue, "progress_pct": progress_pct,
    "sent_today": sent_today, "date": today,
    "niches": niches,
    # Auto-reply tracking
    "auto_replied_total": auto_replied_count,
    "auto_closed_total": closed_count,
    # Token costs (DeepSeek V4 Flash)
    "token_cost_per_check": cost_check,
    "token_cost_per_reply": cost_per_reply,
    "token_cost_outreach": cost_outreach,
    "token_cost_daily_low": daily_low,
    "token_cost_daily_high": daily_high,
    "token_cost_monthly": monthly_estimate,
    "token_model": "DeepSeek V4 Flash (OpenRouter)",
    "token_rate_USD_INR": 95.98,
    # System status
    "auto_reply_schedule": "Hourly, 10:00 AM - 9:00 PM IST",
    "outreach_schedule": "9:30 AM IST daily",
    "outreach_count_per_day": 20,
    "last_updated": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S IST"),
}

with open(OUTPUT, 'w') as f:
    json.dump(data, f, indent=2)

print(f"✅ Pipeline data written: {OUTPUT}")
print(f"   ₹{revenue} / ₹{target} target ({progress_pct}%)")
print(f"   Token cost: ₹{daily_low}-{daily_high}/day (~₹{monthly_estimate}/mo)")
