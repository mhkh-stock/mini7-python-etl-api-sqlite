"""Data-quality checks for Mini #7 (run: python3 src/checks.py).

These assert STRUCTURE and INVARIANTS of a live pipeline — never fixed
temperatures, because a re-run fetches a fresh forecast. If the API
shape changes or the load corrupts, these fail loudly.

The date checks anchor to the run_date STORED in the database — not to
today's date — so they verify any stored run on any later day. A buyer
who clones the repo tomorrow must see the same green run, not failures
for a forecast that is simply a day old.
"""

import json
import sqlite3
import sys
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DB = ROOT / "data" / "weather.db"
RAW = ROOT / "data" / "raw"
SUMMARY = ROOT / "outputs" / "summary.md"

passed = failed = 0


def check(name, cond, detail=""):
    global passed, failed
    if cond:
        passed += 1
        print(f"PASS: {name}")
    else:
        failed += 1
        print(f"FAIL: {name} {detail}")


check("database exists", DB.exists())
if not DB.exists():
    print("\nFAIL: data/weather.db missing — run python3 src/etl.py first")
    sys.exit(1)
con = sqlite3.connect(DB)
check("6 cities in dim_city",
      con.execute("SELECT COUNT(*) FROM dim_city").fetchone()[0] == 6)
check("42 forecast rows (6 cities x 7 days)",
      con.execute("SELECT COUNT(*) FROM fact_forecast").fetchone()[0] == 42)
check("one run_date only (no mixed runs)",
      con.execute("SELECT COUNT(DISTINCT run_date) FROM fact_forecast")
      .fetchone()[0] == 1)
# Anchor every date check below to the run stored in the DB.
run_date = con.execute("SELECT DISTINCT run_date FROM fact_forecast") \
    .fetchone()[0]
run_dt = date.fromisoformat(run_date)
check("run summary names the same run_date as the database",
      SUMMARY.exists() and f"({run_date})" in SUMMARY.read_text())
check("7 distinct forecast dates per city",
      con.execute("SELECT MIN(cnt) FROM (SELECT COUNT(DISTINCT forecast_date) "
                  "AS cnt FROM fact_forecast GROUP BY city)").fetchone()[0] == 7)
check("forecast window starts on run_date",
      con.execute("SELECT MIN(forecast_date) FROM fact_forecast")
      .fetchone()[0] == run_date)
check("forecast window ends 6 days out",
      con.execute("SELECT MAX(forecast_date) FROM fact_forecast")
      .fetchone()[0] == (run_dt + timedelta(days=6)).isoformat())
check("no nulls in any measure",
      con.execute("SELECT COUNT(*) FROM fact_forecast WHERE temp_max_c IS NULL "
                  "OR temp_min_c IS NULL OR precip_mm IS NULL "
                  "OR wind_max_kmh IS NULL").fetchone()[0] == 0)
check("max >= min on every row",
      con.execute("SELECT COUNT(*) FROM fact_forecast "
                  "WHERE temp_max_c < temp_min_c").fetchone()[0] == 0)
check("temperatures in plausible Pakistan range (-10 to 55 C)",
      con.execute("SELECT COUNT(*) FROM fact_forecast WHERE temp_max_c > 55 "
                  "OR temp_min_c < -10").fetchone()[0] == 0)
check("precipitation and wind never negative",
      con.execute("SELECT COUNT(*) FROM fact_forecast WHERE precip_mm < 0 "
                  "OR wind_max_kmh < 0").fetchone()[0] == 0)
check("no orphan rows (every city in dim_city)",
      con.execute("SELECT COUNT(*) FROM fact_forecast f LEFT JOIN dim_city c "
                  "ON c.city = f.city WHERE c.city IS NULL").fetchone()[0] == 0)

# Raw responses on disk match what was loaded.
raw_files = sorted(RAW.glob(f"*_{run_date}.json"))
check("6 raw API responses saved for this run", len(raw_files) == 6,
      f"got {len(raw_files)}")
# Always run this check: the old code skipped it entirely when fewer
# than 6 raw files existed, so the suite could report green with a
# check silently missing (found in the Dec 2026 review week).
raw_rows = 0
for f in raw_files:
    raw_rows += len(json.loads(f.read_text())["daily"]["time"])
check("raw files hold 42 forecast days",
      len(raw_files) == 6 and raw_rows == 42,
      f"got {len(raw_files)} files, {raw_rows} days")
check("run summary exists and names the hottest city",
      SUMMARY.exists() and "Hottest day" in SUMMARY.read_text())
# Coordinate snap: the API echoes the grid cell it actually used;
# it must stay close to the requested city-centre coordinates in
# dim_city (README says up to ~0.07 deg; Quetta snaps 0.063).
snap_ok = True
for _city, _lat, _lon in con.execute(
        "SELECT city, latitude, longitude FROM dim_city").fetchall():
    _raw = RAW / f"{_city.lower()}_{run_date}.json"
    if not _raw.exists():
        snap_ok = False
        continue
    _payload = json.loads(_raw.read_text())
    if (abs(_payload["latitude"] - _lat) > 0.07
            or abs(_payload["longitude"] - _lon) > 0.07):
        snap_ok = False
check("raw JSON coordinates snap within 0.07 deg of dim_city", snap_ok)
# Variant regressions: malformed payloads are rejected before any write.
sys.path.insert(0, str(ROOT / "src"))
import etl  # noqa: E402
_good = json.loads((RAW / f"lahore_{run_date}.json").read_text())
def _rejects(mutate):
    import copy
    payload = copy.deepcopy(_good)
    mutate(payload)
    try:
        etl.validate_payload("Lahore", payload)
        return False
    except ValueError:
        return True
check("variant: null/short payload arrays rejected",
      _rejects(lambda p: p["daily"]["precipitation_sum"].__setitem__(0, None))
      and _rejects(lambda p: p["daily"].__setitem__(
          "time", p["daily"]["time"][:3])))
check("variant: min>max and negative rain rejected",
      _rejects(lambda p: p["daily"]["temperature_2m_min"].__setitem__(0, 99))
      and _rejects(lambda p: p["daily"]["precipitation_sum"].__setitem__(0, -1)))
# Floor check: the suite must run all 19 checks above, so a check
# can never silently go missing again.
check("suite ran all 19 checks before this floor check",
      passed + failed == 19)
con.close()

print(f"\n{passed} passed, {failed} failed")
sys.exit(1 if failed else 0)
