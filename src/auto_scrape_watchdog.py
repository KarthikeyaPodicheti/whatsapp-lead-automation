#!/usr/bin/env python3
"""
Auto-Scrape Watchdog — automatically refills leads when stock runs low.

Trigger: When cold (untouched) leads drop to ≤ 40, scrapes Google Maps
for the next needed niche/area combo to restock the pipeline.

Areas order: Hayathnagar → Vanasthalipuram → LB Nagar → Nagole → Dilsukhnagar
Niches order: wide variety of local business categories

Runs daily at 8 AM IST (before 9:30 AM outreach).
Zero tokens — pure Python + Playwright.
"""
import csv, os, sys, time, re, json, subprocess, logging
from datetime import date
from pathlib import Path
import yaml

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR / "src"))
from outreach_guard import load_contacted_numbers

CONFIG_PATH = BASE_DIR / "config.yaml"

def load_config():
    if CONFIG_PATH.exists():
        with open(CONFIG_PATH) as f:
            return yaml.safe_load(f)
    return {}

config = load_config()
scraper_config = config.get("scraper", {})

LEADS_CSV = str(BASE_DIR / "leads.csv")
SCRAPER_DIR = str(BASE_DIR / "scraper")
MIN_COLD = scraper_config.get("min_cold_leads", 40)
MAX_RESULTS = scraper_config.get("max_results", 20)
LOG_FILE = str(BASE_DIR / "scraper_watchdog.log")
SCRAPER_AREAS = scraper_config.get("areas", ["Hayathnagar", "Vanasthalipuram", "LB Nagar"])

# Priority-ordered search queries — all niches except gyms/fitness
ALL_NICHES = [
    "restaurant", "cafe", "salon", "spa", "barber",
    "clinic", "doctor", "dentist", "dental",
    "interior designer", "interior design",
    "real estate", "property",
    "plumber", "electrician", "painter", "contractor",
    "mechanic", "auto repair", "car wash",
    "pharmacy", "medical store",
    "hotel", "guest house",
    "tailor", "laundry", "dry cleaning",
    "tutor", "coaching center",
    "photographer", "event planner",
    "pest control", "packers movers",
    "advocate", "lawyer", "chartered accountant",
]

TARGETS = []
for area in SCRAPER_AREAS + ["Nagole", "Dilsukhnagar"]:
    for niche in ALL_NICHES:
        if any(x in niche for x in ["gym", "fitness", "workout", "yoga studio"]):
            continue
        TARGETS.append((area, niche, f"{niche} in {area} Hyderabad"))

NICHE_KEYWORDS = {
    "interior designer": ["interior", "design", "decor", "furniture", "modular"],
    "dentist": ["dental", "dentist", "teeth", "smile", "ortho"],
    "real estate": ["real estate", "property", "builder", "construction"],
    "restaurant": ["restaurant", "cafe", "bakery", "dining", "food"],
    "salon": ["salon", "spa", "barber", "beauty", "parlour"],
    "clinic": ["clinic", "doctor", "hospital", "medical", "health"],
    "pest control": ["pest", "termite", "mosquito", "cockroach", "rodent"],
}


def log(msg):
    msg = f"[{date.today().isoformat()}] {msg}"
    print(msg)
    with open(LOG_FILE, 'a') as f:
        f.write(msg + "\n")


def count_cold_leads():
    """Count leads with status='cold' and no last_contact_date."""
    try:
        with open(LEADS_CSV) as f:
            rows = list(csv.DictReader(f))
    except:
        return 0, {}
    
    cold_by_niche_area = {}
    total_cold = 0
    
    for r in rows:
        if r.get('status', '').strip() == 'cold' and not r.get('last_contact_date', '').strip():
            total_cold += 1
            key = (r.get('area', '').strip(), r.get('niche', '').strip())
            cold_by_niche_area[key] = cold_by_niche_area.get(key, 0) + 1
    
    return total_cold, cold_by_niche_area


def has_existing_website(place_text):
    """Check if business already has a website based on scraped text."""
    text_lower = place_text.lower()
    has_site = bool(re.search(r'https?://[^\s,]+', text_lower))
    return has_site


