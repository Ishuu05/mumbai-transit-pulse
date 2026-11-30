from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo
import json
import pandas as pd
from mmr_stations import STATIONS, CORRIDOR_SEQUENCES

LINE_OPERATIONS = {
    "Western Slow Local": {
        "category": "Local Train",
        "mode_code": "LOCAL_RAIL",
        "peak_headway": 4,
        "offpeak_headway": 8,
        "first_hr": 4,
        "last_hr": 24,
        "pf_up": "PF 1 / 2 (Slow)",
        "pf_down": "PF 1 / 2 (Slow)",
    },
    "Western Fast Local": {
        "category": "Local Train",
        "mode_code": "LOCAL_RAIL",
        "peak_headway": 7,
        "offpeak_headway": 12,
        "first_hr": 4,
        "last_hr": 24,
        "pf_up": "PF 3 / 4 (Fast)",
        "pf_down": "PF 3 / 4 (Fast)",
    },
    "Central Slow Local": {
        "category": "Local Train",
        "mode_code": "LOCAL_RAIL",
        "peak_headway": 6,
        "offpeak_headway": 10,
        "first_hr": 4,
        "last_hr": 24,
        "pf_up": "PF 1 / 2 (Slow)",
        "pf_down": "PF 2 / 3 (Slow)",
    },
    "Central Fast Local": {
        "category": "Local Train",
        "mode_code": "LOCAL_RAIL",
        "peak_headway": 8,
        "offpeak_headway": 14,
        "first_hr": 4,
        "last_hr": 24,
        "pf_up": "PF 4 / 5 (Fast)",
        "pf_down": "PF 4 / 5 (Fast)",
    },
    "Harbour Line": {
        "category": "Local Train",
        "mode_code": "LOCAL_RAIL",
        "peak_headway": 6,
        "offpeak_headway": 10,
        "first_hr": 4,
        "last_hr": 24,
        "pf_up": "PF 1 / 2 (Harbour)",
        "pf_down": "PF 1 / 2 (Harbour)",
    },
    "Trans-Harbour Line": {
        "category": "Local Train",
        "mode_code": "LOCAL_RAIL",
        "peak_headway": 10,
        "offpeak_headway": 15,
        "first_hr": 5,
        "last_hr": 23,
        "pf_up": "PF 1 (Trans-Harbour)",
        "pf_down": "PF 2 (Trans-Harbour)",
    },
    "Metro 1 (Versova–Ghatkopar)": {
        "category": "Metro",
        "mode_code": "METRO",
        "peak_headway": 4,
        "offpeak_headway": 8,
        "first_hr": 5,
        "last_hr": 23,
        "pf_up": "Platform 1",
        "pf_down": "Platform 2",
    },
    "Metro 2A (Andheri W–Dahisar)": {
        "category": "Metro",
        "mode_code": "METRO",
        "peak_headway": 6,
        "offpeak_headway": 10,
        "first_hr": 6,
        "last_hr": 23,
        "pf_up": "Platform 1",
        "pf_down": "Platform 2",
    },
    "Metro 7/9 (Gundavali–Dahisar/Kashigaon)": {
        "category": "Metro",
        "mode_code": "METRO",
        "peak_headway": 6,
        "offpeak_headway": 10,
        "first_hr": 6,
        "last_hr": 23,
        "pf_up": "Platform 1",
        "pf_down": "Platform 2",
    },
    "Metro 3 Aqua Line (Cuffe Parade–Aarey JVLR)": {
        "category": "Metro",
        "mode_code": "METRO",
        "peak_headway": 7,
        "offpeak_headway": 12,
        "first_hr": 6,
        "last_hr": 22,
        "pf_up": "Underground PF 1",
        "pf_down": "Underground PF 2",
    },
    "Monorail Line 1 (Chembur–Sant Gadge Maharaj Chowk)": {
        "category": "Monorail",
        "mode_code": "MONORAIL",
        "peak_headway": 15,
        "offpeak_headway": 20,
        "first_hr": 6,
        "last_hr": 22,
        "pf_up": "Monorail PF 1",
        "pf_down": "Monorail PF 1",
    },
}

