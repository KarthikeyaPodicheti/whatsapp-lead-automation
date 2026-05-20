#!/usr/bin/env python3
"""Humanized WhatsApp follow-up sequence for lead automation.

Sequence is based on the original cold-message date:
- Follow-up 1: after 48 hours / day 2
- Follow-up 2: after day 4
- Follow-up 3: after day 7
- Follow-up 4: after day 9

Safety:
- Sends only to leads already contacted: status sent/followup_sent and valid last_contact_date.
- Never sends to cold untouched leads.
- Never sends to replied/closed/failed/existing_website leads.
- Preserves original cold-message date in initial_contact_date.
- Uses followup_count to avoid duplicate sequence steps.
- Human-like delay between messages.
- Defaults to max 4 follow-ups per run for WhatsApp warmup safety.

Usage:
    python3 auto_followup.py --dry-run
    python3 auto_followup.py
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import fcntl
import json
import random
import re
import sys
import time
import urllib.error
import urllib.request
import atexit
from pathlib import Path

import yaml

BASE_DIR = Path(__file__).resolve().parent.parent
CONFIG_PATH = BASE_DIR / "config.yaml"

def load_config():
    if CONFIG_PATH.exists():
        with open(CONFIG_PATH) as f:
            return yaml.safe_load(f)
    print("❌ config.yaml not found")
    sys.exit(1)

config = load_config()
BUSINESS_NAME = config["business"]["name"]
PRICE = config["business"]["price"]

LEADS_CSV = BASE_DIR / "leads.csv"

LOCK_FILE = Path('/tmp/auto_followup.lock')
lock_fd = None

def acquire_lock():
    global lock_fd
    lock_fd = open(str(LOCK_FILE), 'w')
    try:
        fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except IOError:
        log('❌ Another auto_followup instance is already running. Exiting.')
        sys.exit(0)
    atexit.register(release_lock)

def release_lock():
    global lock_fd
    if lock_fd:
        try:
            fcntl.flock(lock_fd, fcntl.LOCK_UN)
            lock_fd.close()
        except:
            pass
    try:
        LOCK_FILE.unlink(missing_ok=True)
    except:
        pass
LOG = BASE_DIR / 'auto_followup.log'
BRIDGE_SEND = 'http://localhost:3000/send'
BRIDGE_HEALTH = 'http://localhost:3000/health'

MAX_FOLLOWUPS_PER_RUN = 4
DELAY_SECONDS = 120
EXCLUDE_NUMBERS = set()
EXCLUDE_NAME_FRAGMENTS = set()

# Offsets are days since original cold message, not days since previous follow-up.
def lead_icp(row: dict) -> str:
    """Return a small ICP bucket so messages feel specific, not generic."""
    niche = ((row.get('niche') or '') + ' ' + (row.get('notes') or '') + ' ' + (row.get('name') or '')).lower()
    if any(x in niche for x in ['dentist', 'dental', 'clinic']):
        return 'dentist'
    if any(x in niche for x in ['interior', 'architect', 'decor', 'designer', 'studio']):
        return 'interior'
    return 'local_business'


ICP_MESSAGES = {
    'interior': {
        1: [
            f"Hey, saw your interiors work. I can send 2 sample website layouts where your projects/photos look premium and clients can message you directly on WhatsApp — from {BUSINESS_NAME}.",
            f"Hi, I was talking about a simple site for your interior work. I can show 2 sample layouts with project gallery, services and WhatsApp enquiry button — from {BUSINESS_NAME}.",
        ],
        2: [
            f"Hey, for interior clients, photos and trust matter a lot before they call. I can make a clean {PRICE} starter site showing your projects properly. This is from {BUSINESS_NAME}.",
            f"Hi, a small portfolio site can help people see your work before calling. I can make one with gallery, services, location and WhatsApp button for {PRICE}. — {BUSINESS_NAME}",
        ],
        3: [
            f"Hey, I can prepare one sample homepage for your interior studio first. No advance needed, you can decide only after seeing the layout. — {BUSINESS_NAME}",
            f"Hi, if you want, I'll make a sample layout around your interiors brand first. If it doesn't look useful, no issue from my side. — {BUSINESS_NAME}",
        ],
        4: [
            f"Hey, I won't disturb again after this. If you ever want your interior projects shown properly on a simple website, just reply here and I'll send samples. — {BUSINESS_NAME}",
            f"Hi, last message from my side. If a portfolio website is useful later, message me here. I'll share interior website samples and you can decide calmly. — {BUSINESS_NAME}",
        ],
    },
    'dentist': {
        1: [
            f"Hey, saw your dental clinic listing. I can send 2 sample website layouts with treatments, location, timings and WhatsApp appointment button — from {BUSINESS_NAME}.",
            f"Hi, I was talking about a simple site for your clinic. I can show 2 samples where patients can check treatments and contact you easily on WhatsApp. — {BUSINESS_NAME}",
        ],
        2: [
            f"Hey, for clinics, patients usually check trust, timings and location before calling. I can make a clean {PRICE} starter site with all that. — {BUSINESS_NAME}",
            f"Hi, a simple clinic website can show treatments, doctor info, timings, location and appointment button. I can make a starter one for {PRICE}. — {BUSINESS_NAME}",
        ],
        3: [
            f"Hey, I can prepare one sample homepage for your clinic first. No advance needed, you can decide after seeing how it looks. — {BUSINESS_NAME}",
            f"Hi, if you want, I'll make a sample dental clinic layout first. If it doesn't feel useful, no problem from my side. — {BUSINESS_NAME}",
        ],
        4: [
            f"Hey, I won't disturb again after this. If you ever want a simple clinic website for patient enquiries, just reply here and I'll send samples. — {BUSINESS_NAME}",
            f"Hi, last message from my side. If a website is useful later for appointments or clinic info, message me here and I'll share samples. — {BUSINESS_NAME}",
        ],
    },
    'local_business': {
        1: [
            f"Hey, saw your business listing. I can send 2 sample website layouts with services, location and WhatsApp enquiry button if you want to check. — {BUSINESS_NAME}",
            f"Hi, I was talking about a simple site for your business. I can show 2 samples, you can just see if it suits your work. — {BUSINESS_NAME}",
        ],
        2: [
            f"Hey, a simple site helps people check your services and contact you directly. I can make a clean starter one for {PRICE}. — {BUSINESS_NAME}",
            f"Hi, I can make a small website with services, photos, location and WhatsApp button for {PRICE}. I can show samples first if you want. — {BUSINESS_NAME}",
        ],
        3: [
            f"Hey, I can prepare one sample layout for your business first. No advance needed, you can decide after seeing it. — {BUSINESS_NAME}",
            f"Hi, if you want, I'll make one sample homepage first. If it's not useful, no issue. — {BUSINESS_NAME}",
        ],
        4: [
            f"Hey, I won't disturb again after this. If you ever need a simple website for your business, just reply here and I'll send samples. — {BUSINESS_NAME}",
            f"Hi, last message from my side. If website work is useful later, message me here. I'll share samples and you can decide calmly. — {BUSINESS_NAME}",
        ],
    },
}

SEQUENCE = [
    {'count': 1, 'due_days': 2, 'label': '48h'},
    {'count': 2, 'due_days': 4, 'label': '4d'},
    {'count': 3, 'due_days': 7, 'label': '7d'},
    {'count': 4, 'due_days': 9, 'label': '9d'},
]

REQUIRED_COLUMNS = ['followup_count', 'next_followup_date', 'initial_contact_date', 'last_followup_date']


def log(msg: str) -> None:
    ts = dt.datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    line = f'{ts} {msg}'
    print(line, flush=True)
    with LOG.open('a', encoding='utf-8') as f:
        f.write(line + '\n')


def norm_phone(v: str | None) -> str:
    digits = re.sub(r'\D', '', v or '')
    if len(digits) > 10:
        digits = digits[-10:]
    if len(digits) == 10 and digits[0] in '6789':
        return digits
    return ''


def parse_date(v: str | None) -> dt.date | None:
    v = (v or '').strip()
    if not v:
        return None
    try:
        return dt.date.fromisoformat(v[:10])
    except ValueError:
        return None


def bridge_connected() -> bool:
    try:
        with urllib.request.urlopen(BRIDGE_HEALTH, timeout=10) as resp:
            body = json.loads(resp.read().decode('utf-8'))
            return body.get('status') == 'connected'
    except Exception as e:
        log(f'Bridge health failed: {e}')
        return False


def send_msg(phone: str, msg: str) -> tuple[bool, dict]:
    payload = json.dumps({'chatId': f'91{phone}@s.whatsapp.net', 'message': msg}).encode('utf-8')
    req = urllib.request.Request(BRIDGE_SEND, data=payload, headers={'Content-Type': 'application/json'})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            body = json.loads(resp.read().decode('utf-8'))
            return bool(body.get('success')), body
    except Exception as e:
        return False, {'error': str(e)}


def excluded(row: dict, phone: str) -> bool:
    if phone in EXCLUDE_NUMBERS:
        return True
    name = (row.get('name') or '').lower()
    return any(fragment in name for fragment in EXCLUDE_NAME_FRAGMENTS)


def choose_message(step: dict, row: dict) -> str:
    # Deterministic-ish choice per lead/step so dry-run usually matches live run.
    icp = lead_icp(row)
    choices = ICP_MESSAGES.get(icp, ICP_MESSAGES['local_business']).get(step['count'], [])
    seed = f"{row.get('whatsapp') or row.get('phone')}-{step['count']}-{icp}"
    rng = random.Random(seed)
    return rng.choice(choices)


def next_step(row: dict, today: dt.date) -> tuple[dict, int, str] | None:
    phone = norm_phone(row.get('whatsapp') or row.get('phone'))
    if not phone or excluded(row, phone):
        return None

    status = (row.get('status') or '').strip().lower()
    if status not in {'sent', 'followup_sent'}:
        return None

    notes = (row.get('notes') or '').lower()
    if 'has website' in notes or status in {'replied', 'closed', 'failed', 'existing_website'}:
        return None

    fc_raw = (row.get('followup_count') or '').strip()
    followup_count = int(fc_raw) if fc_raw.isdigit() else 0
    if followup_count >= 4:
        return None

    initial = parse_date(row.get('initial_contact_date')) or parse_date(row.get('last_contact_date'))
    if not initial:
        return None

    # If old rows have no initial_contact_date, preserve current last_contact_date as original.
    if not (row.get('initial_contact_date') or '').strip():
        row['initial_contact_date'] = initial.isoformat()

    days_since_initial = (today - initial).days
    target_count = followup_count + 1
    step = next((s for s in SEQUENCE if s['count'] == target_count), None)
    if not step:
        return None

    if days_since_initial >= step['due_days']:
        msg = choose_message(step, row)
        return step, days_since_initial, msg
    return None


def save_rows(rows: list[dict], fieldnames: list[str]) -> None:
    tmp = LEADS_CSV.with_suffix('.csv.followup_tmp')
    with tmp.open('w', newline='', encoding='utf-8') as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)
    tmp.replace(LEADS_CSV)


def ensure_columns(rows: list[dict], fieldnames: list[str]) -> list[str]:
    updated = list(fieldnames or [])
    for col in REQUIRED_COLUMNS:
        if col not in updated:
            updated.append(col)
    for row in rows:
        for col in updated:
            row.setdefault(col, '')
    return updated


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--dry-run', action='store_true')
    parser.add_argument('--max', type=int, default=MAX_FOLLOWUPS_PER_RUN)
    args = parser.parse_args()
    
    today = dt.date.today()
    acquire_lock()

    if not LEADS_CSV.exists():
        log(f'ABORT: missing {LEADS_CSV}')
        return 2

    if not args.dry_run and not bridge_connected():
        log('ABORT: WhatsApp bridge not connected')
        return 2

    with LEADS_CSV.open(newline='', encoding='utf-8', errors='ignore') as f:
        reader = csv.DictReader(f)
        rows = list(reader)
        fieldnames = ensure_columns(rows, reader.fieldnames or [])

    planned = []
    for idx, row in enumerate(rows):
        result = next_step(row, today)
        if not result:
            continue
        step, days, msg = result
        phone = norm_phone(row.get('whatsapp') or row.get('phone'))
        planned.append((idx, row, phone, step, days, msg))
        if len(planned) >= args.max:
            break

    mode = 'DRY-RUN' if args.dry_run else 'LIVE'
    log(f'{mode}: planned {len(planned)} follow-up(s), cap={args.max}, date={today.isoformat()}')
    for i, (_, row, phone, step, days, msg) in enumerate(planned, 1):
        log(f'Plan {i}/{len(planned)}: FU#{step["count"]} ({step["label"]}) to {row.get("name")} ({phone}), days_since_initial={days}')
        log(f'Message: {msg}')

    if args.dry_run:
        # Save new columns/initial dates only if explicitly live; dry-run should not touch CSV.
        return 0

    sent = 0
    for i, (idx, row, phone, step, days, msg) in enumerate(planned, 1):
        log(f'Sending {i}/{len(planned)} FU#{step["count"]} to {row.get("name")} ({phone})')
        ok, body = send_msg(phone, msg)
        if ok:
            rows[idx]['status'] = 'followup_sent'
            rows[idx]['followup_count'] = str(step['count'])
            rows[idx]['last_contact_date'] = today.isoformat()
            rows[idx]['last_followup_date'] = today.isoformat()
            # Schedule next follow-up by original-contact offset if any remains.
            next_count = step['count'] + 1
            next_seq = next((s for s in SEQUENCE if s['count'] == next_count), None)
            if next_seq:
                initial = parse_date(rows[idx].get('initial_contact_date')) or today
                rows[idx]['next_followup_date'] = (initial + dt.timedelta(days=next_seq['due_days'])).isoformat()
            else:
                rows[idx]['next_followup_date'] = ''
                notes = rows[idx].get('notes') or ''
                if 'follow-up sequence completed' not in notes.lower():
                    rows[idx]['notes'] = (notes + '; follow-up sequence completed').strip('; ')
            save_rows(rows, fieldnames)
            sent += 1
            log(f'OK {phone}')
        else:
            log(f'FAILED {phone}: {body}')
        if i < len(planned):
            log(f'Waiting {DELAY_SECONDS}s before next follow-up')
            time.sleep(DELAY_SECONDS)

    log(f'DONE: sent {sent}/{len(planned)} follow-up(s)')
    return 0 if sent == len(planned) else 1


if __name__ == '__main__':
    raise SystemExit(main())
