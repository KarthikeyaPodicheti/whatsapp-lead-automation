#!/usr/bin/env python3
"""
Outreach Guard — 3-layer dedup protection system.
Prevents sending duplicate messages to the same lead from:
1. CSV status (authoritative) — any non-cold row is considered contacted
2. outreach.log history — historical sends from before CSV was restored
3. Manual blocklist (contacted_numbers.txt) — numbers manually added by user
"""
import csv, re
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
LEADS = BASE_DIR / "leads.csv"
LOGS = [BASE_DIR / "outreach.log"]
MANUAL_BLOCKLIST = BASE_DIR / "contacted_numbers.txt"


def norm_phone(v):
    d = re.sub(r'\D', '', v or '')
    if len(d) > 10:
        d = d[-10:]
    if len(d) == 10 and d[0] in '6789':
        return d
    return ''


def load_contacted_numbers():
    nums = set()
    # Layer 1: CSV state is authoritative
    if LEADS.exists():
        with LEADS.open(newline='', encoding='utf-8') as f:
            for row in csv.DictReader(f):
                phone = norm_phone(row.get('whatsapp') or row.get('phone'))
                status = (row.get('status') or '').strip().lower()
                last = (row.get('last_contact_date') or '').strip()
                # Any non-cold row or any row with a contact date is unsafe to contact again
                if phone and (last or status not in ('', 'cold', 'new')):
                    nums.add(phone)

    # Layer 2: outreach.log has historical sends from before CSV got restored/overwritten
    for log in LOGS:
        if not log.exists():
            continue
        for line in log.read_text(errors='ignore').splitlines():
            if '✅' in line:
                m = re.search(r'\(([6-9]\d{9})\)', line)
                if m:
                    nums.add(m.group(1))

    # Layer 3: manual permanent blocklist, one phone per line; comments allowed with #
    if MANUAL_BLOCKLIST.exists():
        for line in MANUAL_BLOCKLIST.read_text(errors='ignore').splitlines():
            line = line.split('#', 1)[0]
            phone = norm_phone(line)
            if phone:
                nums.add(phone)
    return nums


def assert_not_contacted(phone, context=''):
    phone = norm_phone(phone)
    contacted = load_contacted_numbers()
    if phone in contacted:
        raise SystemExit(f'ABORT: {phone} was already contacted or blocked. {context}')
    return True


if __name__ == '__main__':
    nums = load_contacted_numbers()
    print(f'{len(nums)} contacted/blocked numbers loaded')
    for n in sorted(nums):
        print(n)