BEST_BUS_ROUTES = {
    "A-1 (Colaba Depot – Chhatrapati Shivaji Maharaj Airport T2)": {
        "corridor": "South Mumbai – Western Express Highway – Airport T2",
        "headway_mins": 12,
        "stops": [
            "Colaba Depot",
            "Gateway of India",
            "Churchgate",
            "Marine Drive",
            "Haji Ali",
            "Worli Sea Face",
            "Bandra Bandstand",
            "Khar Station",
            "Santacruz",
            "CSMIA T2",
        ],
    },
    "C-305 (Worli Depot – Santacruz Depot)": {
        "corridor": "Worli – Lower Parel – Dadar – Mahim – Bandra – Santacruz",
        "headway_mins": 10,
        "stops": [
            "Worli Depot",
            "Phoenix Palladium (Lower Parel)",
            "Dadar TT",
            "Mahim",
            "Bandra Station",
            "Khar",
            "Santacruz Depot",
        ],
    },
    "332L (Anushakti Nagar – Andheri Station West)": {
        "corridor": "Anushakti Nagar – Trombay – Chembur – Kurla – Sakinaka – Andheri",
        "headway_mins": 14,
        "stops": [
            "Anushakti Nagar",
            "BARC",
            "Chembur",
            "Phoenix Marketcity (Kurla)",
            "Sakinaka Metro",
            "Marol",
            "Andheri Station West",
        ],
    },
    "123 (Backbay Depot – Juhu Bus Station)": {
        "corridor": "Nariman Point – Chowpatty – Pedder Road – Worli – Bandra – Juhu",
        "headway_mins": 12,
        "stops": [
            "Backbay Depot",
            "Nariman Point",
            "Haji Ali",
            "Worli Sea Face",
            "Bandra Reclamation",
            "Santacruz",
            "Juhu Bus Station",
        ],
    },
    "460Ltd (Kurla Station West – Gorai Depot)": {
        "corridor": "Kurla – Santacruz – Juhu – Andheri – Goregaon – Malad – Borivali",
        "headway_mins": 15,
        "stops": [
            "Kurla Station West",
            "Kalina",
            "Santacruz",
            "Juhu Tara",
            "Andheri West",
            "Goregaon",
            "Infinity Mall (Malad)",
            "Borivali Station West",
            "Gorai Depot",
        ],
    },
}


def load_teammate_dataset_summary(base_dir: str = ".") -> dict:
    root = Path(base_dir)
    candidates = {
        "suburban_rail_json": root / "public" / "data" / "suburban-rail.json",
        "best_bus_json": root / "public" / "data" / "best-bus.json",
        "metro_json": root / "public" / "data" / "metro.json",
        "monorail_json": root / "public" / "data" / "monorail.json",
        "walking_transfers_json": root / "public" / "data" / "walking-transfers.json",
        "platforms_csv": root / "Pravas" / "info" / "platforms.csv",
        "timetable_csv": root / "Pravas" / "info" / "timetable.csv",
        "bus_routes_csv": root / "Pravas" / "info" / "bus_routes.csv",
    }
    found = {}
    for key, path in candidates.items():
        if path.exists():
            try:
                if path.suffix == ".json":
                    data = json.loads(path.read_text(encoding="utf-8"))
                    count = len(data) if isinstance(data, (list, dict)) else 1
                    found[key] = f"{path.name} ({count} records)"
                elif path.suffix == ".csv":
                    df = pd.read_csv(path)
                    found[key] = f"{path.name} ({len(df)} rows)"
            except Exception:
                found[key] = f"{path.name} (present)"
    return found


def _lookup_platform_csv(base_dir: str, station_name: str, is_down_dir: bool, default_pf: str) -> str:
    pf_path = Path(base_dir) / "Pravas" / "info" / "platforms.csv"
    if not pf_path.exists():
        return default_pf
    try:
        df = pd.read_csv(pf_path)
        if df.empty or "station" not in df.columns:
            return default_pf
        matches = df[df["station"].astype(str).str.lower() == station_name.lower()]
        if matches.empty:
            return default_pf
        row = matches.iloc[0]
        col = "down_platform" if (is_down_dir and "down_platform" in df.columns) else ("up_platform" if "up_platform" in df.columns else None)
        if col and pd.notna(row.get(col)):
            return f"PF {row[col]}"
    except Exception:
        pass
    return default_pf


