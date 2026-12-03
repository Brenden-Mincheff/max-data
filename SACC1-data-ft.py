import csv
import requests
from datetime import datetime, timedelta, timezone

GAUGE_ID = "SACC1"
URL = f"https://api.water.noaa.gov/nwps/v1/gauges/{GAUGE_ID}/stageflow"

# These columns stay in this exact order for MAX.
OFFSETS_HOURS = [
    -24, -18, -12, -6, 0, 6, 12, 18, 24, 30, 36,
    42, 48, 54, 60, 66, 72, 78, 84, 92, 96
]

# A target can match a data point within 2 hours.
TOLERANCE_HOURS = 2


def parse_utc(value):
    return datetime.fromisoformat(
        value.replace("Z", "+00:00")
    ).astimezone(timezone.utc)


def get_stage_points(series):
    """Return (valid time, stage in feet) pairs from one NWPS series."""
    points = []

    for item in series.get("data", []):
        stage = item.get("primary")
        valid_time = item.get("validTime")

        # Ignore missing/sentinel values.
        if stage is None or stage == -999 or not valid_time:
            continue

        points.append((parse_utc(valid_time), float(stage)))

    return sorted(points, key=lambda point: point[0])


def closest_stage(points, target, tolerance):
    if not points:
        return ""

    point_time, stage = min(
        points,
        key=lambda point: abs((point[0] - target).total_seconds())
    )

    if abs((point_time - target).total_seconds()) > tolerance.total_seconds():
        return ""

    return stage


# Request data from NWPS.
response = requests.get(
    URL,
    headers={"accept": "application/json"},
    timeout=30
)
response.raise_for_status()
data = response.json()

observed = data.get("observed", {})
forecast = data.get("forecast", {})

observed_points = get_stage_points(observed)
forecast_points = get_stage_points(forecast)

if not observed_points:
    raise ValueError("The response did not contain observed stage points.")

if not forecast_points:
    raise ValueError(
        "The response did not contain forecast stage points. "
        "Check that the JSON includes a 'forecast' section."
    )

# Use one reference time for all targets.
now = datetime.now(timezone.utc)
tolerance = timedelta(hours=TOLERANCE_HOURS)

values = []

for offset in OFFSETS_HOURS:
    target = now + timedelta(hours=offset)

    if offset <= 0:
        # Past and current slots come from observations.
        stage = closest_stage(observed_points, target, tolerance)
    else:
        # Future slots come from the forecast.
        stage = closest_stage(forecast_points, target, tolerance)

    values.append("" if stage == "" else f"{stage:.2f}")

# Fixed CSV filename: this is the file Excel will fetch.
filename = "SACC1_stage.csv"

with open(filename, "w", newline="", encoding="utf-8") as csv_file:
    writer = csv.writer(csv_file)
    writer.writerow([f"{offset:+d}h" for offset in OFFSETS_HOURS])
    writer.writerow(values)

print("CSV created:", filename)
print("Stage units:", observed.get("primaryUnits", "units not supplied"))
