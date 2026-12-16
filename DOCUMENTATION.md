# Mini #7 — Python ETL: Live Weather API to SQLite: Full Documentation

I am Muhammad Hashir. I built this project to show the data engineering half of data
analysis work. I fetch live data from a public API. I clean and check it. I load it
into a database. Then I prove the load is correct with checks that run as code.

The data in this project is live public forecast data. It is not sample data and it
is not invented. It comes from the Open-Meteo forecast API. Weather data by
Open-Meteo ([open-meteo.com](https://open-meteo.com), CC BY 4.0).

The saved run in this repository is dated 2026-11-06. Every headline number in this
document is from that saved run, unless I say otherwise. A fresh live run will give
different numbers. That is the point of a live pipeline.

## 1. Overview

This is a small, complete ETL pipeline. ETL means extract, transform, and load.

- Extract: I call the Open-Meteo API once for each of 6 Pakistani cities. Each call
  asks for a 7-day daily forecast.
- Transform: I flatten the nested JSON response into one tidy row per city per day.
  That gives 42 rows.
- Load: I write those rows into a SQLite database with two tables, `dim_city` and
  `fact_forecast`.

The 6 cities are Lahore, Karachi, Islamabad, Peshawar, Quetta, and Gilgit. For each
city and each day I store four measures:

- the forecast maximum temperature, in degrees Celsius;
- the forecast minimum temperature, in degrees Celsius;
- the forecast precipitation total, in millimetres;
- the forecast maximum wind speed at 10 metres, in kilometres per hour.

The pipeline has two ways to run. The live way fetches a fresh forecast from the
API. The replay way rebuilds the database from the raw JSON files saved on disk,
with no network at all.

Three design choices carry the project:

1. I save every raw API response before I trust it. Any run can be audited later,
   and any run can be replayed offline.
2. I validate every payload before I write anything. A bad response fails the run
   and leaves the previous database, raw files, and summary untouched.
3. I check the loaded database with 20 data-quality checks. The checks assert
   structure and invariants, never fixed temperatures, because the weather changes.

There is no dashboard and no web app. The deliverable is the pipeline, the database
it builds, one summary file, five analysis queries, and the checks.

## 2. Business problem

Most portfolio projects start with a clean file that someone else prepared. Real
analyst work often starts earlier than that. The data sits behind an API. It arrives
as nested JSON. It can be missing, malformed, or quietly changed in shape. Someone
has to get it into a database, in a shape that SQL can query, and prove that nothing
was lost or corrupted on the way.

The business question for this project is:

> Can I trust a pipeline that pulls live data every day, and how
> would I know the moment it breaks?

That question breaks into smaller ones:

- Can I fetch the data reliably, with a retry when a call fails?
- Can I keep the raw response, so I can replay or audit a run after the fact?
- Can I reject a malformed response before it overwrites good data?
- Can I load the data into a written schema, with keys and constraints, instead of a
  loose pile of rows?
- Can I prove, after every load, that the row count, the date window, the value
  ranges, and the raw files all agree?
- Can a reader clone the repository tomorrow, rebuild everything, and see the same
  green checks, even though the forecast itself is a day older?

Weather is a good test case for this. The data is public and free. It changes every
day, so fixed expected values are useless. The checks have to assert what must
always be true. That is the same discipline a real daily pipeline needs.

## 3. What it delivers

The project delivers a working pipeline and the proof that it works. In concrete
terms:

- One Python ETL script, `src/etl.py`. It fetches, validates, transforms, and loads.
  It also replays a saved run offline.
- One Python checks script, `src/checks.py`. It runs 20 checks against the loaded
  database and the raw files.
- One schema file, `sql/schema.sql`, with two tables.
- One analysis file, `sql/analysis.sql`, with 5 questions.
- Six saved raw API responses in `data/raw/`, one per city, for the 2026-11-06 run.
- One summary file, `outputs/summary.md`, with the headline of the saved run.
- A SQLite database, `data/weather.db`, which every run rebuilds. It is not uploaded
  to the repository. The scripts rebuild it.

The headline numbers of the saved 2026-11-06 run are:

- 42 rows loaded. That is 6 cities times 7 days.
- The forecast window is 2026-11-06 to 2026-11-12.
- The hottest day is Karachi on 2026-11-07, at 35.6 °C maximum.
- The coldest night is Gilgit on 2026-11-06, at 6.2 °C minimum.
- The wettest week is Gilgit, with 8.5 mm of precipitation in total across the 7
  days.
- Total precipitation across all 6 cities is 15.3 mm. Gilgit alone is 8.5 mm of
  that, about 55.6 percent.
- Karachi and Lahore have 0.0 mm and zero rainy days in the window.
- The biggest day-night temperature swing is Quetta on 2026-11-10, at 14.9 °C.
- The strongest forecast wind is Islamabad, at 14.4 km/h.
- All 20 checks pass on the saved run. They also pass on a clean offline rebuild
  from the raw files.

Section 11 gives the full results. Section 9 explains the checks.

## 4. Data

### 4.1 Source

The source is the Open-Meteo forecast API, at
`https://api.open-meteo.com/v1/forecast`. It is free. It needs no API key and no
sign-up. The README notes a free tier of 10,000 calls per day. This pipeline makes
exactly 6 calls per live run, one per city, so it sits well inside that limit.

The data licence is CC BY 4.0. I can use and redistribute the data, including
commercially, with attribution. I credit Open-Meteo in the README and in this
document.

These are model forecasts, not observed weather. A forecast for 2026-11-12 made on
2026-11-06 is a prediction. It is not a measurement of what the weather later did.

### 4.2 What I request

For each city I send the latitude and longitude of the city centre, the timezone
`Asia/Karachi`, and `forecast_days` set to 7. I ask for four daily variables:

- `temperature_2m_max`
- `temperature_2m_min`
- `precipitation_sum`
- `wind_speed_10m_max`

The city coordinates are fixed in `src/etl.py`:

| City | Latitude | Longitude |
|---|---|---|
| Lahore | 31.52 | 74.36 |
| Karachi | 24.86 | 67.01 |
| Islamabad | 33.68 | 73.05 |
| Peshawar | 34.01 | 71.58 |
| Quetta | 30.18 | 67.01 |
| Gilgit | 35.92 | 74.31 |

### 4.3 What comes back

Each response is one JSON object. It echoes the latitude and longitude the model
actually used. It carries the timezone, the UTC offset, the elevation, the units,
and a `daily` object. The `daily` object holds five parallel arrays, each with 7
values: `time`, `temperature_2m_max`, `temperature_2m_min`, `precipitation_sum`, and
`wind_speed_10m_max`. Position `i` in each array describes the same day.

The saved responses confirm the units. Temperature is in °C. Precipitation is in mm.
Wind speed is in km/h. The timezone is `Asia/Karachi` and the UTC offset is 18,000
seconds, which is 5 hours.

The model snaps each requested coordinate to its nearest grid cell. So the echoed
coordinates differ slightly from the city centre. In the saved run the largest
difference is Quetta's longitude: 66.94737 echoed against 67.01 requested, a
difference of about 0.063 degrees. Every city is within 0.07 degrees on both
latitude and longitude. One of the checks proves this on every run.

The echoed elevations also make sense for the geography. Karachi sits at 8.0 metres.
Lahore is at 219.0 metres. Peshawar is at 341.0 metres. Islamabad is at 526.0
metres. Gilgit is at 1,469.0 metres. Quetta is the highest at 1,698.0 metres. I do
not load elevation into the database. It stays in the raw JSON.

### 4.4 The saved run

The repository holds one saved run, dated 2026-11-06. It has 6 raw JSON files, one
per city, named like `lahore_2026-11-06.json`. Each file holds 7 forecast days.
Together they hold 42 forecast days, from 2026-11-06 to 2026-11-12.

The ranges across the 42 loaded rows are:

- Maximum temperature: 15.6 °C to 35.6 °C.
- Minimum temperature: 6.2 °C to 24.2 °C.
- Precipitation: 0.0 mm to 5.4 mm in a single day. The 5.4 mm day is Gilgit on
  2026-11-11.
- Wind: 1.8 km/h to 14.4 km/h.

I keep the raw files exactly as the API sent them, written with two-space
indentation. Nothing in `data/raw/` is deleted by a run. A live run on a new date
adds 6 new files. Old files accumulate, so history lives in the raw folder even
though the database keeps only the latest run.

## 5. Architecture/pipeline

The pipeline is one script with four stages. I keep it in one file on purpose. A
reader can follow the whole flow top to bottom.

### 5.1 Extract

In live mode, `fetch()` in `src/etl.py` makes one API call per city. Each call has a
20-second timeout. If a call fails, I retry. There are 3 attempts in total. Between
attempts I wait, with the wait growing by attempt: 2 seconds, then 4 seconds, then 6
seconds. If all 3 attempts fail, the run stops with a clear error naming the city.
Nothing is written.

Only the live fetch needs the `requests` library. I import it inside `fetch()`, not
at the top of the file. That means the offline replay needs only the Python standard
library.

In replay mode, `--from-raw <run-date>` reads the 6 saved JSON files for that date
instead of calling the API. If any file is missing, the run stops and names the
missing file. I tested this: replaying a date with no saved files fails cleanly with
exit code 1 and leaves the database untouched.

### 5.2 Validate

Validation happens before any write. This order matters. A malformed response must
never overwrite a good load.

`validate_payload()` checks each city's payload:

- The payload must have a `daily` object.
- Each of the five daily arrays must be a list of exactly 7 values.
- Every date in the `time` array must parse as a real date.
- The 7 dates must be consecutive, with no gaps and no repeats.
- Every measure must be a real, finite number. Nulls, strings, booleans, and
  infinity are all rejected.
- The maximum temperature must never be below the minimum.
- Precipitation and wind must never be negative.

If any city fails validation, the whole run fails. The error message names the city
and the problem. The previous database, raw files, and summary stay exactly as they
were.

### 5.3 Transform

`transform()` flattens the parallel arrays into rows. For each of the 7 positions it
builds one dictionary with the city, the forecast date, the four measures, and the
run date. Six cities give 42 dictionaries. The API field names become database
column names here: for example `temperature_2m_max` becomes `temp_max_c`, and
`wind_speed_10m_max` becomes `wind_max_kmh`.

There is no rounding in the transform. Values load exactly as the API sent them.
Rounding happens only in display, in the summary and in the analysis queries.

### 5.4 Load

`load()` builds a fresh database beside the live one, at `data/weather.db.tmp`. It
applies `sql/schema.sql`, inserts the 6 cities, then inserts the 42 rows. It reads
back the row count and the three headline figures from the new database. Only then
does it swap the new file into place as `data/weather.db` with an atomic replace. If
anything fails while building, the old database is still there, whole.

After the swap, `load()` rewrites `outputs/summary.md` from the figures it read
back. So the summary always describes the database that is actually on disk, not the
data the script hoped to load.

In live mode, the raw JSON files are written after validation and before the load.
In replay mode they are not rewritten, because they are the input.

### 5.5 Check

`src/checks.py` is a separate script. I run it after the load. It opens the
database, reads the stored run date, and runs 20 checks against the database, the
raw files, and the summary. It prints one PASS or FAIL line per check and exits with
code 1 if anything failed. Section 9 lists every check.

The checks anchor to the `run_date` stored in the database, not to today's date. So
they verify any stored run on any later day. A clone checked tomorrow still goes
green. That was a deliberate design decision, and it is why the saved 2026-11-06 run
still passes today.

## 6. Database design

The schema is a small star shape: one dimension table and one fact table. The full
definition is in `sql/schema.sql`. The loader applies that file on every run, so the
schema in the repository is the schema in the database. There is no drift between
the two.

`dim_city` holds one row per city:

| Column | Type | Meaning |
|---|---|---|
| `city` | TEXT, primary key | City name |
| `latitude` | REAL, not null | Requested latitude, decimal degrees |
| `longitude` | REAL, not null | Requested longitude, decimal degrees |

`fact_forecast` holds one row per city per day:

| Column | Type | Meaning |
|---|---|---|
| `city` | TEXT, not null, foreign key | City the row belongs to |
| `forecast_date` | TEXT, not null | The day being forecast, `YYYY-MM-DD` |
| `temp_max_c` | REAL, not null | Forecast daily maximum temperature, °C |
| `temp_min_c` | REAL, not null | Forecast daily minimum temperature, °C |
| `precip_mm` | REAL, not null | Forecast daily precipitation total, mm |
| `wind_max_kmh` | REAL, not null | Forecast daily maximum wind at 10 m, km/h |
| `run_date` | TEXT, not null | The date the forecast was fetched |

The grain is one row per city per forecast day. The primary key is the pair (`city`,
`forecast_date`). That key makes a duplicate city-day impossible to insert. Every
column is `NOT NULL`, so a row cannot exist with a missing measure. The `city`
column references `dim_city`, and the loader turns foreign keys on.

The `run_date` column stamps the fetch. It proves which run a row came from. The
current design keeps one run in the database: each load rebuilds the file. So
`run_date` has exactly one distinct value, and a check proves it. The stamp still
earns its place. It anchors the date checks, it ties the summary to the database,
and it leaves the door open to keeping history later without changing the grain.

Dates are stored as ISO text, `YYYY-MM-DD`. ISO text sorts in date order, compares
correctly as text, and reads clearly in any query result. For a 7-day window in
SQLite, that is the right trade.

There are no extra indexes. The primary key covers the natural lookup, and 42 rows
do not need more. I would rather show a clean schema than decorate a tiny table.

## 7. Transformation & analysis logic

### 7.1 Transformation rules

The transform is small, and I keep it strict:

- One output row per city per day. No aggregation at load time.
- Values load as sent. No rounding, no unit conversion, no filling of missing
  values. Missing or invalid values fail validation instead of being repaired
  silently.
- The run date is stamped on every row at transform time.
- City names come from my fixed list in `src/etl.py`, not from the API response. The
  API does not return a city name. The name is my label for the coordinates I
  requested.

The headline figures in the summary are computed in SQL inside `load()`, from the
freshly built database:

- Hottest: the city with the highest `temp_max_c`. Ties break by city name, so the
  answer is stable.
- Coldest: the city with the lowest `temp_min_c`. Ties break by city name.
- Wettest: the city with the highest total `precip_mm` over the 7 days. Ties break
  by city name.

Each figure is shown to one decimal place in the summary.

### 7.2 Analysis queries

`sql/analysis.sql` holds 5 ready-to-run questions:

1. The hottest city-day in the window. One row: city, date, and maximum temperature.
2. The wettest week by city. Total precipitation per city, rounded to one decimal,
   wettest first.
3. The biggest day-night temperature swing. The top 5 rows by `temp_max_c -
   temp_min_c`, rounded to one decimal.
4. Average maximum and minimum temperature by city. This is the warmth ranking of
   the week.
5. Rainy days per city, counting days with precipitation above zero. Every city is
   listed, even one with zero rainy days. A city must show 0, not vanish. I use a
   `CASE` inside `SUM` for this, not a `WHERE` filter, for exactly that reason.

The queries are plain SQLite. They run with the `sqlite3` command line tool or any
SQLite client. They read only `fact_forecast`. None of them changes data.

### 7.3 What the logic deliberately does not do

I do not average the forecasts into a single "Pakistan weather" number. Six cities
at very different elevations do not average into anything meaningful. I do not
compare forecast against observed weather, because I do not fetch observations. I do
not smooth or adjust the model output. The project's job is a trustworthy load, and
the analysis stays descriptive.

## 8. Outputs

The pipeline produces three outputs.

First, `data/weather.db`, the SQLite database. It holds 6 rows in `dim_city` and 42
rows in `fact_forecast` for the saved run. It is rebuilt on every run and kept out
of the repository by `.gitignore`, which ignores `*.db` files. A fresh clone does
not have it until the pipeline runs. That is expected, and the checks say so plainly
if it is missing.

Second, `outputs/summary.md`, the headline of the latest run. For the saved run it
reads, in full substance:

- Run date 2026-11-06.
- Rows loaded: 42, which is 6 cities times 7 days.
- Hottest day: Karachi, 35.6 °C maximum.
- Coldest night: Gilgit, 6.2 °C minimum.
- Wettest week: Gilgit, 8.5 mm total.

The summary is rewritten on every load, from figures read back out of the new
database. It cannot describe a different run from the one in the database, and a
check proves the run dates match.

Third, the raw JSON files in `data/raw/`. A live run writes 6 new files, one per
city, named with the run date. These are both an output and an audit trail. They are
also the input for offline replay.

The console output is small and plain. A load prints the row count, the run date,
and the three headline figures. The checks print one line per check and a final
passed and failed count.

There are no charts in this project. The analysis queries return tables. For 42
rows, a table is the honest output.

## 9. Data-quality checks

`src/checks.py` runs 20 checks. I ran them on the saved run as it stands in the
repository: 20 passed, 0 failed. I also rebuilt the project from a clean copy with
no database, replayed the saved raw files offline, and ran the checks again: 20
passed, 0 failed. The rebuilt summary is byte-identical to the saved one, and the
rebuilt fact rows match the saved rows exactly.

The 20 checks, in the order they run:

1. The database exists. If it does not, the script stops with a message telling me
   to run the ETL first.
2. There are 6 cities in `dim_city`.
3. There are 42 forecast rows, 6 cities times 7 days.
4. There is one `run_date` only. No mixed runs.
5. The summary names the same run date as the database.
6. Each city has 7 distinct forecast dates.
7. The forecast window starts on the run date.
8. The forecast window ends 6 days out.
9. There are no nulls in any measure.
10. Maximum is at least minimum on every row.
11. Temperatures sit in a plausible Pakistan range, from -10 °C to 55 °C.
12. Precipitation and wind are never negative.
13. There are no orphan rows. Every fact city exists in `dim_city`.
14. Six raw API responses are saved for this run.
15. The raw files hold 42 forecast days in total.
16. The summary exists and names the hottest city.
17. The raw JSON coordinates snap within 0.07 degrees of the requested coordinates
    in `dim_city`.
18. Variant test: a payload with a null value, and a payload with a short date
    array, are both rejected by validation.
19. Variant test: a payload with minimum above maximum, and a payload with negative
    rain, are both rejected.
20. Floor check: the suite ran all 19 checks before this one, so a check can never
    silently go missing.

Checks 18 and 19 are regression tests. They take the saved Lahore payload, break it
in memory in four ways, and prove that `validate_payload()` rejects each broken
copy. The files on disk are not touched.

Check 20 exists because of a real lesson. An earlier version of the raw-days check
was skipped entirely when fewer than 6 raw files existed. The suite could report
green with a check silently missing. Now that check always runs, and the floor check
counts the suite itself.

Two honest notes on coverage. First, the checks prove structure and invariants. They
cannot prove the forecast is accurate. No check can. Second, the variant tests break
the Lahore payload only. The validation code is the same for every city, so one city
proves the logic, but I state the limit plainly.

There is no file-inventory check in this project. Adding this documentation file
does not change any check result. The count stays 20 passed, 0 failed.

## 10. How to run/reproduce

From a fresh clone, in 5 steps:

1. Install the one dependency: `pip install -r requirements.txt`. It pins `requests`
   version 2.34.2. Only the live fetch needs it.
2. Build the database. For a fresh live forecast, run `python3 src/etl.py`. To
   reproduce the saved 2026-11-06 run exactly, with no network, run `python3
   src/etl.py --from-raw 2026-11-06`.
3. Verify the load: `python3 src/checks.py`. Expect 20 passed, 0 failed.
4. Run the analysis: `sqlite3 data/weather.db < sql/analysis.sql`. This prints the 5
   answers. For the saved run, the first answer is Karachi on 2026-11-07 at 35.6 °C.
5. Read `outputs/summary.md` for the headline of the run you just loaded.

Two things to expect. First, a fresh clone has no `data/weather.db`, because the
database is rebuilt, not uploaded. Running the checks before step 2 fails with a
clear message. That is correct behaviour, not a broken clone. Second, a live run
fetches today's forecast, so its numbers differ from the saved run. The checks still
pass, because they assert invariants. To see the exact numbers in this document, use
the replay command in step 2.

The replay path needs only Python 3 and its standard library. The live path also
needs network access to the Open-Meteo API.

## 11. Results

All results below are the saved 2026-11-06 run, forecast window 2026-11-06 to
2026-11-12. I verified each number three ways: from the saved database, from the raw
JSON files, and from a clean offline rebuild. All three agree.

### 11.1 The week by city

| City | Avg max °C | Avg min °C | Precip mm | Rainy days | Max wind km/h |
|---|---|---|---|---|---|
| Karachi | 33.3 | 22.9 | 0.0 | 0 | 13.2 |
| Lahore | 28.6 | 17.0 | 0.0 | 0 | 9.6 |
| Peshawar | 25.5 | 14.6 | 2.1 | 3 | 8.9 |
| Islamabad | 24.7 | 15.4 | 3.9 | 2 | 14.4 |
| Quetta | 22.6 | 10.1 | 0.8 | 1 | 13.1 |
| Gilgit | 19.1 | 7.8 | 8.5 | 3 | 7.4 |

Averages are over the 7 forecast days, rounded to one decimal. The table is sorted
by average maximum temperature, warmest first. That is analysis question 4.

Karachi is the warmest city by a clear margin. Its average maximum of 33.3 °C is 4.7
degrees above Lahore, the second warmest. Gilgit is the coldest, with an average
maximum of 19.1 °C and an average minimum of 7.8 °C. The gap between the warmest and
coldest average maximum is 14.2 degrees. That is a November week across Pakistan in
one table: a warm coast, a mild plains belt, and cold highlands.

### 11.2 Extremes

- Hottest day: Karachi, 2026-11-07, 35.6 °C. Karachi also holds the second and third
  hottest days, 34.6 °C on 2026-11-06 and 34.0 °C on 2026-11-12.
- Coldest night: Gilgit, 2026-11-06, 6.2 °C. Gilgit holds the three coldest nights
  in the window.
- The full spread between the hottest maximum and the coldest minimum is 29.4
  degrees.
- Biggest day-night swing: Quetta on 2026-11-10, 14.9 °C, from 23.9 °C down to 9.0
  °C. Quetta holds three of the top five swings. That fits a high, dry city at 1,698
  metres.
- Strongest wind: Islamabad on 2026-11-06, 14.4 km/h. The calmest day is Gilgit on
  2026-11-08, at 1.8 km/h.

### 11.3 Rain

Total forecast precipitation across the 6 cities is 15.3 mm. Gilgit takes 8.5 mm of
it, about 55.6 percent. Islamabad takes 3.9 mm. Peshawar takes 2.1 mm. Quetta takes
0.8 mm. Karachi and Lahore take none.

The rain is concentrated at the end of the window. Across all cities, 2026-11-11
carries 9.3 mm and 2026-11-12 carries 4.2 mm. Together that is 13.5 mm of the 15.3
mm total. The middle three days, 2026-11-07 to 2026-11-09, carry no forecast rain
anywhere.

Nine of the 42 city-days have rain above zero. Gilgit and Peshawar have 3 rainy days
each. Islamabad has 2. Quetta has 1. Karachi and Lahore have 0, and the analysis
query still lists them with 0, as designed.

The single wettest day is Gilgit on 2026-11-11, at 5.4 mm. That one day is more than
a third of all the rain in the window.

### 11.4 What this proves

The weather reading is secondary. The main result is the pipeline behaviour:

- A live API response becomes 42 clean, keyed, queryable rows.
- The raw responses are kept, so the run replays offline to the identical database
  rows and the identical summary.
- A malformed payload is rejected before any write, proven by the variant checks.
- Twenty invariant checks pass on the saved run and on a clean rebuild, on a later
  date than the run itself.

## 12. Limitations & honest notes

I state the limits plainly.

- Forecast, not observation. These numbers are model predictions made on 2026-11-06.
  I never compare them with the weather that actually happened. Forecast accuracy is
  out of scope.
- One run in the database. Every load rebuilds `data/weather.db`, so only the latest
  forecast is queryable. History lives in `data/raw/`, one JSON file per city per
  run date. Nothing deletes those files, so they accumulate across live runs.
  Keeping forecast history in the database would need a schema change to the primary
  key, and I have not made it.
- Fixed shape. The 6 cities and the 7-day window are constants in `src/etl.py`. A
  different city list or a longer window needs a code change, not a flag. The only
  command-line option is `--from-raw`.
- One variable set. I fetch four daily variables. Hourly data, humidity, pressure,
  and weather codes are available from the same API, but I do not request them.
- Coordinates snap to the model grid. The forecast is for the grid cell near each
  city centre, within 0.07 degrees in the saved run. It is not a reading at an exact
  street address.
- Validation has edges I know about. It checks the `daily` arrays and the measures.
  It does not check that the first forecast date equals the run date; the checks
  script catches that after load instead. It does not validate the echoed latitude
  and longitude at load time; the snap check catches that after load. A payload with
  the right shape but wrong units would pass validation, because I trust the API's
  unit contract.
- The checks can stop early in two rough spots. If the saved Lahore raw file is
  missing, the variant tests raise an error instead of printing a clean FAIL line. A
  malformed raw JSON file would do the same. The exit is still non-zero, so nothing
  passes silently, but the message is a traceback, not a tidy check line. I have
  left this as a known rough edge rather than hide it.
- Retry timing is simple. After the third failed attempt the script still sleeps
  once before raising the error. That wastes a few seconds on a dead network. It
  changes no result.
- Analysis ties are only partly controlled. The summary figures break ties by city
  name. In `sql/analysis.sql`, question 2 orders by total precipitation only, so two
  cities tied at 0.0 mm can appear in either order. The values are correct; only the
  row order of equals is unspecified.
- The README run steps number two steps as step 4. The commands themselves are
  correct and in the right order. It is a numbering slip in the text, which I note
  here rather than quietly rewrite history.
- Scale is small by design. Six calls and 42 rows prove the pattern. A production
  version would add scheduling, logging, alerting on check failure, and a history
  table. None of that is in this project, and I do not claim it.
- The database file is not in the repository. A reader who runs the checks before
  the ETL sees a failure message. That is the intended first-run experience, and
  section 10 explains it.

None of these limits changes a number in section 11. They mark where the project
ends.

## 13. File structure

The repository holds these files:

```text
mini7-python-etl-api-sqlite/
  README.md                  Project overview and run steps
  DOCUMENTATION.md           This document
  LICENSE                    Proprietary licence, viewing only
  .gitignore                 Keeps rebuilt files out of the repo
  requirements.txt           One pinned dependency: requests
  src/
    etl.py                   Extract, validate, transform, load
    checks.py                20 data-quality checks
  sql/
    schema.sql               dim_city and fact_forecast
    analysis.sql             5 analysis questions
  data/
    raw/
      lahore_2026-11-06.json     Saved API response
      karachi_2026-11-06.json    Saved API response
      islamabad_2026-11-06.json  Saved API response
      peshawar_2026-11-06.json   Saved API response
      quetta_2026-11-06.json     Saved API response
      gilgit_2026-11-06.json     Saved API response
    weather.db               Built by every run, not uploaded
  outputs/
    summary.md               Headline of the latest run
```

Notes on the structure:

- `src/etl.py` is the whole pipeline. There is no package layout and no framework. A
  reader opens one file and sees the flow.
- `sql/schema.sql` is applied by the loader on every run. The schema in the
  repository is always the schema in the database.
- `data/raw/` is the audit trail and the replay input. File names carry the city and
  the run date, so runs never overwrite each other's raw data.
- `data/weather.db` exists locally after a run. `.gitignore` keeps it, Python
  bytecode, and local virtual environments out of the repository.
- `outputs/summary.md` is generated. I never edit it by hand. If it disagrees with
  the database, the checks fail.
- `LICENSE` is a proprietary licence. The repository is public for viewing only. The
  weather data itself is CC BY 4.0 from Open-Meteo, credited in the README and
  above.

That is the whole project: fetch live data, keep the raw response, validate before
writing, load into a written schema, and prove the load with checks that fail
loudly.
