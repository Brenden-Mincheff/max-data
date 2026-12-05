import csv
import requests
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

PACIFIC = ZoneInfo("America/Los_Angeles")

GAUGE_ID = "SACC1"
BASE_URL = f"https://api.water.noaa.gov/nwps/v1/gauges/{GAUGE_ID}"
TIMEOUT = 30

# TEST MODE TOGGLE LINE 200

# Fields listed in the requested CSV format.
headers = [
    "LocationID",
    "LocationName",
    "Latitude",
    "Longitude",
    "Action Stage Level",
    "Minor Flood Stage Level",
    "Moderate Flood Level",
    "Major Flood Level",
    "OBS Time",
    "OBS Stage Code",
    "OBS STAGE VALUE",
    "OBS Stage Description",
    "OBS FLOW VALUE",
    "Crest Time",
    "Crest Stage Code",
    "Crest Stage Description",
    "Crest FLOW VALUE",
    "Fcst Crest RELATIVE TO Stage VALUE",
]

# Add 16 forecast groups at +6-hour intervals through +96 hours.
for offset in range(6, 97, 6):
    headers.extend([
    f"Fcst +{offset}h VALID TIME",
    f"Fcst +{offset}h STAGE VALUE",
    f"Fcst +{offset}h FLOW VALUE",
    f"Fcst +{offset}h TREND VALUE",
    f"Fcst +{offset}h TREND CODE",
])


def get_json(url):
    response = requests.get(
        url,
        headers={"Accept": "application/json"},
        timeout=TIMEOUT,
    )
    response.raise_for_status()
    return response.json()


def parse_time(value):
    """Parse an ISO timestamp and return a timezone-aware UTC datetime."""
    if not value:
        return None
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def csv_time(value):
    """Format an API timestamp as abbreviated weekday and Pacific local time."""
    dt = parse_time(value) if isinstance(value, str) else value
    if not dt:
        return ""

    local_dt = dt.astimezone(PACIFIC)
    time_text = local_dt.strftime("%I:%M %p").lstrip("0")
    return f"{local_dt.strftime('%a')} {time_text}"


def usable_number(value):
    """Turn missing/sentinel numeric values into an empty CSV cell."""
    if value is None:
        return ""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return ""
    if number in (-999, -9999):
        return ""
    return number


def stage_code_and_description(stage, flood_categories):
    """Derive a stage category from the gauge's flood thresholds."""
    if stage is None:
        return "", ""

    thresholds = {}
    for key in ("action", "minor", "moderate", "major"):
        item = flood_categories.get(key, {})
        thresholds[key] = item.get("stage")

    # Use the highest threshold met.
    for key, code, description in (
        ("major", "MAJOR", "Major flooding"),
        ("moderate", "MODERATE", "Moderate flooding"),
        ("minor", "MINOR", "Minor flooding"),
        ("action", "ACTION", "Action stage"),
    ):
        threshold = thresholds.get(key)
        if threshold is not None and stage >= threshold:
            return code, description

    return "NO_FLOODING", "No flooding"


def normalize_series(payload):
    """Accept either a direct {data:[...]} response or a nested response."""
    if isinstance(payload, dict):
        data = payload.get("data")
        if isinstance(data, list):
            return data

        # Some stageflow responses nest the time series under observed/forecast.
        for key in ("observed", "forecast"):
            nested = payload.get(key)
            if isinstance(nested, dict) and isinstance(nested.get("data"), list):
                return nested["data"]

    return []


def fetch_series(url):
    try:
        return normalize_series(get_json(url))
    except requests.RequestException as exc:
        print(f"Note: could not retrieve {url}: {exc}")
        return []


# Fetch gauge metadata and the observed/forecast series.
metadata = get_json(BASE_URL)
stageflow = fetch_series(f"{BASE_URL}/stageflow")
observed_series = fetch_series(f"{BASE_URL}/stageflow/observed")
forecast_series = fetch_series(f"{BASE_URL}/stageflow/forecast")

# The combined stageflow endpoint may contain both series; use it as a fallback.
if not observed_series:
    observed_series = stageflow
if not forecast_series:
    forecast_series = stageflow

# Keep only records with valid times and sort chronologically.
def prepare_records(records):
    output = []
    for item in records:
        if not isinstance(item, dict) or not item.get("validTime"):
            continue
        dt = parse_time(item["validTime"])
        if dt is not None:
            output.append((dt, item))
    return sorted(output, key=lambda pair: pair[0])


observed_records = prepare_records(observed_series)
forecast_records = prepare_records(forecast_series)

# Use the newest observed record, falling back to metadata status if needed.
if observed_records:
    obs_dt, obs_item = observed_records[-1]
    obs_stage = usable_number(obs_item.get("primary"))
    obs_flow = usable_number(obs_item.get("secondary"))
    obs_time = obs_dt
else:
    obs_status = metadata.get("status", {}).get("observed", {})
    obs_dt = parse_time(obs_status.get("validTime"))
    obs_stage = usable_number(obs_status.get("primary"))
    obs_flow = usable_number(obs_status.get("secondary"))
    obs_time = obs_dt

if obs_time is None:
    raise RuntimeError("No observed timestamp was found in the API responses.")

flood_categories = metadata.get("flood", {}).get("categories", {})
obs_code, obs_description = stage_code_and_description(
    obs_stage, flood_categories
)