def find_next_target(cold_by_niche_area):
    """Find which niche+area combo to scrape next (the one with fewest cold leads)."""
    scores = {}
    
    for area, niche, query in TARGETS:
        key = (area, niche)
        current = cold_by_niche_area.get(key, 0)
        priority_order = TARGETS.index((area, niche, query))
        scores[(area, niche, query)] = {
            'current': current,
            'priority': priority_order,
            'score': current * 10 + priority_order
        }
    
    sorted_targets = sorted(scores.items(), key=lambda x: x[1]['score'])
    
    for (area, niche, query), info in sorted_targets:
        if info['current'] < 15:
            return area, niche, query
    
    best = sorted_targets[0]
    return best[0][0], best[0][1], best[0][2]


def dedup_leads(new_places, existing_rows):
    """Remove places that already exist in CSV (by name or phone) or have been contacted before."""
    existing_names = set()
    existing_phones = set()
    
    for r in existing_rows:
        name = r.get('name', '').strip().lower()
        raw = (r.get('whatsapp') or r.get('phone') or '').replace('+', '').strip()
        phone_digits = ''.join(c for c in raw if c.isdigit())
        if len(phone_digits) > 10:
            phone_digits = phone_digits[-10:]
        if name:
            existing_names.add(name)
        if len(phone_digits) == 10 and phone_digits[0] in '6789':
            existing_phones.add(phone_digits)
    
    contacted_from_guard = load_contacted_numbers()
    
    deduped = []
    for p in new_places:
        p_name = (p.get('name', '') or '').strip().lower()
        raw_p = (p.get('phone', '') or '').replace('+', '').strip()
        p_phone = ''.join(c for c in raw_p if c.isdigit())
        if len(p_phone) > 10:
            p_phone = p_phone[-10:]
        
        name_dup = False
        if p_name:
            for existing_name in existing_names:
                if existing_name and (existing_name in p_name or p_name in existing_name):
                    name_dup = True
                    break
        
        phone_dup = p_phone in existing_phones or p_phone in contacted_from_guard
        
        if not name_dup and not phone_dup and p_name:
            deduped.append(p)
    
    return deduped


def run_scraper(search_query, max_results=25):
    """Run the Playwright scraper for a given search query."""
    log(f"🔍 Scraping: \"{search_query}\" (max {max_results} results)")
    
    scraper_script = os.path.join(SCRAPER_DIR, "main.py")
    if not os.path.exists(scraper_script):
        log(f"⚠ Scraper script not found at {scraper_script}")
        return []
    
    try:
        result = subprocess.run(
            ["python3", scraper_script,
             "-s", search_query,
             "-t", str(max_results),
             "-o", "/tmp/scraper_output.csv"],
            capture_output=True, text=True, timeout=120, cwd=SCRAPER_DIR
        )
        
        log(result.stdout[-500:] if len(result.stdout) > 500 else result.stdout)
        
        if result.returncode != 0:
            log(f"⚠ Scraper exited with code {result.returncode}: {result.stderr[-300:]}")
            return []
        
        places = []
        try:
            with open("/tmp/scraper_output.csv") as f:
                reader = csv.DictReader(f)
                for row in reader:
                    name = row.get('name', '').strip()
                    if name:
                        places.append({
                            'name': name,
                            'phone': row.get('phone_number', '') or row.get('phone', ''),
                            'website': row.get('website', ''),
                            'address': row.get('address', ''),
                            'place_type': row.get('place_type', ''),
                        })
        except FileNotFoundError:
            log("⚠ Scraper output file not found")
            return []
        
        log(f"  → Found {len(places)} places")
        return places
        
    except subprocess.TimeoutExpired:
        log("⚠ Scraper timed out (120s)")
        return []
    except Exception as e:
        log(f"⚠ Scraper error: {e}")
        return []


