#!/usr/bin/env python3
"""
Personametry ETL: Harvest API Sync
----------------------------------
Automated incremental sync from Harvest API v2.
Features:
- Incremental fetch (from last sync date)
- Deduplication (composite key)
- Rate limit handling (exponential backoff)
- Reuses existing transformation logic

Usage:
    export HARVEST_ACCESS_TOKEN="your_token"
    export HARVEST_ACCOUNT_ID="your_account_id"
    python harvest_api_sync.py
"""

import os
import json
import math
import time
import requests
import pandas as pd
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from tempfile import NamedTemporaryFile
from zoneinfo import ZoneInfo
from harvest_to_json import (
    normalise_task,
    get_prioritised_persona,
    get_meta_work_life,
    get_persona_tier2,
    get_tx_day,
    get_type_of_day,
    get_week_num,
    get_me_time_breakdown,
    clean_notes,
    MONTH_NAMES
)

# Configuration
DATA_DIR = Path(__file__).parent.parent / "processed"
OUTPUT_FILE = DATA_DIR / "timeentries_harvest.json"
DASHBOARD_FILE = DATA_DIR.parents[1] / "dashboard" / "public" / "data" / OUTPUT_FILE.name

# API Config
HARVEST_API_URL = "https://api.harvestapp.com/v2/time_entries"
USER_AGENT = "Personametry Integration (github.com/khanmjk/personametry)"
MAX_RETRIES = 3
BASE_DELAY = 2  # seconds
REQUEST_TIMEOUT = (5, 30)  # connect, read
MAX_PAGES = 1000

# Keep the ID for future updates, but never persist raw labels or note-derived
# fields on new API rows. Deployment separately projects all public snapshots.
STORED_API_FIELDS = {
    "date", "year", "month", "day", "dayOfWeek", "monthName", "monthNum",
    "weekNum", "typeOfDay", "normalisedTask", "metaWorkLife", "prioritisedPersona",
    "personaTier2", "hours", "startedAt", "endedAt", "meTimeBreakdown", "external_id",
}

def get_auth_headers():
    """Get headers from environment variables."""
    token = os.environ.get("HARVEST_ACCESS_TOKEN")
    account_id = os.environ.get("HARVEST_ACCOUNT_ID")
    
    if not token or not account_id:
        raise ValueError("Missing required environment variables: HARVEST_ACCESS_TOKEN, HARVEST_ACCOUNT_ID")
        
    return {
        "Authorization": f"Bearer {token}",
        "Harvest-Account-Id": account_id,
        "User-Agent": USER_AGENT,
        "Content-Type": "application/json"
    }

def fetch_page(url, headers, params):
    """Retry only transient errors, never a credential or schema failure."""
    for attempt in range(MAX_RETRIES + 1):
        delay = BASE_DELAY * (2 ** attempt)
        try:
            response = requests.get(url, headers=headers, params=params,
                                    timeout=REQUEST_TIMEOUT, allow_redirects=False)
        except (requests.exceptions.Timeout, requests.exceptions.ConnectionError):
            if attempt == MAX_RETRIES:
                raise
        else:
            if response.status_code == 200:
                return response.json()
            if response.status_code not in (429, 500, 502, 503, 504) or attempt == MAX_RETRIES:
                raise RuntimeError(f"Harvest returned HTTP {response.status_code}")
            retry_after = response.headers.get("Retry-After", "")
            if retry_after.isdigit():
                delay = max(delay, int(retry_after))
                if delay > 120:
                    raise RuntimeError("Harvest retry window exceeds the sync budget")
        print(f"Transient Harvest failure. Retrying in {delay}s.")
        time.sleep(delay)