# Map forecast records by exact UTC timestamp. Requested target times are
# measured from the newest observed timestamp.
forecast_by_time = {
    dt: item for dt, item in forecast_records
}

row = {
    "LocationID": metadata.get("lid", GAUGE_ID),
    "LocationName": metadata.get("name", ""),
    "Latitude": metadata.get("latitude", ""),
    "Longitude": metadata.get("longitude", ""),
    "Action Stage Level": flood_categories.get("action", {}).get("stage", ""),
    "Minor Flood Stage Level": flood_categories.get("minor", {}).get("stage", ""),
    "Moderate Flood Level": flood_categories.get("moderate", {}).get("stage", ""),
    "Major Flood Level": flood_categories.get("major", {}).get("stage", ""),
    "OBS Time": csv_time(obs_time),
    "OBS Stage Code": obs_code,
    "OBS Stage Description": obs_description,
    "OBS FLOW VALUE": obs_flow,
    "OBS STAGE VALUE": obs_stage,
   
}

# TEST MODE TOGGLE HERE
TEST_MODE = True

# Example test values: replace with the stages/flows you want to display.
forecast_overrides = {
    6:  {"stage": 7.0, "flow": 3400},
    12: {"stage": 11.1, "flow": 3800},
    18: {"stage": 17.8, "flow": 3650},
    24: {"stage": 23.5, "flow": 3650},
    30: {"stage": 35.4, "flow": 3650},
    36: {"stage": 36.4, "flow": 3650},
    42: {"stage": 50.1, "flow": 3650},
    48: {"stage": 5.0, "flow": 3650},
}

if TEST_MODE:
    for offset, values in forecast_overrides.items():
        target_time = obs_time + timedelta(hours=offset)
        forecast_by_time[target_time] = {
            "validTime": csv_time(target_time),
            "primary": values.get("stage"),
            "secondary": values.get("flow"),
        }
# Find the forecast crest from available forecast stages.
forecast_with_stages = []
for dt, item in forecast_by_time.items():
    stage = usable_number(item.get("primary"))
    if stage != "":
        forecast_with_stages.append((dt, item, stage))

if forecast_with_stages:
    crest_dt, crest_item, crest_stage = max(
        forecast_with_stages, key=lambda entry: entry[2]
    )
    crest_flow = usable_number(crest_item.get("secondary"))
    crest_code, crest_description = stage_code_and_description(
        crest_stage, flood_categories
    )
    row["Crest Time"] = csv_time(crest_dt)
    row["Crest Stage Code"] = crest_code
    row["Crest Stage Description"] = crest_description
    row["Crest FLOW VALUE"] = crest_flow
    row["Fcst Crest RELATIVE TO Stage VALUE"] = (
        round(crest_stage - obs_stage, 3) if obs_stage != "" else ""
    )
else:
    row["Crest Time"] = ""
    row["Crest Stage Code"] = ""
    row["Crest Stage Description"] = ""
    row["Crest FLOW VALUE"] = ""
    row["Fcst Crest RELATIVE TO Stage VALUE"] = ""

# Populate the 16 forecast groups. Trend is the change in stage from the
# preceding 6-hour target; the first trend compares against observed stage.
previous_stage = obs_stage if obs_stage != "" else None

for offset in range(6, 97, 6):
    target_time = obs_time + timedelta(hours=offset)
    item = forecast_by_time.get(target_time)

    if item is None:
        valid_time = ""
        stage_value = ""
        flow_value = ""
        current_stage = None
    else:
        valid_time = csv_time(target_time)
        stage_value = usable_number(item.get("primary"))
        flow_value = usable_number(item.get("secondary"))
        current_stage = stage_value if stage_value != "" else None

    if current_stage is None or previous_stage is None:
        trend_value = ""
        trend_code = ""
    else:
        change = round(current_stage - previous_stage, 3)
        trend_value = change
        if change > 0:
            trend_code = "RISING"
        elif change < 0:
            trend_code = "FALLING"
        else:
            trend_code = "STEADY"

    row[f"Fcst +{offset}h VALID TIME"] = valid_time
    row[f"Fcst +{offset}h STAGE VALUE"] = stage_value
    row[f"Fcst +{offset}h FLOW VALUE"] = flow_value
    row[f"Fcst +{offset}h TREND VALUE"] = trend_value
    row[f"Fcst +{offset}h TREND CODE"] = trend_code

    if current_stage is not None:
        previous_stage = current_stage

# Create a timestamped CSV in UTC, then trigger the Colab browser download.
filename_timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S_UTC")
filename = f"{GAUGE_ID}_river_gauge_{filename_timestamp}.csv"

with open(filename, "w", newline="", encoding="utf-8") as csvfile:
    writer = csv.DictWriter(csvfile, fieldnames=headers, extrasaction="ignore")
    writer.writeheader()
    writer.writerow(row)

import os
import shutil
from datetime import datetime, timezone

os.makedirs("public", exist_ok=True)

filename_timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S_UTC")
filename = f"CNRFC_data_{filename_timestamp}.csv"

timestamped_path = os.path.join("public", filename)
with open(timestamped_path, "w", newline="", encoding="utf-8") as csvfile:
    writer = csv.DictWriter(csvfile, fieldnames=headers, extrasaction="ignore")
    writer.writeheader()
    writer.writerow(row)

latest_path = os.path.join("public", "CNRFC_data_latest.csv")
shutil.copyfile(timestamped_path, latest_path)

print(f"Created {timestamped_path}")
print(f"Created {latest_path}")
