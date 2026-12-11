"""Mini #7 — Python ETL: live weather API -> SQLite.

Extract: 7-day forecast for 6 Pakistani cities from the Open-Meteo
API (free, no key, no sign-up).
Transform: flatten the nested JSON into one tidy row per city per day.
Load: SQLite star-lite schema (fact_forecast + dim_city) with
data-quality checks run on every load.

This is a LIVE pipeline, not a seeded sample: re-running fetches fresh
forecasts, so the numbers change with the weather. The checks assert
structure and invariants (row counts, ranges, no duplicates) — never
fixed temperatures. The raw API responses are saved under data/raw/
so any run can be replayed offline with --from-raw.

Every payload is validated BEFORE anything is written: a malformed
response (short arrays, nulls, min > max, negative rain) fails the
run with the previous database, raw files and summary untouched.
The new database is built beside the old one and swapped in only
once it is complete.

Run:  python3 src/etl.py                    (fetch + load)
      python3 src/etl.py --from-raw 2026-11-06   (offline replay)
      python3 src/checks.py                 (verify the loaded database)
"""

import argparse
import json
import math
import sqlite3
import sys
import time
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"
DB = ROOT / "data" / "weather.db"
SUMMARY = ROOT / "outputs" / "summary.md"

CITIES = [
    ("Lahore", 31.52, 74.36),
    ("Karachi", 24.86, 67.01),
    ("Islamabad", 33.68, 73.05),
    ("Peshawar", 34.01, 71.58),
    ("Quetta", 30.18, 67.01),
    ("Gilgit", 35.92, 74.31),
]
FORECAST_DAYS = 7
API = "https://api.open-meteo.com/v1/forecast"
DAILY_KEYS = ("time", "temperature_2m_max", "temperature_2m_min",
              "precipitation_sum", "wind_speed_10m_max")


def fetch(city, lat, lon):
    """One API call with a retry; returns the parsed JSON."""
    import requests  # only the live fetch needs it; replay is stdlib-only
    params = {
        "latitude": lat,
        "longitude": lon,
        "daily": "temperature_2m_max,temperature_2m_min,"
                 "precipitation_sum,wind_speed_10m_max",
        "timezone": "Asia/Karachi",
        "forecast_days": FORECAST_DAYS,
    }
    last_err = None
    for attempt in (1, 2, 3):
        try:
            r = requests.get(API, params=params, timeout=20)
            r.raise_for_status()
            return r.json()
        except requests.RequestException as e:
            last_err = e
            time.sleep(2 * attempt)
    raise RuntimeError(f"Open-Meteo failed for {city}: {last_err}")


def validate_payload(city, payload):
    """Raise ValueError unless the payload is a complete, sane forecast."""
    daily = payload.get("daily") if isinstance(payload, dict) else None
    if not isinstance(daily, dict):
        raise ValueError(f"{city}: payload has no 'daily' object")
    for key in DAILY_KEYS:
        if not isinstance(daily.get(key), list) \
                or len(daily[key]) != FORECAST_DAYS:
            raise ValueError(
                f"{city}: daily.{key} must be a list of "
                f"{FORECAST_DAYS} values")
    days = []
    for value in daily["time"]:
        try:
            days.append(date.fromisoformat(value))
        except (TypeError, ValueError):
            raise ValueError(f"{city}: bad forecast date {value!r}")
    if days != [days[0] + timedelta(days=i) for i in range(FORECAST_DAYS)]:
        raise ValueError(f"{city}: forecast dates are not consecutive")
    for i in range(FORECAST_DAYS):
        tmax = daily["temperature_2m_max"][i]
        tmin = daily["temperature_2m_min"][i]
        precip = daily["precipitation_sum"][i]
        wind = daily["wind_speed_10m_max"][i]
        for label, v in (("temp_max", tmax), ("temp_min", tmin),
                         ("precip", precip), ("wind", wind)):
            if isinstance(v, bool) or not isinstance(v, (int, float)) \
                    or not math.isfinite(v):
                raise ValueError(f"{city} day {i}: {label} is not a number: {v!r}")
        if tmax < tmin:
            raise ValueError(f"{city} day {i}: temp_max {tmax} < temp_min {tmin}")
        if precip < 0 or wind < 0:
            raise ValueError(f"{city} day {i}: negative precip/wind")
    return daily


