import csv
import math
import os
import re
from datetime import datetime, timezone
import requests
from bs4 import BeautifulSoup

URL = "https://kworb.net/spotify/artist/6XyY86QOPPrYVGvF9ch6wz_songs.html"
CSV_FILE = "linkin_park_spotify_stats.csv"
MILESTONES_CSV_FILE = "linkin_park_milestones.csv"

MILESTONES = [
    1_000_000,
    5_000_000,
    10_000_000,
    100_000_000,
    200_000_000,
    300_000_000,
    400_000_000,
    500_000_000,
    600_000_000,
    700_000_000,
    800_000_000,
    900_000_000,
    1_000_000_000,
    2_000_000_000,
]

# Keywords that identify non-studio versions (live, remixes, acoustic, etc.)
EXCLUDE_PATTERNS = [
    r"\blive\b",
    r"\bremix\b",
    r"\bremixx\b",
    r"\bacoustic\b",
    r"\bdemo\b",
    r"\bedit\b",
    r"\balternate\b",
    r"\balternative\b",
    r"\bsession\b",
    r"\binstrumental\b",
    r"\bacapella\b",
    r"\ba cappella\b",
    r"\bvocals and keyboard\b",
    r"\bperformance\b",
    r"\bmix\b",
    r"\breinterpretation\b",
    r"\bghost town version\b",
    r"\bsoundtrack version\b",
]
EXCLUDE_REGEX = re.compile("|".join(EXCLUDE_PATTERNS), re.IGNORECASE)

# Matches any (...) containing the word "Reanimation"
REANIMATION_PAREN_REGEX = re.compile(r"\s*\([^)]*reanimation[^)]*\)", re.IGNORECASE)

# Add exact Linkin Park song titles / interludes you want to exclude (not case-sensitive)
EXCLUDE_SONGS = [
    "empty spaces",
    "the requiem",
    "the radiance",
    "jornada del muerto",
    "wisdom, justice, and love",
    "fallout",
    "from zero (intro)",
    # Add more song titles here, each in quotes followed by a comma
]
EXCLUDE_SONGS_LOWER = {song.strip().lower() for song in EXCLUDE_SONGS}

COLS_PER_DAY = 6  # Rank, Rank +/-, Song Title, Total Streams, Daily Streams, Daily +/-


def format_with_dots(number_int):
    return f"{number_int:,}".replace(",", ".")


def format_signed_with_dots(number_int):
    if number_int > 0:
        return f"+{format_with_dots(number_int)}"
    elif number_int < 0:
        return f"-{format_with_dots(abs(number_int))}"
    return "0"


def parse_dotted_int(val):
    cleaned = str(val).replace(".", "").replace(",", "").replace("+", "").strip()
    if cleaned.lstrip("-").isdigit():
        return int(cleaned)
    return None


def clean_title(title):
    # Remove any parenthetical part containing "Reanimation"
    cleaned = REANIMATION_PAREN_REGEX.sub("", title)
    # Collapse any accidental double spaces left behind
    return re.sub(r"\s{2,}", " ", cleaned).strip()


def is_studio_song(title):
    stripped = title.strip()
    if stripped.startswith("*"):
        return False
    if stripped.lower() in EXCLUDE_SONGS_LOWER:
        return False
    return not bool(EXCLUDE_REGEX.search(stripped))


def fetch_stats():
    headers = {"User-Agent": "Mozilla/5.0"}
    response = requests.get(URL, headers=headers, timeout=30)
    response.raise_for_status()

    soup = BeautifulSoup(response.text, "html.parser")
    tables = soup.find_all("table")
    song_table = tables[1] if len(tables) > 1 else tables[0]

    songs = []
    rank = 1
    for tr in song_table.find_all("tr")[1:]:
        cols = [td.get_text(strip=True) for td in tr.find_all("td")]
        if len(cols) >= 3:
            raw_title = cols[0]
            if not is_studio_song(raw_title):
                continue

            title = clean_title(raw_title)
            total_num = parse_dotted_int(cols[1]) or 0
            daily_num = parse_dotted_int(cols[2]) or 0
            songs.append({
                "rank": rank,
                "title": title,
                "total": total_num,
                "daily": daily_num,
            })
            rank += 1

    return songs


def extract_previous_day_lookup(existing_data):
    """Reads the most recent day block from the CSV so we can calculate rank and daily deltas."""
    prev = {}
    if not existing_data or len(existing_data) < 2:
        return prev

    headers = existing_data[0]
    last_rank_idx = None
    for idx in range(len(headers) - 1, -1, -1):
        if headers[idx].endswith("Rank"):
            last_rank_idx = idx
            break

    if last_rank_idx is None:
        return prev

    block_has_deltas = (
        last_rank_idx + 5 < len(headers)
        and headers[last_rank_idx + 1].endswith(("Rank Change", "Rank +/-"))
    )

    for row in existing_data[1:]:
        if last_rank_idx >= len(row):
            continue
        rank_val = parse_dotted_int(row[last_rank_idx])
        if block_has_deltas:
            title_idx = last_rank_idx + 2
            daily_idx = last_rank_idx + 4
        else:
            title_idx = last_rank_idx + 1
            daily_idx = last_rank_idx + 3

        if title_idx < len(row) and daily_idx < len(row):
            title = row[title_idx].strip()
            if title.upper() == "TOTAL":
                continue
            daily_val = parse_dotted_int(row[daily_idx])
            if title and rank_val is not None and daily_val is not None:
                prev[title.lower()] = {"rank": rank_val, "daily": daily_val}

    return prev