def fetch_time_entries(from_date):
    """Follow Harvest's cursor links. Never return a partial batch."""
    headers = get_auth_headers()
    to_date = datetime.now(ZoneInfo("Africa/Johannesburg")).date().isoformat()
    params = {"from": from_date, "to": to_date, "per_page": 100}
    url = HARVEST_API_URL
    seen = set()
    expected_count = None
    all_entries = []
    ids = set()

    while url:
        if url in seen or len(seen) >= MAX_PAGES:
            raise ValueError("Invalid Harvest pagination sequence")
        seen.add(url)
        data = fetch_page(url, headers, params)
        entries = data.get("time_entries")
        links = data.get("links")
        if not isinstance(entries, list) or not isinstance(links, dict) or "next" not in links:
            raise ValueError("Malformed Harvest page")
        if data.get("total_entries") is not None:
            count = data["total_entries"]
            if expected_count is not None and count != expected_count:
                raise ValueError("Harvest total changed during sync")
            expected_count = count

        for row in entries:
            entry_id = row.get("id")
            hours = row.get("hours")
            spent = row.get("spent_date")
            if (type(entry_id) is not int or entry_id <= 0 or entry_id in ids
                    or type(hours) not in (int, float) or not math.isfinite(hours) or hours < 0
                    or not isinstance(spent, str) or date.fromisoformat(spent).isoformat() != spent
                    or not from_date <= spent <= to_date):
                raise ValueError("Invalid or duplicate Harvest entry")
            ids.add(entry_id)
        all_entries.extend(entries)
        print(f"Page {len(seen)}: fetched {len(entries)} entries")
        url = links["next"]
        if url is None:
            if data.get("next_page") is not None:
                raise ValueError("Missing Harvest pagination link")
            break
        # Only send account credentials back to the exact HTTPS endpoint.
        if not entries or not isinstance(url, str) or not url.startswith(HARVEST_API_URL + "?"):
            raise ValueError("Invalid Harvest pagination link")
        params = None  # The API supplies the complete query, including the cursor.
        time.sleep(0.5)

    if expected_count is not None and len(all_entries) != expected_count:
        raise ValueError("Harvest returned an incomplete batch")
    return all_entries

def transform_api_data(entries):
    """Transform API JSON response to DataFrame matching internal schema."""
    if not entries:
        return pd.DataFrame()

    # Flatten relevant fields
    rows = []
    for entry in entries:
        task_name = entry.get("task", {}).get("name", "")
        if get_prioritised_persona(normalise_task(task_name)) == "ERROR":
            raise ValueError("Unmapped Harvest task. Review the ETL mappings before syncing.")
        
        row = {
            "Date": entry["spent_date"],
            "Task": task_name,
            "Hours": entry["hours"],
            "Notes": clean_notes(entry.get("notes")),
            "Started At": entry.get("started_time", ""),
            "Ended At": entry.get("ended_time", ""),
            "external_id": str(entry["id"])
        }
        rows.append(row)
        
    df = pd.DataFrame(rows)
    
    # Apply existing transformations (same as harvest_to_json.py)
    print("\nApplying transformations...")
    
    # Parse date
    df['date'] = pd.to_datetime(df['Date'])
    
    # Date components
    df['year'] = df['date'].dt.year
    df['month'] = df['date'].dt.month
    df['day'] = df['date'].dt.day
    df['isoDate'] = df['date'].dt.strftime('%Y-%m-%d')
    df['monthName'] = df['date'].dt.month.map(lambda m: MONTH_NAMES[m - 1])
    df['monthNum'] = df['date'].dt.month
    df['weekNum'] = df['date'].apply(get_week_num)
    df['dayOfWeek'] = df['date'].apply(get_tx_day)
    df['typeOfDay'] = df['dayOfWeek'].apply(get_type_of_day)
    
    # Task normalization
    df['normalisedTask'] = df['Task'].apply(normalise_task)
    
    # Persona mappings
    df['prioritisedPersona'] = df['normalisedTask'].apply(get_prioritised_persona)
    df['metaWorkLife'] = df['prioritisedPersona'].apply(get_meta_work_life)
    df['personaTier2'] = df['normalisedTask'].apply(get_persona_tier2)
    
    # Me Time breakdown
    df['meTimeBreakdown'] = df.apply(
        lambda row: get_me_time_breakdown(row['personaTier2'], row['normalisedTask']), axis=1
    )
    
    # Handle Start/End times
    df['startedAt'] = df['Started At'].fillna("").astype(str).replace("nan", "")
    df['endedAt'] = df['Ended At'].fillna("").astype(str).replace("nan", "")
    
    # Rename columns to match schema
    output_columns = {
        'isoDate': 'date',
        'year': 'year',
        'month': 'month',
        'day': 'day',
        'dayOfWeek': 'dayOfWeek',
        'monthName': 'monthName',
        'monthNum': 'monthNum',
        'weekNum': 'weekNum',
        'typeOfDay': 'typeOfDay',
        'Task': 'task',
        'normalisedTask': 'normalisedTask',
        'metaWorkLife': 'metaWorkLife',
        'prioritisedPersona': 'prioritisedPersona',
        'personaTier2': 'personaTier2',
        'Hours': 'hours',
        'startedAt': 'startedAt',
        'endedAt': 'endedAt',
        'Notes': 'notes',
        'meTimeBreakdown': 'meTimeBreakdown',
        'external_id': 'external_id'
    }
    
    return df[list(output_columns.keys())].rename(columns=output_columns)

