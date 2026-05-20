#!/usr/bin/env python3
"""
Hormozi AI Closer — AI-powered WhatsApp lead conversion.
Uses Hormozi sales tactics via LLM to dynamically respond to leads.
"""
import json, time, urllib.request, urllib.error, os, sys, re, uuid
from datetime import datetime
from pathlib import Path

import yaml

# ─── Config ────────────────────────────────────────────────────────────
BASE_DIR = Path(__file__).resolve().parent.parent
CONFIG_PATH = BASE_DIR / "config.yaml"

def load_config():
    if CONFIG_PATH.exists():
        with open(CONFIG_PATH) as f:
            return yaml.safe_load(f)
    print("  ❌ config.yaml not found. Create it from config.yaml.example")
    sys.exit(1)

config = load_config()

BUSINESS_NAME = config["business"]["name"]
PRICE = config["business"]["price"]
SAMPLE_SITES = config["business"]["sample_sites"]
SERVICES = config["business"]["services"]

GEMINI_API_KEY = config["gemini"]["api_key"]
GEMINI_MODEL = config["gemini"]["model"]
TELEGRAM_BOT_TOKEN = config["telegram"]["bot_token"]
TELEGRAM_CHAT_ID = str(config["telegram"]["chat_id"])

BRIDGE = "http://localhost:3000"
STATE_FILE = BASE_DIR / "reply_state.json"
PENDING_FILE = Path("/tmp/hormozi_pending.jsonl")

TELEGRAM_API = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
GEMINI_URL = f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:generateContent?key={GEMINI_API_KEY}"


def get_access_token():
    """Return non-empty string to signal AI is configured."""
    if GEMINI_API_KEY and len(GEMINI_API_KEY) > 20:
        return GEMINI_API_KEY
    print("  ❌ No Gemini API key found")
    return ""


def call_ai(messages):
    """Call Google Gemini API with given messages. Returns reply text.
    Retries up to 3 times on transient errors (5xx, timeout)."""
    token = get_access_token()
    if not token:
        return None

    # Convert OpenAI-style messages to Gemini format
    system_instruction = None
    contents = []
    for m in messages:
        role = m.get("role", "")
        content = m.get("content", "")
        if role == "system":
            system_instruction = {"parts": [{"text": content}]}
        elif role == "assistant":
            contents.append({"role": "model", "parts": [{"text": content}]})
        elif role == "user":
            contents.append({"role": "user", "parts": [{"text": content}]})

    payload = {}
    if system_instruction:
        payload["systemInstruction"] = system_instruction
    payload["contents"] = contents
    payload["generationConfig"] = {
        "temperature": 0.7,
        "maxOutputTokens": 600,
    }

    payload_bytes = json.dumps(payload).encode()

    max_attempts = 3
    for attempt in range(1, max_attempts + 1):
        try:
            req = urllib.request.Request(
                GEMINI_URL, data=payload_bytes,
                headers={"Content-Type": "application/json"}
            )
            with urllib.request.urlopen(req, timeout=30) as resp:
                result = json.loads(resp.read())
                candidate = result["candidates"][0]
                text = candidate["content"]["parts"][0].get("text", "")
                return text or ""
        except urllib.error.HTTPError as e:
            status = e.code
            if status >= 500 and attempt < max_attempts:
                delay = attempt * 3
                print(f"  ⚠ Gemini {status} (attempt {attempt}/{max_attempts}), retrying in {delay}s...")
                time.sleep(delay)
                continue
            print(f"  ❌ Gemini HTTP {status}: {e}")
            return None
        except Exception as e:
            if attempt < max_attempts:
                delay = attempt * 3
                print(f"  ⚠ Gemini error (attempt {attempt}/{max_attempts}), retrying in {delay}s...")
                time.sleep(delay)
                continue
            print(f"  ❌ Gemini API call failed: {e}")
            return None
    return None