def build_new_rows(songs, prev_lookup):
    rows = []
    sum_total = 0
    sum_daily = 0

    for s in songs:
        sum_total += s["total"]
        sum_daily += s["daily"]

        key = s["title"].strip().lower()
        if key in prev_lookup:
            rank_diff = prev_lookup[key]["rank"] - s["rank"]  # positive = moved up
            daily_diff = s["daily"] - prev_lookup[key]["daily"]

            if rank_diff > 0:
                rank_change_str = f"▲ {rank_diff}"
            elif rank_diff < 0:
                rank_change_str = f"▼ {abs(rank_diff)}"
            else:
                rank_change_str = "–"

            daily_change_str = format_signed_with_dots(daily_diff)
        else:
            rank_change_str = "–"
            daily_change_str = "0"

        rows.append([
            str(s["rank"]),
            rank_change_str,
            s["title"],
            format_with_dots(s["total"]),
            format_with_dots(s["daily"]),
            daily_change_str,
        ])

    rows.append([
        "",
        "",
        "TOTAL",
        format_with_dots(sum_total),
        format_with_dots(sum_daily),
        "",
    ])
    return rows


def save_csv_side_by_side(new_rows, existing_data):
    today = datetime.now(timezone.utc).strftime("%d-%m-%y")
    rank_header = f"{today} Rank"

    if existing_data and rank_header in existing_data[0]:
        print(f"Data for {today} already exists in {CSV_FILE}. Skipping duplicate.")
        return

    new_headers = [
        rank_header,
        "Rank +/-",
        "Song Title",
        "Total Streams",
        "Daily Streams",
        "Daily +/-",
    ]

    if not existing_data:
        updated_rows = [new_headers] + new_rows
    else:
        existing_width = len(existing_data[0])
        existing_data[0].extend([""] + new_headers)

        target_rows = max(len(existing_data) - 1, len(new_rows))
        updated_rows = [existing_data[0]]
        for i in range(target_rows):
            old_row = existing_data[i + 1] if i + 1 < len(existing_data) else [""] * existing_width
            while len(old_row) < existing_width:
                old_row.append("")
            new_row = new_rows[i] if i < len(new_rows) else [""] * COLS_PER_DAY
            updated_rows.append(old_row + [""] + new_row)

    with open(CSV_FILE, mode="w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f, delimiter=";")
        writer.writerows(updated_rows)


def create_milestones_csv_once(songs):
    """Creates linkin_park_milestones.csv once (skips if the file already exists)."""
    if os.path.isfile(MILESTONES_CSV_FILE):
        print(f"{MILESTONES_CSV_FILE} already exists. Skipping (one-time file).")
        return

    today = datetime.now(timezone.utc).strftime("%d-%m-%y")
    headers = [
        f"{today} Rank",
        "Song Title",
        "Total Streams",
        "Daily Streams",
        "Next Milestone",
        "Days Left",
    ]

    rows = []
    sum_total = 0
    sum_daily = 0

    for s in songs:
        total = s["total"]
        daily = s["daily"]
        sum_total += total
        sum_daily += daily

        next_milestone = next((m for m in MILESTONES if m > total), None)
        if next_milestone is None:
            milestone_str = "Max (>2B)"
            days_left_str = "–"
        else:
            milestone_str = format_with_dots(next_milestone)
            if daily > 0:
                days_left = math.ceil((next_milestone - total) / daily)
                days_left_str = format_with_dots(days_left)
            else:
                days_left_str = "N/A"

        rows.append([
            str(s["rank"]),
            s["title"],
            format_with_dots(total),
            format_with_dots(daily),
            milestone_str,
            days_left_str,
        ])

    rows.append([
        "",
        "TOTAL",
        format_with_dots(sum_total),
        format_with_dots(sum_daily),
        "",
        "",
    ])

    with open(MILESTONES_CSV_FILE, mode="w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f, delimiter=";")
        writer.writerow(headers)
        writer.writerows(rows)

    print(f"Created one-time milestone file: {MILESTONES_CSV_FILE}.")


if __name__ == "__main__":
    existing_data = []
    if os.path.isfile(CSV_FILE):
        with open(CSV_FILE, mode="r", newline="", encoding="utf-8") as f:
            existing_data = list(csv.reader(f, delimiter=";"))

    prev_lookup = extract_previous_day_lookup(existing_data)
    songs = fetch_stats()
    new_rows = build_new_rows(songs, prev_lookup)
    save_csv_side_by_side(new_rows, existing_data)
    create_milestones_csv_once(songs)
    print(f"Saved {len(songs)} studio tracks (plus TOTAL row) in {CSV_FILE}.")