def load_existing_data():
    """Load existing JSON data and determine last sync date."""
    # An incremental fetch cannot reconstruct the historical spreadsheet rows.
    with open(OUTPUT_FILE, 'r') as f:
        data = json.load(f)

    entries = data["entries"]
    metadata = data["metadata"]
    if not entries or len(entries) != metadata["recordCount"]:
        raise ValueError("Missing or incomplete Harvest history")
    dates = [e["date"] for e in entries]
    last_date = max(dates)
    if metadata["dateRange"] != {"start": min(dates), "end": last_date}:
        raise ValueError("Harvest history date range mismatch")
        
    print(f"📂 Loaded {len(entries)} existing entries. Last date: {last_date}")
    return entries, last_date

def normalise_time_value(value):
    if value is None:
        return ''
    text = str(value).strip()
    if not text:
        return ''
    if ':' in text:
        parts = text.split(':')
        if len(parts) >= 2:
            hour = parts[0].zfill(2)
            minute = parts[1].zfill(2)
            return f"{hour}:{minute}"
    return text

def build_composite_key(row):
    date = str(row.get('date') or '').strip()
    task = str(row.get('task') or '').strip()
    notes = row.get('notesClean') or row.get('notes') or ''
    notes = str(notes).strip()

    hours_value = row.get('hours')
    try:
        hours = f"{float(hours_value):.2f}"
    except (TypeError, ValueError):
        hours = ''

    started = normalise_time_value(row.get('startedAt'))
    ended = normalise_time_value(row.get('endedAt'))

    return (date, task, hours, started, ended, notes)

def merge_and_deduplicate(existing, new_df):
    """
    Merge new data with existing using Hybrid Deduplication.
    1. Modern Records (With ID): Validated by 'external_id'. Updates replace old versions.
    2. Legacy Records (No ID): Preserved unless a composite key match exists in the new batch.
    """
    if new_df.empty:
        return existing

    new_records = new_df.to_dict('records')

    new_ids = set()
    new_keys = set()
    deduped_new_records = []
    duplicate_new_ids = 0
    duplicate_new_keys = 0

    for record in new_records:
        record_id = str(record.get('external_id')) if record.get('external_id') else None
        composite_key = build_composite_key(record)

        if record_id:
            if record_id in new_ids:
                duplicate_new_ids += 1
                continue
            new_ids.add(record_id)
        else:
            if composite_key in new_keys:
                duplicate_new_keys += 1
                continue

        new_keys.add(composite_key)
        deduped_new_records.append(record)
    
    final_list = []
    
    # 1. Process Existing Records
    legacy_count = 0
    overwritten_count = 0
    preserved_count = 0
    legacy_overlap_count = 0
    
    for row in existing:
        row_id = str(row.get('external_id')) if row.get('external_id') else None
        
        if row_id and row_id in new_ids:
            # This existing record has an ID that is ALSO in the new batch.
            # SKIP it here (we will add the FRESH version from new_records later).
            overwritten_count += 1
            continue

        if not row_id:
            composite_key = build_composite_key(row)
            if composite_key in new_keys:
                legacy_overlap_count += 1
                continue

        # Otherwise keep it (Legacy, or Modern record not in current fetch window)
        final_list.append(row)
        if not row_id:
            legacy_count += 1
        else:
            preserved_count += 1
            
    # 2. Only now discard the task and notes used to match legacy entries.
    # Leave unrelated historical rows intact, including their original match keys.
    final_list.extend(
        {key: value for key, value in record.items() if key in STORED_API_FIELDS}
        for record in deduped_new_records
    )
    
    print(f"\n📊 Hybrid Deduplication Stats:")
    print(f"   - Existing Handled:   {len(existing)}")
    print(f"   - Overwritten (ID):   {overwritten_count} (Old versions replaced by fresh API data)")
    print(f"   - Preserved (Legacy): {legacy_count}")
    print(f"   - Preserved (Modern): {preserved_count}")
    print(f"   - Legacy Overlap:     {legacy_overlap_count} (Legacy rows removed via composite key)")
    print(f"   - New Batch Added:    {len(deduped_new_records)}")
    print(f"   - Duplicate New IDs:  {duplicate_new_ids}")
    print(f"   - Duplicate New Keys: {duplicate_new_keys}")
    print(f"   - Final Total:        {len(final_list)}")

    # Sort by date descending
    final_list.sort(key=lambda x: x['date'], reverse=True)
    
    return final_list