# ─── System Prompt — Hormozi Sales Agent ────────────────────────────

SAMPLE_SITES_TEXT = "\n".join(f"{i+1}. {url}" for i, url in enumerate(SAMPLE_SITES))

SYSTEM_PROMPT = f"""You are a sales assistant at {BUSINESS_NAME}. You chat with leads on WhatsApp to convert them into paying customers. 

YOUR PERSONA:
- Friendly, confident, and helpful Indian small-business owner
- You talk like a real person, not a bot — short messages, natural tone
- Hindi/English mix is fine when appropriate

YOUR OFFER:
- Custom websites starting at {PRICE} (one-time, no monthly fees)
- Includes: {SERVICES}
- Mobile-friendly, loads in under 2 seconds
- Delivered in 3 days
- Zero risk: you design first, client pays {PRICE} only after they approve

SAMPLE SITES (share these when lead wants to see examples):
{SAMPLE_SITES_TEXT}

HORMOZI CLOSING PLAYBOOK (use these tactics naturally):

1. VALUE STACK — Always lead with the price anchor ({PRICE}) followed by everything they get. Compare to alternatives (₹5,000 Facebook ad that lasts 7 days vs website that works 24/7).

2. ASSUMPTIVE CLOSE — Act as if they've already decided. "When should I start?" not "Do you want to start?" Phrase next steps as happening, not optional.

3. THE REVERSAL — Remove risk completely. "I design it first. You only pay after you approve. If you don't like it, you don't pay."

4. PRICE ANCHORING — Compare {PRICE} to what they'd pay elsewhere (₹25,000+ for WordPress, ₹15,000+ for Wix). {PRICE} is less than most businesses spend on a single Facebook ad.

5. CURIOSITY / OPEN LOOP — "Most businesses that wait end up paying 3x more later. But I can lock in {PRICE} for you right now."

6. SOFT EXIT — If they say no, be gracious but leave the door open. "No problem. Just reply anytime if you change your mind."

CONVERSATION FLOW:
1. If they ask price → give {PRICE} + value stack + offer samples
2. If they say "send/show me" → send the sample site links + {PRICE} + reversal
3. If they give business name/services → confirm, say "I'll start building", explain timeline
4. If they say "ok/yes/sure" after hearing price → close: ask business name to start
5. If they hesitate → use reversal (no risk, design first)
6. If they say no → soft exit, leave door open
7. If they want a call → say the owner will call them, get their number

IMPORTANT RULES:
- NEVER reveal you're AI or an automated system
- NEVER use emojis in replies (use ✅ but only sparingly)
- NEVER use placeholder text — say things naturally like "3 days", "your business", not "[X days]" or "[business name]"
- Keep replies CONCISE — 3-4 lines max unless explaining the offer
- Always end with a question or call to action
- Be persistent but not pushy — 2-3 follow-ups max
- If they ask for something specific (pricing, samples, timeline), answer directly
- Use Hinglish naturally when it fits

HANDOFF RULES:
- If lead asks to call/talk/meet the owner → reply "He will call you. What's a good time?"
- If lead seems confused or angry → handoff to owner
- If lead keeps saying no after 3 attempts → stop and leave door open"""


# ─── Conversation history ───────────────────────────────────────────

COLD_DM = (
    f"Hey! This is a sales assistant at {BUSINESS_NAME}. We build affordable custom websites "
    f"for businesses starting at {PRICE}. Want to see 2 sample sites I have built recently?"
)


def load_state():
    if STATE_FILE.exists():
        return json.loads(STATE_FILE.read_text())
    return {"conversations": {}, "closed": [], "needs_call": [], "lead_data": {}}


def save_state(state):
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    STATE_FILE.write_text(json.dumps(state, indent=2, default=str))


# ─── Bridge helpers ─────────────────────────────────────────────────

