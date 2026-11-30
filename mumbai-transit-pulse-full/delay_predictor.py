import os
import joblib
import h3
import numpy as np
import pandas as pd
import lightgbm as lgb
from mmr_stations import STATIONS

MODEL_FILE = "transit_delay_lgbm.joblib"
LIVE_LOG_FILE = "live_trip_observations.csv"

def build_and_train_model(extra_df: pd.DataFrame | None = None):
    rng = np.random.default_rng(42)
    station_names = list(STATIONS.keys())
    modes = ["LOCAL_RAIL", "ELEVATED_METRO", "UNDERGROUND_METRO", "BEST_BUS", "INTERCHANGE_WALK"]

    rows = []
    for _ in range(15000):
        st = rng.choice(station_names)
        mode = rng.choice(modes)
        hour = int(rng.integers(5, 24))
        rainfall_mm = float(np.round(rng.exponential(10.0) if rng.random() < 0.4 else 0.0, 1))
        high_tide = int(rng.choice([0, 1], p=[0.75, 0.25]))
        crowd_index = float(np.clip(rng.normal(0.85 if (8 <= hour <= 11 or 18 <= hour <= 21) else 0.35, 0.14), 0.1, 1.0))

        lat, lon = STATIONS[st]["lat"], STATIONS[st]["lon"]
        h3_cell = h3.latlng_to_cell(lat, lon, 8)

        if mode == "LOCAL_RAIL":
            weather_delay = 0.42 * rainfall_mm * (1.5 if high_tide else 1.0)
        elif mode == "BEST_BUS":
            weather_delay = 0.48 * rainfall_mm
        elif mode == "INTERCHANGE_WALK":
            weather_delay = 0.10 * rainfall_mm
        else:
            weather_delay = 0.02 * rainfall_mm

        crowd_delay = 9.5 * crowd_index if mode in ["LOCAL_RAIL", "BEST_BUS"] else 2.5 * crowd_index
        delay_mins = max(0.0, round(0.4 + weather_delay + crowd_delay + rng.normal(0, 0.9), 1))

        rows.append({
            "h3_cell": h3_cell,
            "mode": mode,
            "hour": hour,
            "rainfall_mm": rainfall_mm,
            "high_tide": high_tide,
            "crowd_index": round(crowd_index, 2),
            "delay_mins": delay_mins,
        })

    df = pd.DataFrame(rows)
    if extra_df is not None and not extra_df.empty:
        df = pd.concat([df, extra_df], ignore_index=True)

    features = ["h3_cell", "mode", "hour", "rainfall_mm", "high_tide", "crowd_index"]
    for c in ["h3_cell", "mode"]:
        df[c] = df[c].astype("category")

    model = lgb.LGBMRegressor(n_estimators=200, learning_rate=0.05, max_depth=6, random_state=42, verbose=-1)
    model.fit(df[features], df["delay_mins"])

    bundle = {
        "model": model,
        "features": features,
        "h3_cats": df["h3_cell"].cat.categories.tolist(),
        "mode_cats": df["mode"].cat.categories.tolist(),
    }
    joblib.dump(bundle, MODEL_FILE)
    return bundle

def log_real_observation_and_retrain(station: str, mode: str, hour: int, rainfall_mm: float, high_tide: int, crowd_index: float, observed_delay: float):
    info = STATIONS.get(station, STATIONS["Andheri"])
    h3_cell = h3.latlng_to_cell(info["lat"], info["lon"], 8)
    new_row = pd.DataFrame([{
        "h3_cell": h3_cell,
        "mode": mode,
        "hour": hour,
        "rainfall_mm": rainfall_mm,
        "high_tide": high_tide,
        "crowd_index": crowd_index,
        "delay_mins": observed_delay,
    }])
    if os.path.exists(LIVE_LOG_FILE):
        existing = pd.read_csv(LIVE_LOG_FILE)
        combined = pd.concat([existing, new_row], ignore_index=True)
    else:
        combined = new_row
    combined.to_csv(LIVE_LOG_FILE, index=False)
    return build_and_train_model(extra_df=combined)

def predict_leg_delay(bundle: dict, station: str, mode: str, hour: int, rainfall_mm: float, high_tide: int, crowd_index: float):
    info = STATIONS[station]
    h3_cell = h3.latlng_to_cell(info["lat"], info["lon"], 8)
    features = bundle["features"]

    X = pd.DataFrame([{
        "h3_cell": h3_cell,
        "mode": mode,
        "hour": hour,
        "rainfall_mm": rainfall_mm,
        "high_tide": high_tide,
        "crowd_index": crowd_index,
    }])
    X["h3_cell"] = pd.Categorical(X["h3_cell"], categories=bundle["h3_cats"])
    X["mode"] = pd.Categorical(X["mode"], categories=bundle["mode_cats"])

    pred = max(0.0, float(bundle["model"].predict(X[features])[0]))
    return round(pred, 1), {}