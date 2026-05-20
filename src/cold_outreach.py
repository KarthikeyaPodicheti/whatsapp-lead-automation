#!/usr/bin/env python3
"""
Cold Outreach — sends DMs to cold leads in the CSV.
Limits to 3/day with gap of 300s between messages for warmup safety.
"""
import csv, json, re, time, urllib.request, urllib.error, sys, os
from datetime import date
from pathlib import Path
import yaml

BASE_DIR = Path(__file__).resolve().parent.parent
CONFIG_PATH = BASE_DIR / "config.yaml"
sys.path.insert(0, str(BASE_DIR / "src"))
from outreach_guard import load_contacted_numbers

# Load config
def load_config():
    if CONFIG_PATH.exists():
        with open(CONFIG_PATH) as f:
            return yaml.safe_load(f)
    print("❌ config.yaml not found")
    sys.exit(1)

config = load_config()
BUSINESS_NAME = config["business"]["name"]
PRICE = config["business"]["price"]

LEADS = BASE_DIR / 'leads.csv'
BRIDGE = 'http://localhost:3000'
TODAY = date.today().isoformat()
LIMIT = 3
GAP_SECONDS = 300


def norm_phone(v):
    d = re.sub(r'\D', '', v or '')
    if len(d) == 12 and d.startswith('91'):
        d = d[2:]
    if len(d) == 11 and d.startswith('0'):
        d = d[1:]
    if len(d) == 10 and d[0] in '6789':
        return d
    return ''


def post_json(path, payload, timeout=20):
    data = json.dumps(payload).encode('utf-8')
    req = urllib.request.Request(
        BRIDGE + path,
        data=data,
        headers={'Content-Type': 'application/json'},
        method='POST',
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        body = resp.read().decode('utf-8', errors='replace')
        try:
            parsed = json.loads(body) if body else {}
        except Exception:
            parsed = {'raw': body}
        return resp.status, parsed


def get_health():
    with urllib.request.urlopen(BRIDGE + '/health', timeout=10) as resp:
        return json.loads(resp.read().decode('utf-8'))


def msg_for(row):
    name = (row.get('name') or '').strip()
    niche = (row.get('niche') or '').lower().strip()
    short_name = name.split('|')[0].split('/')[0].strip()
    if len(short_name) > 45:
        short_name = short_name[:45].rsplit(' ',1)[0]
    return (
        f"Hi {short_name}! This is a sales assistant at {BUSINESS_NAME}. "
        f"We build affordable custom websites for businesses starting at {PRICE}. "
        f"Want to see 2 sample sites I have built recently?"
    )


def main():
    health = get_health()
    if health.get('status') != 'connected':
        print(f"Bridge not connected: {health}")
        return 2

    with LEADS.open(newline='', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        fieldnames = reader.fieldnames
        rows = list(reader)

    selected = []
    seen_numbers = set()
    contacted_numbers = load_contacted_numbers()
    for idx, row in enumerate(rows):
        status = (row.get('status') or '').strip().lower()
        last = (row.get('last_contact_date') or '').strip()
        phone = norm_phone(row.get('whatsapp') or row.get('phone'))
        if status == 'cold' and not last and phone and phone not in seen_numbers and phone not in contacted_numbers:
            selected.append((idx, row, phone))
            seen_numbers.add(phone)
            if len(selected) >= LIMIT:
                break

    if len(selected) < LIMIT:
        print(f"Only found {len(selected)} eligible cold leads with valid numbers; aborting to avoid guessing.")
        return 3

    print('Selected leads:')
    for _, row, phone in selected:
        print(f"- {row.get('name')} | {phone} | {row.get('niche')} | {row.get('area')}")

    sent = []
    for n, (idx, row, phone) in enumerate(selected, start=1):
        chat_id = f'91{phone}@s.whatsapp.net'
        message = msg_for(row)
        print(f"\n[{n}/{len(selected)}] Sending to {row.get('name')} ({phone})")
        try:
            status_code, body = post_json('/send', {'chatId': chat_id, 'message': message}, timeout=30)
            print(f"Response: HTTP {status_code} {body}")
            if status_code < 200 or status_code >= 300:
                raise RuntimeError(f'bad http status {status_code}')
            if isinstance(body, dict) and (body.get('success') is False or body.get('error')):
                raise RuntimeError(str(body))
            rows[idx]['status'] = 'sent'
            rows[idx]['last_contact_date'] = TODAY
            if 'followup_count' in rows[idx] and not (rows[idx].get('followup_count') or '').strip():
                rows[idx]['followup_count'] = '0'
            sent.append((row.get('name'), phone, message))
            # Write after every successful send so we never double-send if interrupted
            tmp = LEADS.with_suffix('.csv.tmp')
            with tmp.open('w', newline='', encoding='utf-8') as f:
                writer = csv.DictWriter(f, fieldnames=fieldnames)
                writer.writeheader(); writer.writerows(rows)
            tmp.replace(LEADS)
        except Exception as e:
            print(f"FAILED sending to {row.get('name')} ({phone}): {e}")
            break
        if n < len(selected):
            print(f"Waiting {GAP_SECONDS}s before next DM...")
            time.sleep(GAP_SECONDS)

    print('\nSUMMARY')
    print(f"Sent {len(sent)} / {LIMIT}")
    for name, phone, message in sent:
        print(f"- {name} | {phone} | {message}")
    return 0 if len(sent) == LIMIT else 1

if __name__ == '__main__':
    raise SystemExit(main())
