"""Download hourly NYC weather for the analysis period (free Open-Meteo archive, no API key).

Saves data/reference/weather_hourly.csv with one row per local NYC hour:
    hour, temp_f, precip_in, rain_in, snow_in, wind_mph

Times are NYC local time to match the taxi timestamps. Around daylight saving
time the API returns a missing 2 AM hour in March and a repeated 1 AM hour in
November; repeated hours are averaged so each hour appears once.

Run from the repo root:
    python scripts/download_weather.py
    python scripts/download_weather.py --start 2024-01-01 --end 2024-12-31
"""
import argparse
import os
from pathlib import Path

import pandas as pd
import requests
from dotenv import load_dotenv

load_dotenv()
ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / os.environ.get("DATA_DIR", "data") / "reference" / "weather_hourly.csv"

URL = "https://archive-api.open-meteo.com/v1/archive"
CENTRAL_PARK = {"latitude": 40.7812, "longitude": -73.9665}
FIELDS = {
    "temperature_2m": "temp_f",
    "precipitation": "precip_in",
    "rain": "rain_in",
    "snowfall": "snow_in",
    "wind_speed_10m": "wind_mph",
}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", default="2024-01-01")
    ap.add_argument("--end", default="2024-12-31")
    args = ap.parse_args()

    params = {
        **CENTRAL_PARK,
        "start_date": args.start,
        "end_date": args.end,
        "hourly": ",".join(FIELDS),
        "timezone": "America/New_York",
        "temperature_unit": "fahrenheit",
        "precipitation_unit": "inch",
        "wind_speed_unit": "mph",
    }
    resp = requests.get(URL, params=params, timeout=60)
    resp.raise_for_status()
    hourly = resp.json()["hourly"]

    df = pd.DataFrame(hourly).rename(columns={"time": "hour", **FIELDS})
    df["hour"] = pd.to_datetime(df["hour"])
    before = len(df)
    df = df.groupby("hour", as_index=False).mean()  # merge the repeated fall-back hour

    OUT.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(OUT, index=False)
    print(f"[OK] {len(df):,} hourly rows ({before - len(df)} repeated DST hours merged) -> {OUT.relative_to(ROOT)}")
    print(f"     {df['hour'].min()} to {df['hour'].max()}")
    print(f"     temp {df['temp_f'].min():.0f}F to {df['temp_f'].max():.0f}F, "
          f"{(df['precip_in'] > 0).mean():.1%} of hours with precipitation, "
          f"{df['snow_in'].sum():.1f} in of snow total")


if __name__ == "__main__":
    main()