def append_to_csv(new_leads, area, niche):
    """Append new leads to the CSV."""
    try:
        with open(LEADS_CSV) as f:
            rows = list(csv.DictReader(f))
            fieldnames = rows[0].keys() if rows else []
    except:
        fieldnames = ["name", "niche", "area", "phone", "whatsapp", "status", "last_contact_date", "followup_count", "next_followup_date", "notes"]
        rows = []
    
    added = 0
    today = date.today().isoformat()
    
    for place in new_leads:
        name = place['name'].strip()
        phone_raw = place.get('phone', '').replace('+', '').strip()
        phone = ''.join(c for c in phone_raw if c.isdigit())
        
        if not phone or len(phone) < 10:
            continue
        
        if len(phone) == 12 and phone.startswith('91'):
            display_phone = phone[2:]
        elif len(phone) == 10:
            display_phone = phone
        else:
            display_phone = phone
        
        has_website_text = "has website" if place.get('website') else ""
        notes = f"auto-scraped from Google Maps ({niche})"
        if has_website_text:
            notes += f"; {has_website_text}"
        
        row = {
            'name': name,
            'niche': niche,
            'area': area,
            'phone': f"+91{display_phone}",
            'whatsapp': display_phone,
            'status': 'existing_website' if place.get('website') else 'cold',
            'last_contact_date': '',
            'followup_count': '',
            'next_followup_date': '',
            'notes': notes,
        }
        rows.append(row)
        added += 1
    
    if added > 0:
        with open(LEADS_CSV, 'w', newline='') as f:
            w = csv.DictWriter(f, fieldnames=fieldnames)
            w.writeheader()
            w.writerows(rows)
    
    return added


def main():
    log(f"{'='*50}")
    log(f"🔍 AUTO-SCRAPE WATCHDOG CHECK")
    
    total_cold, cold_by_niche_area = count_cold_leads()
    log(f"📊 Cold leads remaining: {total_cold}")
    
    if total_cold > MIN_COLD:
        log(f"✅ Stock OK ({total_cold} > {MIN_COLD}) — no scraping needed")
        log(f"{'='*50}")
        return
    
    log(f"⚠ Cold leads ({total_cold}) below threshold ({MIN_COLD}) — REFILLING...")
    
    area, niche, query = find_next_target(cold_by_niche_area)
    log(f"🎯 Target: {niche} in {area}")
    log(f"🔍 Search: \"{query}\"")
    
    places = run_scraper(query, max_results=MAX_RESULTS)
    
    if not places:
        log(f"⚠ No results from scraper for this query")
        log(f"{'='*50}")
        return
    
    no_site_places = [p for p in places if not p.get('website')]
    with_site = len(places) - len(no_site_places)
    log(f"  📱 No website: {len(no_site_places)} | Has website: {with_site}")
    
    try:
        with open(LEADS_CSV) as f:
            existing_rows = list(csv.DictReader(f))
    except:
        existing_rows = []
    
    fresh = dedup_leads(no_site_places, existing_rows)
    log(f"  ✨ Fresh leads (not in CSV): {len(fresh)}")
    
    if not fresh:
        log("⚠ All results already in CSV — trying different search query")
        alt_queries = [t for t in TARGETS if t[0] == area and t[1] == niche and t[2] != query]
        if alt_queries:
            alt_area, alt_niche, alt_query = alt_queries[0]
            log(f"🔍 Alt search: \"{alt_query}\"")
            places2 = run_scraper(alt_query, max_results=MAX_RESULTS)
            if places2:
                no_site_places2 = [p for p in places2 if not p.get('website')]
                fresh2 = dedup_leads(no_site_places2, existing_rows)
                log(f"  ✨ Fresh (alt query): {len(fresh2)}")
                fresh = fresh2
    
    if not fresh:
        log("⚠ Still no fresh leads — moving to next niche/area")
        log(f"{'='*50}")
        return
    
    added = append_to_csv(fresh, area, niche)
    log(f"✅ Added {added} new {niche} leads in {area} to CSV")
    
    total_cold_new, _ = count_cold_leads()
    log(f"📊 Cold leads now: {total_cold_new}")
    
    log(f"{'='*50}")


if __name__ == "__main__":
    main()