def get_dynamic_rail_metro_schedule(
    line_name: str,
    board_station: str,
    direction_terminal: str,
    delay_mins: float = 0.0,
    full_day: bool = False,
    now_ist: datetime | None = None,
    base_dir: str = ".",
) -> list[dict]:
    now = now_ist or datetime.now(ZoneInfo("Asia/Kolkata"))
    meta = LINE_OPERATIONS.get(line_name, LINE_OPERATIONS["Western Slow Local"])

    seq = []
    for cname, _, _, s_list in CORRIDOR_SEQUENCES:
        if cname == line_name:
            seq = s_list
            break
    if not seq:
        seq = list(STATIONS.keys())

    is_down_dir = direction_terminal == seq[-1]
    ordered_seq = seq if is_down_dir else list(reversed(seq))
    default_pf = meta["pf_down"] if is_down_dir else meta["pf_up"]
    platform = _lookup_platform_csv(base_dir, board_station, is_down_dir, default_pf)
    board_idx = ordered_seq.index(board_station) if board_station in ordered_seq else 0

    is_fast_line = "Fast" in line_name

    if "Western" in line_name:
        if is_down_dir:
            origins = (
                ["Churchgate", "Dadar", "Bandra", "Mumbai Central"]
                if is_fast_line
                else ["Churchgate", "Bandra", "Andheri", "Borivali", "Dadar"]
            )
            dests = (
                ["Virar", "Borivali", "Bhayandar", "Vasai Road"]
                if is_fast_line
                else ["Virar", "Borivali", "Bhayandar", "Andheri", "Vasai Road"]
            )
        else:
            origins = (
                ["Virar", "Borivali", "Bhayandar", "Vasai Road"]
                if is_fast_line
                else ["Virar", "Borivali", "Bhayandar", "Andheri", "Borivali"]
            )
            dests = (
                ["Churchgate", "Dadar", "Bandra", "Churchgate"]
                if is_fast_line
                else ["Churchgate", "Dadar", "Bandra", "Mumbai Central", "Churchgate"]
            )
    elif "Central" in line_name:
        if is_down_dir:
            origins = ["CSMT", "Dadar"] if is_fast_line else ["CSMT", "Dadar", "Kurla", "Thane"]
            dests = (
                ["Kalyan Junction", "Thane", "Dombivli", "Badlapur", "Kasara"]
                if is_fast_line
                else ["Kalyan Junction", "Thane", "Dombivli", "Kalyan Junction", "Thane"]
            )
        else:
            origins = (
                ["Kalyan Junction", "Thane", "Dombivli", "Badlapur", "Kasara"]
                if is_fast_line
                else ["Kalyan Junction", "Thane", "Dombivli", "Kalyan Junction", "Thane"]
            )
            dests = ["CSMT", "Dadar"] if is_fast_line else ["CSMT", "Dadar", "Kurla", "CSMT", "Dadar"]
    elif "Harbour" in line_name:
        if is_down_dir:
            origins = ["CSMT", "Vadala Road"]
            dests = ["Panvel", "Vashi", "Nerul", "CBD Belapur", "Goregaon"]
        else:
            origins = ["Panvel", "Vashi", "Nerul", "CBD Belapur", "Goregaon"]
            dests = ["CSMT", "Vadala Road"]
    elif "Metro 1" in line_name:
        origins = ["Versova"] if is_down_dir else ["Ghatkopar"]
        dests = ["Ghatkopar"] if is_down_dir else ["Versova"]
    elif "Metro 2A" in line_name:
        origins = ["D N Nagar (Andheri West)"] if is_down_dir else ["Dahisar East"]
        dests = ["Dahisar East"] if is_down_dir else ["D N Nagar (Andheri West)"]
    elif "Metro 7/9" in line_name:
        origins = ["Western Express Highway (Gundavali)"] if is_down_dir else ["Kashigaon"]
        dests = (
            ["Kashigaon", "Dahisar East"]
            if is_down_dir
            else ["Western Express Highway (Gundavali)", "Dahisar East"]
        )
    elif "Metro 3" in line_name:
        origins = ["Cuffe Parade"] if is_down_dir else ["Aarey JVLR"]
        dests = ["Aarey JVLR", "BKC"] if is_down_dir else ["Cuffe Parade", "BKC"]
    elif "Monorail" in line_name:
        origins = ["Sant Gadge Maharaj Chowk (Monorail)"] if is_down_dir else ["Chembur (Monorail)"]
        dests = (
            ["Chembur (Monorail)", "Wadala Depot"]
            if is_down_dir
            else ["Sant Gadge Maharaj Chowk (Monorail)", "Wadala Depot"]
        )
    else:
        origins = [ordered_seq[0]]
        dests = [direction_terminal]

    day_start = now.replace(hour=meta["first_hr"], minute=15, second=0, microsecond=0)
    day_end = now.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(
        hours=meta["last_hr"], minutes=50
    )

    late_int = int(round(delay_mins))
    base_offpeak = meta["offpeak_headway"] + (2 if meta.get("mode_code") == "LOCAL_RAIL" else 0)
    st_offset = (board_idx * 2 + sum(ord(c) for c in line_name)) % max(4, base_offpeak)
    curr_dt = day_start + timedelta(minutes=st_offset)

    all_rows = []
    idx = 0
    while curr_dt <= day_end:
        hr = curr_dt.hour
        is_peak = (curr_dt.weekday() < 5) and ((8 <= hr <= 11) or (17 <= hr <= 21))
        step_headway = meta["peak_headway"] if is_peak else base_offpeak

        expected_dt = curr_dt + timedelta(minutes=late_int)
        diff_mins = int((expected_dt - now).total_seconds() // 60)
        is_upcoming_highlight = 0 <= diff_mins <= 35

        orig_st = origins[idx % len(origins)]
        dest_st = dests[(idx + 1) % len(dests)]
        if (
            orig_st in ordered_seq
            and dest_st in ordered_seq
            and ordered_seq.index(orig_st) >= ordered_seq.index(dest_st)
        ):
            orig_st = ordered_seq[max(0, min(board_idx, len(ordered_seq) - 2))]
            dest_st = direction_terminal

        if diff_mins < 0:
            arrives_txt = "Departed"
            live_loc = "Passed station"
        elif diff_mins <= 1:
            arrives_txt = "Arriving now"
            live_loc = f"Arriving at {board_station} PF"
        elif diff_mins <= 45:
            arrives_txt = f"In {diff_mins} min"
            avg_min_per_stop = 2.5 if is_fast_line else 2.2
            est_stops_back = max(1, int(round(diff_mins / avg_min_per_stop)))
            if board_idx == 0:
                live_loc = f"Queued / departing {orig_st}"
            elif est_stops_back <= board_idx:
                upstream_st = ordered_seq[board_idx - est_stops_back]
                live_loc = (
                    f"Near {upstream_st} ({est_stops_back} stop{'s' if est_stops_back > 1 else ''} away)"
                )
            else:
                live_loc = f"Approaching via {orig_st} corridor"
        else:
            arrives_txt = f"In {diff_mins // 60}h {diff_mins % 60}m"
            live_loc = f"Scheduled from {orig_st}"

        status_txt = f"Late by {late_int} min" if late_int >= 1 else "On Time"

        all_rows.append({
            "is_current": is_upcoming_highlight,
            "Scheduled": curr_dt.strftime("%I:%M %p"),
            "Expected": expected_dt.strftime("%I:%M %p"),
            "Arrives In": arrives_txt,
            "Train / Service": f"{orig_st} → {dest_st}",
            "Live Location": live_loc,
            "Platform": platform,
            "Status": status_txt,
        })

        curr_dt += timedelta(minutes=step_headway)
        idx += 1

    if full_day:
        return all_rows

    upcoming = [r for r in all_rows if r["Arrives In"] != "Departed"]
    return upcoming[:7] if upcoming else all_rows[-7:]


def get_dynamic_best_bus_schedule(
    route_name: str,
    board_stop: str,
    direction_end: str,
    delay_mins: float = 0.0,
    full_day: bool = False,
    now_ist: datetime | None = None,
) -> list[dict]:
    now = now_ist or datetime.now(ZoneInfo("Asia/Kolkata"))
    route_info = BEST_BUS_ROUTES.get(route_name, next(iter(BEST_BUS_ROUTES.values())))
    stops = route_info["stops"]
    is_reverse = direction_end == stops[0]
    ordered_stops = list(reversed(stops)) if is_reverse else stops
    stop_idx = ordered_stops.index(board_stop) if board_stop in ordered_stops else 0

    headway = route_info.get("headway_mins", 12)
    late_int = int(round(delay_mins))

    day_start = now.replace(hour=5, minute=30, second=0, microsecond=0)
    day_end = now.replace(hour=23, minute=30, second=0, microsecond=0)
    curr_dt = day_start + timedelta(minutes=(stop_idx * 3) % headway)

    rows = []
    while curr_dt <= day_end:
        expected_dt = curr_dt + timedelta(minutes=late_int)
        diff_mins = int((expected_dt - now).total_seconds() // 60)
        is_upcoming = 0 <= diff_mins <= 35

        if diff_mins < 0:
            arrives_txt = "Departed"
            loc_txt = "Passed stop"
        elif diff_mins <= 1:
            arrives_txt = "Arriving now"
            loc_txt = f"At {board_stop}"
        elif diff_mins <= 45:
            arrives_txt = f"In {diff_mins} min"
            prev_stop = ordered_stops[max(0, stop_idx - 1)]
            loc_txt = f"Via {prev_stop} (traffic ~{late_int}m)" if late_int > 0 else f"Via {prev_stop}"
        else:
            arrives_txt = f"In {diff_mins // 60}h {diff_mins % 60}m"
            loc_txt = f"From {ordered_stops[0]}"

        rows.append({
            "is_current": is_upcoming,
            "Scheduled": curr_dt.strftime("%I:%M %p"),
            "Expected": expected_dt.strftime("%I:%M %p"),
            "Arrives In": arrives_txt,
            "Bus / Corridor": f"{ordered_stops[0]} → {ordered_stops[-1]}",
            "Live Location": loc_txt,
            "Stop": board_stop,
            "Status": f"Traffic +{late_int}m" if late_int >= 1 else "On Time",
        })
        curr_dt += timedelta(minutes=headway)

    if full_day:
        return rows

    upcoming = [r for r in rows if r["Arrives In"] != "Departed"]
    return upcoming[:7] if upcoming else rows[-7:]


def get_coach_crowd_guidance(crowd_ratio: float) -> list[dict]:
    pct = int(min(99, max(15, round(crowd_ratio * 100))))
    level = "High" if pct >= 72 else ("Medium" if pct >= 48 else "Low")
    return [
        {
            "Coach Position": "Coach 1–3 (Front General)",
            "Estimated Load": f"{min(99, pct + 6)}% ({level})",
            "Boarding Tip": "Closest to main FOB exits at major termini; expect tighter entry.",
        },
        {
            "Coach Position": "Coach 4–8 (Mid Train)",
            "Estimated Load": f"{pct}% ({level})",
            "Boarding Tip": "Balanced crowding; fastest alighting near central platform stairs.",
        },
        {
            "Coach Position": "Coach 9–11 (Rear General)",
            "Estimated Load": f"{max(15, pct - 8)}%",
            "Boarding Tip": "Usually slightly more breathing room during peak hours.",
        },
        {
            "Coach Position": "Ladies / Reserved Coach",
            "Estimated Load": f"{max(15, pct - 4)}%",
            "Boarding Tip": "Dedicated ladies coaches and first-class coaches per railway rules.",
        },
    ]