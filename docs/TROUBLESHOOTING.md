# 🛠 Troubleshooting Guide

Common issues you may encounter while running the WhatsApp Lead Automation system, and how to fix them.

---

## ❓ "No reply to lead messages"
**Symptom:** Leads reply to cold DMs but get no response from the AI closer.

**Causes & fixes:**
1. **Webhook receiver not running** → Check `src/webhook_receiver.py` is running. It listens on `127.0.0.1:3001`. Run it manually to test: `python3 src/webhook_receiver.py`
2. **Hormozi closer error** → Check logs printed by the closer script. Run `python3 src/hormozi_ai_closer.py` manually to see errors.
3. **Bridge not forwarding** → Check bridge logs. The bridge forwards incoming messages as JSON POSTs to `http://127.0.0.1:3001`. If the webhook receiver isn't running, messages queue up in `/tmp/hormozi_pending.jsonl`.
4. **Lead not in CSV** → The closer only replies to leads that exist in `leads.csv` with a valid `whatsapp` phone number. Verify the lead's number is in the CSV.

---

## ❓ "Gemini returning 503"
**Symptom:** The closer logs show `Gemini HTTP 503` errors.

**Fix:** Built-in retry logic — the closer retries up to 3 times with exponential backoff (3s, 6s, 9s). If all 3 attempts fail:
1. Check your Gemini API key is valid and has quota remaining.
2. Check `config.yaml` has the correct key in `gemini.api_key`.
3. Try the key manually: `curl "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash-lite:generateContent?key=YOUR_KEY" -H 'Content-Type: application/json' -d '{"contents":[{"parts":[{"text":"Hi"}]}]}'`

---

## ❓ "Sending to same people twice"
**Symptom:** A lead receives the same cold DM or follow-up message multiple times.

**Fix — 3-layer dedup:**
1. **CSV status** — `outreach_guard.py` checks if the lead's CSV status is not `cold` (e.g., `sent`, `followup_sent`, `replied`, `closed`). These are considered "contacted."
2. **outreach.log** — Historical sends are parsed from this log file. If a phone number appears here, it's blocked.
3. **contacted_numbers.txt** — Manually add numbers (10 digits, one per line) to permanently block them.

Check: `python3 src/outreach_guard.py` to see all currently blocked numbers.

---

## ❓ "Bridge won't connect"
**Symptom:** Bridge starts but never shows a QR code to scan, or it disconnects immediately.

**Fixes:**
1. **Delete session dir** → `rm -rf session/` then restart the bridge. This forces a fresh pair.
2. **Check internet** → Bridge needs internet to connect to WhatsApp servers.
3. **Check logs** → Run bridge in foreground: `node src/bridge.js` and watch for the QR code.
4. **Multiple sessions** → If you re-pair often, WhatsApp might temporarily block the device. Wait 30 minutes and try again.

---

## ❓ "Warmup script not running"
**Symptom:** Cold outreach or follow-up scripts don't execute on schedule.

**Fixes:**
1. **Check cron** → `crontab -l` to verify the cron jobs are registered.
2. **Check script path** → The cron shell scripts in `cron/` use relative paths from the repo directory. Make sure you're running them from the repo root.
3. **Check Python deps** → Make sure `pyyaml` is installed: `pip install pyyaml`
4. **Manual test** → Run the script directly: `python3 src/cold_outreach.py`

---

## ❓ "Messages not delivered"
**Symptom:** The bridge logs say "sent successfully" but the lead doesn't receive the message.

**Fixes:**
1. **Check bridge status** → `curl http://127.0.0.1:3000/health` should return `{"status": "connected"}`.
2. **WhatsApp registration** → If the bridge is connected but messages aren't delivering, the paired WhatsApp number might be temporarily restricted. Open WhatsApp on the phone to check.
3. **Wrong chat ID format** → The system uses `91{phone}@s.whatsapp.net` format. If you're in a different country, update the country code in the scripts.

---

## ❓ "Deal not appearing on Telegram"
**Symptom:** A lead shares business details but no Telegram alert is sent.

**Fixes:**
1. **Check bot token** → Verify `telegram.bot_token` in `config.yaml` is correct.
2. **Check chat ID** → Verify `telegram.chat_id` in `config.yaml` is correct. This is **your** chat ID (where the bot sends messages), not the bot's username.
3. **Bot hasn't received any message from you** → Telegram bots cannot send messages to users who haven't messaged the bot first. Send `/start` to your bot on Telegram before testing.
4. **Manual test** → Run: `curl -X POST "https://api.telegram.org/bot{{TELEGRAM_BOT_TOKEN}}/sendMessage" -H "Content-Type: application/json" -d '{"chat_id": "{{TELEGRAM_CHAT_ID}}", "text": "Test"}'`

---

## ❓ "Follow-ups not sending"
**Symptom:** The auto_followup.py script runs but no follow-ups are actually sent.

**Fixes:**
1. **Check initial_contact_date** → The follow-up sequence depends on `initial_contact_date` in the CSV. If this is empty, follow-ups won't trigger.
2. **Run with --dry-run** → `python3 src/auto_followup.py --dry-run` to see what would be sent without actually sending.
3. **Check bridge connection** → Follow-ups won't send if the bridge is disconnected.
4. **Verify lead status** → Follow-ups only go to leads with status `sent` or `followup_sent`. Leads with status `cold`, `replied`, `closed`, or `failed` are skipped.

---

## 🔍 Quick Diagnostics

```bash
# Check bridge health
curl http://127.0.0.1:3000/health

# Check contacted numbers
python3 src/outreach_guard.py

# Dry-run follow-ups
python3 src/auto_followup.py --dry-run

# Manual AI closer test
python3 src/hormozi_ai_closer.py

# Check pipeline data
python3 src/gen_pipeline_data.py
```