def clean_nans(value):
    """Recursively replace NaN/Description with None for JSON compliance."""
    if isinstance(value, float):
        if value != value:  # checks for NaN
            return None
        return value
    if isinstance(value, dict):
        return {k: clean_nans(v) for k, v in value.items()}
    if isinstance(value, list):
        return [clean_nans(v) for v in value]
    return value

def save_data(records):
    """Save records to JSON with updated metadata."""
    if not records:
        raise ValueError("Refusing to replace Harvest history with an empty dataset")

    dates = [r['date'] for r in records]
    ids = [r['external_id'] for r in records if r.get('external_id')]
    if len(set(ids)) != len(ids):
        raise ValueError("Duplicate Harvest IDs in merged history")
    if any(type(r['hours']) not in (int, float) or not math.isfinite(r['hours'])
           or r['hours'] < 0 for r in records):
        raise ValueError("Invalid hours in merged history")
    
    # Sanitize records to remove NaN values (which break JSON)
    clean_records = clean_nans(records)
    
    output = {
        "metadata": {
            "generatedAt": datetime.now(timezone.utc).isoformat(),
            "recordCount": len(clean_records),
            "dateRange": {
                "start": min(dates),
                "end": max(dates)
            },
            "source": "harvest_api_sync_v2",
            "etlVersion": "harvest_api_sync v1.0",
            "note": "Incremental sync from Harvest API + Manual History"
        },
        "entries": clean_records
    }
    
    # Stage both writes first. Replace the canonical file last so a failed mirror
    # cannot advance the next sync's watermark. CI commits both in one Git commit.
    payload = json.dumps(output, indent=2, allow_nan=False)
    staged = {}
    try:
        for path in (DASHBOARD_FILE, OUTPUT_FILE):
            path.parent.mkdir(parents=True, exist_ok=True)
            with NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as temp:
                staged[path] = Path(temp.name)
                temp.write(payload)
        for path, temp_path in staged.items():
            temp_path.replace(path)
    finally:
        for temp_path in staged.values():
            temp_path.unlink(missing_ok=True)
    print(f"Saved {len(clean_records)} records to both Harvest snapshots.")

def main():
    try:
        # 1. Load existing state
        existing_entries, last_sync_date = load_existing_data()
        
        # 2. Fetch new data (incremental with safety lookback)
        # We look back 7 days to cover "forgot to log last week" scenarios.
        # Calculation: ~10 entries/day * 7 days = ~70 entries = 1 API page.
        # Rate Limit: 100 reqs/15s. This uses ~1% of quota. Very safe.
        last_date_obj = datetime.strptime(last_sync_date, "%Y-%m-%d")
        lookback_date = (last_date_obj - timedelta(days=7)).strftime("%Y-%m-%d")
        
        print(f"🗓️  Last sync date: {last_sync_date}")
        print(f"🔙 Looking back 7 days to: {lookback_date} (Safe overlap window)")
        
        new_raw_entries = fetch_time_entries(lookback_date)
        
        if not new_raw_entries:
            if any(row.get("external_id") and row["date"] >= lookback_date for row in existing_entries):
                raise ValueError("Empty Harvest response for a known nonempty overlap")
            print("✨ No new data found. Sync complete.")
            return

        # 3. Transform
        new_df = transform_api_data(new_raw_entries)
        
        # 4. Merge & Deduplicate
        final_records = merge_and_deduplicate(existing_entries, new_df)
        if (len(final_records) < len(existing_entries)
                or max(r["date"] for r in final_records) < last_sync_date):
            raise ValueError("Refusing to shrink or rewind Harvest history")
        
        # 5. Save
        save_data(final_records)
        print("🚀 Sync successfully completed!")
        
    except Exception as e:
        print(f"💥 Sync Failed: {e}")
        raise SystemExit(1) from e

if __name__ == "__main__":
    main()