def transform(city, daily, run_date):
    return [{
        "city": city,
        "forecast_date": daily["time"][i],
        "temp_max_c": daily["temperature_2m_max"][i],
        "temp_min_c": daily["temperature_2m_min"][i],
        "precip_mm": daily["precipitation_sum"][i],
        "wind_max_kmh": daily["wind_speed_10m_max"][i],
        "run_date": run_date,
    } for i in range(FORECAST_DAYS)]


def load(rows, run_date):
    """Build a fresh DB beside the live one, then swap it in."""
    DB.parent.mkdir(parents=True, exist_ok=True)
    tmp = DB.with_suffix(".db.tmp")
    if tmp.exists():
        tmp.unlink()
    con = sqlite3.connect(tmp)
    try:
        con.execute("PRAGMA foreign_keys = ON")
        con.executescript((ROOT / "sql" / "schema.sql").read_text())
        con.executemany("INSERT INTO dim_city VALUES (?, ?, ?)", CITIES)
        con.executemany(
            "INSERT INTO fact_forecast VALUES "
            "(:city, :forecast_date, :temp_max_c, :temp_min_c, :precip_mm, "
            ":wind_max_kmh, :run_date)", rows)
        con.commit()
        n = con.execute("SELECT COUNT(*) FROM fact_forecast").fetchone()[0]
        hottest = con.execute(
            "SELECT city, MAX(temp_max_c) FROM fact_forecast "
            "GROUP BY city ORDER BY 2 DESC, city LIMIT 1").fetchone()
        coldest = con.execute(
            "SELECT city, MIN(temp_min_c) FROM fact_forecast "
            "GROUP BY city ORDER BY 2 ASC, city LIMIT 1").fetchone()
        wettest = con.execute(
            "SELECT city, SUM(precip_mm) FROM fact_forecast "
            "GROUP BY city ORDER BY 2 DESC, city LIMIT 1").fetchone()
    finally:
        con.close()
    tmp.replace(DB)
    SUMMARY.parent.mkdir(parents=True, exist_ok=True)
    SUMMARY.write_text(
        f"# Mini #7 — Weather ETL run ({run_date})\n\n"
        f"Live {FORECAST_DAYS}-day forecast for {len(CITIES)} Pakistani "
        f"cities, fetched from Open-Meteo and loaded into "
        f"`data/weather.db`.\n\n"
        f"- Rows loaded: **{n}** ({len(CITIES)} cities x "
        f"{FORECAST_DAYS} days)\n"
        f"- Hottest day in the window: **{hottest[0]}**, "
        f"{hottest[1]:.1f} C max\n"
        f"- Coldest night in the window: **{coldest[0]}**, "
        f"{coldest[1]:.1f} C min\n"
        f"- Wettest week: **{wettest[0]}**, {wettest[1]:.1f} mm total\n\n"
        f"Re-run any time: `python3 src/etl.py` fetches a fresh "
        f"forecast; `python3 src/checks.py` verifies the load.\n",
        encoding="utf-8")
    print(f"loaded {n} rows for {run_date}")
    print(f"hottest: {hottest[0]} {hottest[1]:.1f}C | "
          f"coldest: {coldest[0]} {coldest[1]:.1f}C | "
          f"wettest: {wettest[0]} {wettest[1]:.1f}mm")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--from-raw", metavar="YYYY-MM-DD",
                        help="replay saved raw responses for this run "
                             "date instead of fetching (offline)")
    args = parser.parse_args(argv)
    RAW.mkdir(parents=True, exist_ok=True)

    if args.from_raw:
        run_date = args.from_raw
        payloads = {}
        for city, _lat, _lon in CITIES:
            path = RAW / f"{city.lower()}_{run_date}.json"
            if not path.exists():
                print(f"FAIL: no saved raw response {path.name}")
                return 1
            payloads[city] = json.loads(path.read_text(encoding="utf-8"))
    else:
        run_date = date.today().isoformat()
        payloads = {city: fetch(city, lat, lon) for city, lat, lon in CITIES}

    # Validate everything before writing anything.
    try:
        rows = []
        for city, _lat, _lon in CITIES:
            rows += transform(city, validate_payload(city, payloads[city]),
                              run_date)
    except ValueError as exc:
        print(f"FAIL: {exc} — previous load left untouched")
        return 1

    if not args.from_raw:
        for city, _lat, _lon in CITIES:
            (RAW / f"{city.lower()}_{run_date}.json").write_text(
                json.dumps(payloads[city], indent=2), encoding="utf-8")
    load(rows, run_date)
    return 0


if __name__ == "__main__":
    sys.exit(main())