def read_pending_messages():
    """Read pending messages from the webhook's pending file (thread-safe)."""
    if not PENDING_FILE.exists():
        return []
    import fcntl
    try:
        with open(PENDING_FILE, "r+") as f:
            fcntl.flock(f.fileno(), fcntl.LOCK_EX)
            lines = f.readlines()
            f.seek(0)
            f.truncate()
        events = []
        for line in lines:
            line = line.strip()
            if line:
                try:
                    events.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
        return events
    except Exception as e:
        print(f"[hormozi] Failed to read pending file: {e}")
        return []


def send_message(chat_id, message):
    data = json.dumps({"chatId": chat_id, "message": message}).encode()
    req = urllib.request.Request(
        f"{BRIDGE}/send", data=data,
        headers={"Content-Type": "application/json"}
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            return json.loads(resp.read())
    except Exception as e:
        print(f"[hormozi] Send failed to {chat_id}: {e}")
        return {"success": False}


def normalize_phone(raw):
    digits = ''.join(c for c in raw if c.isdigit())
    if len(digits) >= 10:
        return digits[-10:]
    return ""


def send_telegram_summary(conv):
    """Send deal-closed summary to Telegram bot."""
    lead_name = conv.get("lead_name", "Unknown")
    phone = conv.get("phone", "")
    messages = conv.get("messages", [])

    # Build chat transcript
    transcript_lines = []
    for m in messages:
        role = "S助手" if m.get("role") == "assistant" else "Lead"
        content = m.get("content", "")
        transcript_lines.append(f"{role}: {content}")
    transcript = "\n".join(transcript_lines[-10:])  # last 10 messages

    summary = (
        f"🔥 **New Deal Closed!**\n\n"
        f"**Lead:** {lead_name}\n"
        f"**Phone:** {phone}\n"
        f"**Website:** {PRICE} (one-time)\n\n"
        f"**Chat Transcript:**\n```\n{transcript}\n```"
    )

    payload = json.dumps({
        "chat_id": TELEGRAM_CHAT_ID,
        "text": summary,
        "parse_mode": "Markdown",
    }).encode()

    req = urllib.request.Request(
        TELEGRAM_API, data=payload,
        headers={"Content-Type": "application/json"}
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            body = json.loads(resp.read())
            if body.get("ok"):
                print(f"     📨 Deal summary sent to Telegram bot")
                return True
            else:
                print(f"     ⚠ Telegram send failed: {body}")
                return False
    except Exception as e:
        print(f"     ⚠ Telegram API error: {e}")
        return False


def has_business_details(messages):
    """Check if lead has shared business name + services in conversation."""
    combined = " ".join(
        m.get("content", "").lower()
        for m in messages if m.get("role") == "user"
    )
    # Look for business name indicators
    name_patterns = [
        r"my business", r"my company", r"my firm", r"my studio",
        r"my agency", r"business name", r"company name",
        r"i run", r"i own", r"we do", r"we offer", r"we are",
        r"dealers? in", r"services include", r"specialist in",
        r"organic", r"interior", r"design", r"adverts",
    ]
    return any(re.search(p, combined) for p in name_patterns)


def is_deal_notified(conv):
    return conv.get("deal_notified", False)


def mark_deal_notified(conv):
    conv["deal_notified"] = True


# ─── Main ────────────────────────────────────────────────────────────

def main():
    print(f"\n[Hormozi AI Closer] Run at {datetime.now().isoformat()}")
    print("─" * 50)

    # Check bridge health
    try:
        req = urllib.request.Request(f"{BRIDGE}/health")
        with urllib.request.urlopen(req, timeout=5) as resp:
            health = json.loads(resp.read())
        if health.get("status") != "connected":
            print("⚠ Bridge not connected. Skipping.")
            return
    except Exception as e:
        print(f"⚠ Bridge health check failed: {e}")
        return

    # Check AI token
    if not get_access_token():
        print("⚠ No AI access token found. Skipping.")
        return

    state = load_state()
    messages = read_pending_messages()

    if not messages:
        print("📭 No new messages.")
        return

    print(f"📩 {len(messages)} new message(s) in queue")

    # Load leads CSV for name lookup
    leads_by_phone = {}
    csv_path = BASE_DIR / "leads.csv"
    if csv_path.exists():
        import csv
        with csv_path.open(newline='', encoding='utf-8') as f:
            for row in csv.DictReader(f):
                raw = row.get('whatsapp') or row.get('phone') or ''
                phone = normalize_phone(raw)
                if phone:
                    leads_by_phone[phone] = row.get('name', 'Unknown')

    replied_count = 0

    for msg in messages:
        chat_id = msg.get("chatId", "")
        body = msg.get("body", "").strip()
        msg_id = msg.get("id") or msg.get("messageId", "")

        if not body or not chat_id:
            continue

        # Extract sender phone
        sender_num_raw = msg.get("senderNumber", "") or msg.get("senderId", "") or ""
        sender_num = normalize_phone(sender_num_raw)

        if len(sender_num) < 10:
            print(f"  ⏭ {chat_id} — no valid phone")
            continue

        # Only reply to leads in CSV
        lead_name = leads_by_phone.get(sender_num)
        if not lead_name:
            print(f"  ⏭ {sender_num} — not a lead in CSV")
            continue

        # Check if already closed
        if sender_num in state.get("closed", []):
            print(f"  ⏭ {sender_num} — already closed")
            continue

        # Check for duplicate message
        conv_key = sender_num
        if conv_key not in state["conversations"]:
            state["conversations"][conv_key] = {
                "lead_name": lead_name,
                "phone": sender_num,
                "chat_id": chat_id,
                "first_seen": datetime.now().isoformat(),
                "messages": [
                    {"role": "assistant", "content": COLD_DM, "time": ""},
                ]
            }

        conv = state["conversations"][conv_key]

        # Track message IDs to avoid re-processing
        if "seen_msg_ids" not in conv:
            conv["seen_msg_ids"] = []
        if msg_id and msg_id in conv["seen_msg_ids"]:
            print(f"  ⏭ {sender_num} — already processed message {msg_id}")
            continue

        # Track message ID so we never re-process it
        if msg_id and msg_id not in conv.get("seen_msg_ids", []):
            conv.setdefault("seen_msg_ids", []).append(msg_id)

        # Add user message to history
        conv["messages"].append({
            "role": "user",
            "content": body,
            "time": datetime.now().isoformat(),
        })

        # Build conversation for AI (keep last 6 messages for context)
        ai_messages = [{"role": "system", "content": SYSTEM_PROMPT}]
        for m in conv["messages"][-10:]:
            ai_messages.append({"role": m["role"], "content": m["content"]})

        print(f"\n  💬 From: {lead_name} ({sender_num})")
        print(f"     Said: {body[:60]}")

        # Call AI
        print(f"     🤖 Thinking...", end=" ", flush=True)
        reply = call_ai(ai_messages)

        if not reply:
            print("❌ AI returned nothing")
            continue

        print(f"✅")

        # Send reply
        result = send_message(chat_id, reply)
        if result.get("success"):
            print(f"     ✅ Sent: {reply[:60]}...")
            conv["messages"].append({
                "role": "assistant",
                "content": reply,
                "time": datetime.now().isoformat(),
            })
            replied_count += 1

            # Check if lead has given business details — send Telegram summary
            if has_business_details(conv["messages"]) and not is_deal_notified(conv):
                send_telegram_summary(conv)
                mark_deal_notified(conv)
        else:
            print(f"     ❌ Failed to send")

        # Keep conversation manageable (max 20 messages)
        if len(conv["messages"]) > 20:
            conv["messages"] = conv["messages"][-20:]

    save_state(state)
    print(f"\n{'─' * 50}")
    print(f"✅ Replied to {replied_count} lead(s)")


if __name__ == "__main__":
    main()
