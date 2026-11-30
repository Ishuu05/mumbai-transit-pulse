from datetime import datetime
from zoneinfo import ZoneInfo
import inspect
import os
import re
import math
import heapq
import requests
import joblib
import folium
import pandas as pd
import streamlit as st
from streamlit_folium import st_folium
from streamlit_geolocation import streamlit_geolocation

from mmr_stations import STATIONS, CORRIDOR_SEQUENCES
import routing_engine as rt_eng
from schedules_engine import (
    LINE_OPERATIONS,
    BEST_BUS_ROUTES,
    get_dynamic_rail_metro_schedule,
    get_dynamic_best_bus_schedule,
    get_coach_crowd_guidance,
)

try:
    from schedules_engine import load_teammate_dataset_summary
except ImportError:
    def load_teammate_dataset_summary(base_dir: str = ".") -> dict:
        return {}

from ticketing_engine import (
    calculate_monthly_pass_price,
    create_ticket_booking,
    load_bookings,
    generate_qr_bytes,
)
from delay_predictor import MODEL_FILE, build_and_train_model, predict_leg_delay
from live_feeds import fetch_live_mumbai_weather, fetch_live_mumbai_news

st.set_page_config(page_title="Pravas — Mumbai Journey Planner & MaaS", layout="wide")

st.markdown("""
<style>
    :root {
        --bg: #9a9a9a;
        --teal: #4fc1c6;
        --teal2: #2aa7b5;
        --dark: #1d6f84;
        --purple: #8d86c9;
        --screen: #e9eef0;
        --ink: #1b2a30;
    }

    html, body, [class*="css"] {
        font-family: "Segoe UI", system-ui, -apple-system, Arial, sans-serif;
        color: var(--ink);
    }

    .stApp {
        background-color: var(--screen);
    }

    .block-container {
        padding-top: 1.1rem;
        padding-bottom: 3.4rem;
        max-width: 1180px;
    }

    #MainMenu, footer, header { visibility: hidden; }

    [data-testid="stSidebar"] {
        background-color: #f6f8f9;
        border-right: 1px solid #d4dfe3;
    }

    .stTabs [data-baseweb="tab-list"] {
        gap: 6px;
        background: #f6f8f9;
        padding: 6px;
        border-radius: 14px;
        border: 1px solid #d4dfe3;
        margin-bottom: 16px;
    }
    .stTabs [data-baseweb="tab"] {
        border-radius: 10px;
        padding: 7px 14px;
        font-weight: 600;
        font-size: 0.86rem;
        color: var(--dark);
    }
    .stTabs [aria-selected="true"] {
        background: var(--teal2) !important;
        color: #ffffff !important;
    }

    div.stButton > button[kind="primary"] {
        background: var(--teal2);
        color: #ffffff;
        border: none;
        border-radius: 12px;
        padding: 0.56rem 1.2rem;
        font-weight: 600;
    }
    div.stButton > button[kind="primary"]:hover {
        background: var(--dark);
    }
    div.stButton > button[kind="secondary"] {
        background: #f6f8f9;
        color: var(--dark);
        border: 1px solid var(--teal2);
        border-radius: 12px;
        font-weight: 600;
    }

    .kit-card {
        background: #f6f8f9;
        border: 1px solid #d4dfe3;
        border-bottom: 3px solid var(--teal2);
        border-radius: 14px;
        padding: 15px 18px;
        margin-bottom: 8px;
    }
    .kit-card-active {
        border: 2px solid var(--dark);
        border-bottom: 3px solid var(--purple);
        background: #ffffff;
    }

    .kit-leg {
        display: flex;
        align-items: flex-start;
        gap: 14px;
        background: #f6f8f9;
        border: 1px solid #d4dfe3;
        border-radius: 14px;
        padding: 14px 16px;
        margin-bottom: 10px;
    }
    .kit-badge {
        min-width: 34px;
        height: 34px;
        border-radius: 9px;
        background: linear-gradient(135deg, var(--teal2), var(--dark));
        display: flex;
        align-items: center;
        justify-content: center;
        font-weight: 700;
        font-size: 0.85rem;
        color: #ffffff;
    }

    .crowd-pill-low { background:#dcfce7; color:#15803d; padding:2px 9px; border-radius:999px; font-size:0.74rem; font-weight:600; }
    .crowd-pill-med { background:#fef3c7; color:#b45309; padding:2px 9px; border-radius:999px; font-size:0.74rem; font-weight:600; }
    .crowd-pill-high { background:#fee2e2; color:#b91c1c; padding:2px 9px; border-radius:999px; font-size:0.74rem; font-weight:600; }

    .news-item {
        padding: 14px 16px;
        border: 1px solid #d4dfe3;
        border-bottom: 2px solid var(--teal2);
        border-radius: 12px;
        margin-bottom: 10px;
        background: #f6f8f9;
    }
    .line-tag {
        background: #dff2f3;
        color: var(--dark);
        padding: 2px 10px;
        border-radius: 999px;
        font-size: 0.74rem;
        font-weight: 600;
    }
    .live-gps-pill {
        display: inline-block;
        background: #f6f8f9;
        color: var(--dark);
        border: 1px solid var(--teal2);
        padding: 4px 12px;
        border-radius: 999px;
        font-size: 0.8rem;
        font-weight: 600;
    }

    .pravas-waves-footer {
        width: 100%;
        height: 86px;
        margin-top: 24px;
        overflow: hidden;
    }
</style>
""", unsafe_allow_html=True)


def _km(lat1, lon1, lat2, lon2):
    if hasattr(rt_eng, "haversine_km"):
        return rt_eng.haversine_km(lat1, lon1, lat2, lon2)
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = math.radians(lat2 - lat1), math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def _leg_fare(mode: str, dist_km: float, rail_class: str = "Second") -> int:
    d = max(0.0, float(dist_km or 0.0))
    m_up = str(mode or "").upper()
    if "WALK" in m_up or d <= 0.15:
        return 0
    if "LOCAL" in m_up or "RAIL" in m_up or "TRAIN" in m_up:
        if d <= 10:
            sec = 5
        elif d <= 22:
            sec = 10
        elif d <= 52:
            sec = 15
        elif d <= 75:
            sec = 20
        elif d <= 100:
            sec = 25
        else:
            sec = 30
        return sec * 10 if str(rail_class).lower().startswith("first") else sec
    if "METRO" in m_up or "MONORAIL" in m_up:
        if d <= 3:
            return 10
        elif d <= 12:
            return 20
        elif d <= 20:
            return 30
        else:
            return 40
    if "BUS" in m_up or "BEST" in m_up:
        if d <= 5:
            return 6
        elif d <= 10:
            return 13
        elif d <= 15:
            return 19
        else:
            return 25
    return 0


def _estimate_leg_distance_km(leg: dict, orig_pt: dict | None, dest_pt: dict | None) -> float:
    inst_str = str(leg.get("instruction", ""))
    detail_str = str(leg.get("detail", ""))
    combined = f"{inst_str} {detail_str}"

    m_km = re.search(r"([\d.]+)\s*km", combined, flags=re.IGNORECASE)
    if m_km:
        return float(m_km.group(1))

    m_board = re.search(r"[Bb]oard at\s+([A-Za-z0-9 .()-]+?)(?:\s*\(|\s*→|\s*->)", combined)
    m_alight = re.search(r"(?:alight at|get off at)\s+([A-Za-z0-9 .()-]+?)(?:\s*\(|\s*•|\s*$)", combined)
    if m_board and m_alight:
        s_from = m_board.group(1).strip()
        s_to = m_alight.group(1).strip()
        if s_from in STATIONS and s_to in STATIONS:
            return round(
                _km(STATIONS[s_from]["lat"], STATIONS[s_from]["lon"], STATIONS[s_to]["lat"], STATIONS[s_to]["lon"]) * 1.15,
                2,
            )

    m_stops = re.search(r"(\d+)\s*stops?", combined, flags=re.IGNORECASE)
    if m_stops:
        return float(m_stops.group(1)) * 4.5

    if orig_pt and dest_pt:
        return round(_km(orig_pt["lat"], orig_pt["lon"], dest_pt["lat"], dest_pt["lon"]) * 1.15, 2)

    return 0.0


def _reconcile_leg_and_plan_fares(
    plans_dict: dict,
    rail_class: str = "Second",
    orig_pt: dict | None = None,
    dest_pt: dict | None = None,
) -> dict:
    for plan in plans_dict.values():
        total_fare = 0
        for leg in plan.get("legs", []):
            for field in ("title", "leg_id", "mode", "operator", "backup_info"):
                if isinstance(leg.get(field), str):
                    leg[field] = (
                        leg[field]
                        .replace("BEST Bus Feeder", "BEST Bus")
                        .replace("Metro Feeder", "Metro")
                        .replace("frequent feeder", "frequent bus")
                    )

            mode_str = str(leg.get("mode", "")).lower()
            title_str = str(leg.get("title", "")).lower()
            detail_str = str(leg.get("detail", ""))
            inst_str = str(leg.get("instruction", ""))

            dist_km = _estimate_leg_distance_km(leg, orig_pt, dest_pt)
            current_fare = int(leg.get("fare_per_pax", 0) or 0)

            if "walk" in mode_str or "walking" in mode_str:
                leg_fare = 0
            elif "bus" in mode_str or "best" in mode_str or "bus" in title_str:
                leg_fare = _leg_fare("BEST_BUS", dist_km if dist_km > 0 else 2.0, rail_class)
            elif "metro" in mode_str or "monorail" in mode_str or "metro" in title_str or "monorail" in title_str:
                leg_fare = _leg_fare("METRO", dist_km if dist_km > 0 else 8.0, rail_class)
            elif "local" in mode_str or "rail" in mode_str or "local" in title_str:
                leg_fare = _leg_fare("LOCAL_RAIL", dist_km, rail_class) if dist_km > 0 else current_fare
            else:
                leg_fare = current_fare

            leg["fare_per_pax"] = leg_fare

            if leg_fare > 0:
                if re.search(r"₹\s*\d+", detail_str):
                    leg["detail"] = re.sub(r"₹\s*\d+", f"₹{leg_fare}", detail_str, count=1)
                elif re.search(r"₹\s*\d+", inst_str):
                    leg["instruction"] = re.sub(r"₹\s*\d+", f"₹{leg_fare}", inst_str, count=1)
                else:
                    leg["detail"] = f"{detail_str} • ₹{leg_fare}" if detail_str else f"₹{leg_fare}"

                if re.search(r"\(₹\s*\d+\)", str(leg.get("leg_id", ""))):
                    leg["leg_id"] = re.sub(r"\(₹\s*\d+\)", f"(₹{leg_fare})", str(leg["leg_id"]), count=1)

            total_fare += leg_fare

        plan["fare_per_pax"] = total_fare
    return plans_dict


def _call_rail_metro_schedule(
    line_name: str,
    board_station: str,
    direction_terminal: str,
    delay_mins: float = 0.0,
    full_day: bool = False,
    now_ist: datetime | None = None,
    base_dir: str = ".",
) -> list[dict]:
    kwargs = {
        "delay_mins": delay_mins,
        "full_day": full_day,
        "now_ist": now_ist,
    }
    if "base_dir" in inspect.signature(get_dynamic_rail_metro_schedule).parameters:
        kwargs["base_dir"] = base_dir
    return get_dynamic_rail_metro_schedule(line_name, board_station, direction_terminal, **kwargs)


@st.cache_data(ttl=600)
def reverse_geocode_coords(lat_v: float, lon_v: float) -> str:
    try:
        r = requests.get(
            "https://nominatim.openstreetmap.org/reverse",
            params={"lat": lat_v, "lon": lon_v, "format": "json", "zoom": 16},
            headers={"User-Agent": "PravasMumbaiMaaS/4.6"},
            timeout=4,
        )
        if r.status_code == 200:
            addr = r.json().get("address", {})
            road = addr.get("road") or addr.get("neighbourhood") or addr.get("suburb")
            area = addr.get("suburb") or addr.get("city_district") or addr.get("city")
            if road and area and road.lower() != area.lower():
                return f"Your location ({road}, {area})"
            if road or area:
                return f"Your location ({road or area})"
    except Exception:
        pass
    nearest = min(STATIONS.keys(), key=lambda s: _km(lat_v, lon_v, STATIONS[s]["lat"], STATIONS[s]["lon"]))
    return f"Your location (Near {nearest})"


def get_suggestions(query: str) -> list[str]:
    q = query.strip()
    if not q:
        return []
    q_low = q.lower()
    out = []
    if st.session_state.get("live_gps_coords") and any(k in q_low for k in ["your", "current", "live", "my", "gps"]):
        out.append(st.session_state.get("live_gps_label", "Your location"))
    if hasattr(rt_eng, "search_place_suggestions"):
        out.extend(rt_eng.search_place_suggestions(q))
    else:
        out.extend([f"{s} Station" for s in STATIONS if q_low in s.lower()])
    try:
        r = requests.get(
            "https://photon.komoot.io/api/",
            params={"q": f"{q} Mumbai", "lat": 19.0760, "lon": 72.8777, "limit": 6},
            headers={"User-Agent": "PravasMaaS/4.6"},
            timeout=3,
        )
        if r.status_code == 200:
            for feat in r.json().get("features", []):
                props = feat.get("properties", {})
                name = props.get("name")
                city = props.get("city") or props.get("district") or ""
                if name:
                    out.append(f"{name} ({city})" if city and city.lower() not in name.lower() else name)
    except Exception:
        pass
    seen = set()
    deduped = []
    for item in out:
        if item not in seen:
            seen.add(item)
            deduped.append(item)
    return deduped[:10]


def get_place_point(query: str) -> dict | None:
    q = query.strip()
    if not q:
        return None
    live_coords = st.session_state.get("live_gps_coords")
    live_label = st.session_state.get("live_gps_label", "Your location")

    if live_coords and (q.lower().startswith("your location") or q.lower() in ("current location", "my location", "live location")):
        return {
            "name": live_label,
            "lat": live_coords[0],
            "lon": live_coords[1],
            "is_station": False,
            "is_live_gps": True,
        }

    if "," in q:
        parts = [p.strip() for p in q.split(",")]
        if len(parts) == 2:
            try:
                lat_v, lon_v = float(parts[0]), float(parts[1])
                lbl = reverse_geocode_coords(lat_v, lon_v)
                return {"name": lbl, "lat": lat_v, "lon": lon_v, "is_station": False, "is_live_gps": True}
            except ValueError:
                pass

    st_key = q.replace(" Station", "").strip()
    for st_name, info in STATIONS.items():
        if st_key.lower() == st_name.lower():
            return {"name": st_name, "lat": info["lat"], "lon": info["lon"], "is_station": True}

    if hasattr(rt_eng, "resolve_mumbai_place"):
        try:
            res = rt_eng.resolve_mumbai_place(q)
            if isinstance(res, dict) and res.get("lat") is not None and res.get("lon") is not None:
                return res
        except Exception:
            pass

    try:
        r = requests.get(
            "https://photon.komoot.io/api/",
            params={"q": f"{q} Mumbai", "lat": 19.0760, "lon": 72.8777, "limit": 2},
            headers={"User-Agent": "PravasMaaS/4.6"},
            timeout=4,
        )
        if r.status_code == 200:
            for feat in r.json().get("features", []):
                lon_v, lat_v = feat["geometry"]["coordinates"]
                if 18.7 <= lat_v <= 20.1 and 72.6 <= lon_v <= 73.6:
                    lbl = feat.get("properties", {}).get("name") or q
                    return {"name": lbl, "lat": float(lat_v), "lon": float(lon_v), "is_station": False}
    except Exception:
        pass
    return {"name": q, "lat": 19.0760, "lon": 72.8777, "is_station": False}


def build_plans(orig_pt, dest_pt, selected_modes, depart_dt, is_raining, rail_class, passengers, ml_scorer):
    if hasattr(rt_eng, "plan_multimodal_journey"):
        plans = rt_eng.plan_multimodal_journey(
            orig_pt, dest_pt, selected_modes, depart_dt, is_raining, rail_class, passengers, ml_scorer
        )
        return _reconcile_leg_and_plan_fares(plans, rail_class=rail_class, orig_pt=orig_pt, dest_pt=dest_pt)

    mode_map = {"Local": "LOCAL_RAIL", "Metro": "METRO", "Monorail": "MONORAIL"}
    allowed = {mode_map[m] for m in selected_modes if m in mode_map}
    adj = {st: [] for st in STATIONS}

    for line_name, m_type, base_m, seq in CORRIDOR_SEQUENCES:
        norm = "MONORAIL" if "MONORAIL" in (m_type + line_name).upper() else ("METRO" if "METRO" in (m_type + line_name).upper() else "LOCAL_RAIL")
        if norm not in allowed:
            continue
        for i in range(len(seq) - 1):
            u, v = seq[i], seq[i + 1]
            if u in adj and v in adj:
                d = round(_km(STATIONS[u]["lat"], STATIONS[u]["lon"], STATIONS[v]["lat"], STATIONS[v]["lon"]) * 1.12, 2)
                w = float(base_m) + (1.4 if (is_raining and norm == "LOCAL_RAIL") else 0.0)
                adj[u].append({"to": v, "line": line_name, "mode": norm, "mins": w, "dist": d})
                adj[v].append({"to": u, "line": line_name, "mode": norm, "mins": w, "dist": d})

    def nearest_st(pt):
        return sorted(STATIONS.keys(), key=lambda s: _km(pt["lat"], pt["lon"], STATIONS[s]["lat"], STATIONS[s]["lon"]))[:2]

    s_a, s_b = nearest_st(orig_pt)[0], nearest_st(dest_pt)[0]
    pq = [(0.0, 0, s_a, None, [])]
    seen = {}
    best_edges = []
    cnt = 0
    while pq:
        cost, _, u, pline, path = heapq.heappop(pq)
        if (u, pline) in seen and seen[(u, pline)] <= cost:
            continue
        seen[(u, pline)] = cost
        if u == s_b:
            best_edges = path
            break
        for e in adj.get(u, []):
            pen = 4.5 if (pline and pline != e["line"]) else 0.0
            cnt += 1
            heapq.heappush(pq, (cost + e["mins"] + pen, cnt, e["to"], e["line"], path + [{"from": u, **e}]))

    d_walk_a = round(_km(orig_pt["lat"], orig_pt["lon"], STATIONS[s_a]["lat"], STATIONS[s_a]["lon"]) * 1.2, 2)
    d_walk_b = round(_km(STATIONS[s_b]["lat"], STATIONS[s_b]["lon"], dest_pt["lat"], dest_pt["lon"]) * 1.2, 2)
    legs = []
    if d_walk_a > 0.15:
        legs.append({
            "leg_id": f"Walk to {s_a}",
            "mode": "Walk",
            "operator": "Walking",
            "title": f"Walk to {s_a}",
            "instruction": f"{d_walk_a} km • about {max(2, int(round(d_walk_a * 12)))} min",
            "detail": f"From {orig_pt['name']} to {s_a}",
            "mins": max(2.0, round(d_walk_a * 12, 1)),
            "fare_per_pax": 0,
            "crowd_pct": 25,
            "crowd_label": "Low crowd (25%)",
            "backup_info": "Continuous walk",
        })

    total_m = sum(l["mins"] for l in legs)
    total_f = 0
    for e in best_edges:
        del_m, cr_p = ml_scorer(e["from"], e["mode"], depart_dt.hour, 38.0 if is_raining else 0.0, 1 if is_raining else 0)
        lf = _leg_fare(e["mode"], e["dist"], rail_class)
        step_m = round(e["mins"] + 3.0 + del_m, 1)
        total_m += step_m
        total_f += lf
        legs.append({
            "leg_id": f"{e['line']}: {e['from']} → {e['to']} (₹{lf})",
            "mode": "Mumbai Local" if e["mode"] == "LOCAL_RAIL" else ("Metro" if e["mode"] == "METRO" else "Monorail"),
            "operator": e["line"],
            "title": e["line"],
            "instruction": f"Board at {e['from']} → alight at {e['to']}",
            "detail": f"{step_m} min (incl. wait & +{del_m}m pred. delay) • ₹{lf}",
            "mins": step_m,
            "fare_per_pax": lf,
            "crowd_pct": cr_p,
            "crowd_label": f"{'High' if cr_p >= 72 else ('Medium' if cr_p >= 48 else 'Low')} crowd ({cr_p}%)",
            "backup_info": "Next service every 5–10 min",
        })

    if d_walk_b > 0.15:
        wm = max(2.0, round(d_walk_b * 12, 1))
        total_m += wm
        legs.append({
            "leg_id": f"Walk to {dest_pt['name']}",
            "mode": "Walk",
            "operator": "Walking",
            "title": f"Walk to {dest_pt['name']}",
            "instruction": f"{d_walk_b} km • about {int(round(wm))} min",
            "detail": f"From {s_b} to {dest_pt['name']}",
            "mins": wm,
            "fare_per_pax": 0,
            "crowd_pct": 25,
            "crowd_label": "Low crowd (25%)",
            "backup_info": "Continuous walk",
        })

    coords = [[orig_pt["lat"], orig_pt["lon"]]] + [[STATIONS[e["to"]]["lat"], STATIONS[e["to"]]["lon"]] for e in best_edges] + [[dest_pt["lat"], dest_pt["lon"]]]
    base_plan = {
        "total_mins": int(round(max(5.0, total_m))),
        "fare_per_pax": total_f,
        "walk_km": round(d_walk_a + d_walk_b, 1),
        "changes": max(0, len({e["line"] for e in best_edges}) - 1),
        "crowd_label": "Medium",
        "pred_delay": 2.5 if is_raining else 1.2,
        "legs": legs,
        "coords": coords,
    }
    return _reconcile_leg_and_plan_fares(
        {"Fastest": dict(base_plan), "Cheapest": dict(base_plan), "Least walking": dict(base_plan)},
        rail_class=rail_class,
        orig_pt=orig_pt,
        dest_pt=dest_pt,
    )


@st.cache_resource
def load_ml_bundle():
    try:
        return joblib.load(MODEL_FILE)
    except FileNotFoundError:
        return build_and_train_model()


@st.cache_data(ttl=300)
def get_live_context(lat: float = 19.0760, lon: float = 72.8777):
    return fetch_live_mumbai_weather(lat, lon), fetch_live_mumbai_news(max_items=10)


def _score_leg(bundle_obj, station: str, mode_code: str, hr: int, r_mm: float, tide: int, is_wknd: int = 0):
    m_map = {"LOCAL_RAIL": "LOCAL_RAIL", "METRO": "ELEVATED_METRO", "MONORAIL": "ELEVATED_METRO", "BEST_BUS": "BEST_BUS"}
    crowd_idx = 0.85 if ((not is_wknd) and ((8 <= hr <= 11) or (17 <= hr <= 21))) else 0.42
    delay_mins, _ = predict_leg_delay(bundle_obj, station, m_map.get(mode_code, "LOCAL_RAIL"), hr, r_mm, tide, crowd_idx)
    crowd_pct = int(min(98, max(20, round((crowd_idx + (0.004 * r_mm)) * 100))))
    return round(float(delay_mins), 1), crowd_pct


def _get_configured_llm_key(sidebar_key: str = "") -> str:
    if sidebar_key and sidebar_key.strip():
        return sidebar_key.strip()
    try:
        for k in ("GROQ_API_KEY", "OPENROUTER_API_KEY", "GEMINI_API_KEY", "OPENAI_API_KEY"):
            if k in st.secrets and st.secrets[k]:
                return str(st.secrets[k]).strip()
    except Exception:
        pass
    return (
        os.environ.get("GROQ_API_KEY")
        or os.environ.get("OPENROUTER_API_KEY")
        or os.environ.get("GEMINI_API_KEY")
        or os.environ.get("OPENAI_API_KEY")
        or ""
    ).strip()


def _extract_from_to(text: str) -> tuple[str | None, str | None]:
    m_to_from = re.search(
        r"\b(?:to|towards)\s+(.+?)\s+from\s+(.+?)(?:\s+by\b|\s+via\b|[?.!]|$)",
        text,
        flags=re.IGNORECASE,
    )
    if m_to_from:
        dest_cand = m_to_from.group(1).strip(" ,")
        orig_cand = m_to_from.group(2).strip(" ,")
        if orig_cand and dest_cand:
            return orig_cand, dest_cand

    m_from_to = re.search(
        r"\bfrom\s+(.+?)\s+(?:to|towards)\s+(.+?)(?:\s+by\b|\s+via\b|[?.!]|$)",
        text,
        flags=re.IGNORECASE,
    )
    if m_from_to:
        orig_cand = re.sub(
            r"^(?:how do (?:i )?(?:go|get|reach|travel)|route|way)\s+",
            "",
            m_from_to.group(1).strip(),
            flags=re.IGNORECASE,
        ).strip(" ,")
        dest_cand = m_from_to.group(2).strip(" ,")
        if orig_cand and dest_cand:
            return orig_cand, dest_cand

    m_to = re.search(
        r"\b(.+?)\s+(?:to|->|→)\s+(.+?)(?:\s+by\b|\s+via\b|[?.!]|$)",
        text,
        flags=re.IGNORECASE,
    )
    if m_to:
        orig_cand = re.sub(
            r"^(?:how do (?:i )?(?:go|get|reach|travel)|route|way)\s+(?:from\s+)?",
            "",
            m_to.group(1).strip(),
            flags=re.IGNORECASE,
        ).strip(" ,")
        dest_cand = m_to.group(2).strip(" ,")
        if len(orig_cand) >= 2 and len(dest_cand) >= 2:
            return orig_cand, dest_cand

    return None, None


def ask_pravas_sathi(prompt: str, context: dict, llm_api_key: str = "") -> str:
    best_plan = context.get("best_plan")
    route_plans = context.get("route_plans") or {}
    weather = context["weather"]
    all_news = context["all_news"]
    orig = context.get("origin") or "not selected"
    dest = context.get("destination") or "not selected"
    rain_mm = context["rain_mm"]

    q_orig_str, q_dest_str = _extract_from_to(prompt)
    dynamic_plan = None
    if q_orig_str and q_dest_str:
        q_orig_pt = get_place_point(q_orig_str)
        q_dest_pt = get_place_point(q_dest_str)
        if q_orig_pt and q_dest_pt:
            q_plans = build_plans(
                q_orig_pt,
                q_dest_pt,
                ["Local", "BEST Bus", "Metro", "Monorail", "Walking"],
                context["depart_dt"],
                context["is_raining"],
                context["rail_class"],
                context["passengers"],
                context["ml_scorer"],
            )
            dynamic_plan = (q_orig_pt["name"], q_dest_pt["name"], q_plans.get("Fastest") or next(iter(q_plans.values())))

    api_key = _get_configured_llm_key(llm_api_key)
    if api_key:
        if api_key.startswith("gsk_"):
            url = "https://api.groq.com/openai/v1/chat/completions"
            model_name = "openai/gpt-oss-120b"
            extra_headers = {}
        elif api_key.startswith("sk-or-"):
            url = "https://openrouter.ai/api/v1/chat/completions"
            model_name = "openrouter/free"
            extra_headers = {"HTTP-Referer": "https://pravas.local", "X-Title": "Pravas Mumbai MaaS"}
        elif api_key.startswith("AIza"):
            url = "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"
            model_name = "gemini-2.5-flash"
            extra_headers = {}
        else:
            url = "https://api.openai.com/v1/chat/completions"
            model_name = "gpt-4o-mini"
            extra_headers = {}

        dyn_summary = (
            f"Computed route for '{dynamic_plan[0]}' -> '{dynamic_plan[1]}': {dynamic_plan[2]}. "
            if dynamic_plan
            else ""
        )
        sys_txt = (
            "You are Pravas Sathi, an intelligent Mumbai & MMR public transit assistant. "
            f"Current IST time: {context['time_str']}. Weather near {orig}: {weather['temp_c']}°C, {rain_mm} mm/hr rain. "
            f"Active planner route: {orig} -> {dest}, plans: {route_plans}. {dyn_summary}"
            f"Live transit news: {[n['headline'] for n in all_news[:5]]}. "
            "Answer clearly, accurately, and dynamically using the transit data and your Mumbai transit knowledge."
        )
        try:
            resp = requests.post(
                url,
                headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json", **extra_headers},
                json={
                    "model": model_name,
                    "messages": [
                        {"role": "system", "content": sys_txt},
                        {"role": "user", "content": prompt},
                    ],
                    "temperature": 0.4,
                    "max_tokens": 550,
                },
                timeout=15,
            )
            if resp.status_code == 200:
                return resp.json()["choices"][0]["message"]["content"]
        except Exception:
            pass

    if dynamic_plan:
        d_orig, d_dest, d_plan = dynamic_plan
        steps = "\n".join([f"{i}. **{l['title']}** — {l['instruction']} (₹{l['fare_per_pax']})" for i, l in enumerate(d_plan["legs"], 1)])
        return (
            f"**{d_orig} → {d_dest}** (~**{d_plan['total_mins']} min** • **₹{d_plan['fare_per_pax']}/pax** • {d_plan['changes']} change(s)):\n\n"
            f"{steps}"
        )

    q = prompt.lower().strip()

    if any(w in q for w in ["women", "woman", "lady", "ladies", "helpline", "emergency", "police", "safety", "sos", "harass"]):
        return (
            "**Mumbai Women & Transit Helplines:**\n"
            "• **Women Helpline (Mumbai):** `1091` / `103` (Unified Emergency: `112`)\n"
            "• **Railway Helpline:** `139` | **Mumbai Railway Police:** `022-23759201` (WhatsApp: `95948 99991`)\n"
            "• **Mumbai Police:** `100` / `112` | **Disaster Control (MCGM):** `1916`\n"
            "• **BEST Bus Control:** `1800-227-550` | **Metro / Monorail:** `1800-889-0505`"
        )

    if any(w in q for w in ["why", "delay", "late", "news", "block", "mega", "alert", "status", "update", "cancel", "halt"]):
        mentioned_stations = [s for s in STATIONS if len(s) >= 4 and s.lower() in q]
        line_filters = [k for k in ["western", "central", "harbour", "trans-harbour", "metro", "monorail", "best", "bus"] if k in q]
        relevant = []
        for item in all_news:
            h_low = item.get("headline", "").lower()
            if mentioned_stations and any(s.lower() in h_low for s in mentioned_stations):
                relevant.append(item)
            elif line_filters and any(lf in h_low for lf in line_filters):
                relevant.append(item)
            elif item.get("is_alert"):
                relevant.append(item)
        if not relevant:
            relevant = all_news[:4]

        bullets = "\n".join([f"• {n['headline']}" for n in relevant[:4]]) if relevant else "• No major disruption headlines reported right now."
        rain_note = (
            f"Active rainfall near **{orig}** is **{rain_mm} mm/hr**, which can slow suburban tracks and road traffic."
            if rain_mm >= 10.0
            else f"Recorded rainfall near **{orig}** is **{rain_mm} mm/hr** ({weather['temp_c']}°C)."
        )
        return f"**Live Mumbai Transit Updates:**\n\n{bullets}\n\n{rain_note}"

    if any(w in q for w in ["weather", "rain", "raining", "temp", "temperature", "flood", "waterlog"]):
        return (
            f"**Weather near {orig}:** **{weather['temp_c']}°C**, **{rain_mm} mm/hr** rainfall "
            f"({'Raining' if rain_mm >= 2.0 else 'Dry / no active rain alert'})."
        )

    if best_plan and any(w in q for w in ["cheap", "cheapest", "fare", "price", "cost", "ticket", "budget", "pass", "monthly"]):
        ch = route_plans.get("Cheapest", best_plan)
        return (
            f"For **{orig} → {dest}**, the **Cheapest** option is **{ch['total_mins']} min** at **₹{ch['fare_per_pax']}/pax** "
            f"({ch['changes']} change(s), crowd: {ch['crowd_label']})."
        )

    if best_plan:
        steps = "\n".join([f"{i}. **{l['title']}** — {l['instruction']} (₹{l['fare_per_pax']})" for i, l in enumerate(best_plan["legs"], 1)])
        return (
            f"**{orig} → {dest}** ({best_plan['total_mins']} min • ₹{best_plan['fare_per_pax']}/pax • {best_plan['changes']} change(s)):\n\n"
            f"{steps}"
        )

    return "Ask a Mumbai route, train/metro/bus delay, weather, or helpline question."


bundle = load_ml_bundle()
now_ist = datetime.now(ZoneInfo("Asia/Kolkata"))

if "from_place" not in st.session_state:
    st.session_state.from_place = ""
if "to_place" not in st.session_state:
    st.session_state.to_place = ""
if "gps_applied" not in st.session_state:
    st.session_state.gps_applied = None
if "live_gps_coords" not in st.session_state:
    st.session_state.live_gps_coords = None
if "live_gps_label" not in st.session_state:
    st.session_state.live_gps_label = None
if "selected_route_crit" not in st.session_state:
    st.session_state.selected_route_crit = "Fastest"
if "routes_ready" not in st.session_state:
    st.session_state.routes_ready = False
if "sathi_messages" not in st.session_state:
    st.session_state.sathi_messages = [{"role": "assistant", "content": "Namaste! I'm your Pravas Sathi, ready to help."}]

st.title("Pravas")

orig_pt_preview = get_place_point(st.session_state.from_place)
weather_lat = orig_pt_preview["lat"] if orig_pt_preview else 19.0760
weather_lon = orig_pt_preview["lon"] if orig_pt_preview else 72.8777
live_weather, live_news = get_live_context(weather_lat, weather_lon)

sidebar_ai_key = ""

with st.sidebar:
    st.subheader("Weather")
    sim_rain_on = st.toggle("Simulate Rainfall (Demo)", value=False)
    if sim_rain_on:
        rain_mm = st.slider("Rainfall (mm/hr)", 0.0, 60.0, 42.0, step=2.5)
        is_raining = rain_mm >= 2.0
    else:
        rain_mm = live_weather["rain_mm"]
        is_raining = live_weather["is_raining"]

    w1, w2 = st.columns(2)
    w1.metric("Temp", f"{live_weather['temp_c']}°C")
    w2.metric("Rain", f"{rain_mm} mm/h")
    st.caption(now_ist.strftime("%I:%M %p IST, %d %b %Y"))

    if st.button("Refresh Feed", use_container_width=True):
        st.cache_data.clear()
        st.rerun()

    st.divider()
    st.subheader("Top News")
    for item in live_news[:4]:
        title_short = item["headline"][:72] + ("..." if len(item["headline"]) > 72 else "")
        if item.get("link"):
            st.markdown(f"• [{title_short}]({item['link']})")
        else:
            st.markdown(f"• {title_short}")
    st.caption("Open **News** tab above for all articles.")

    with st.expander("Pravas Sathi AI Key"):
        sidebar_ai_key = st.text_input(
            "API Key",
            type="password",
            placeholder="gsk_... / sk-or-... / AIza... / sk-...",
        )

    extra_datasets = load_teammate_dataset_summary(".")
    if extra_datasets:
        with st.expander("Loaded Teammate Data"):
            for label_txt in extra_datasets.values():
                st.caption(f"• {label_txt}")

tab_plan, tab_pass, tab_bookings, tab_timetables, tab_news, tab_sathi = st.tabs([
    "Plan & book",
    "Monthly pass",
    "My bookings",
    "Timetables",
    "News",
    "Pravas Sathi",
])

route_plans = {}
orig_pt = orig_pt_preview
dest_pt = get_place_point(st.session_state.to_place)
passengers = 1
rail_class = "Second"

with tab_plan:
    g_col1, g_col2, g_col3 = st.columns([0.55, 2.2, 3.25])
    with g_col1:
        gps_res = streamlit_geolocation()
        if gps_res and gps_res.get("latitude") is not None and gps_res.get("longitude") is not None:
            lat_now = round(float(gps_res["latitude"]), 5)
            lon_now = round(float(gps_res["longitude"]), 5)
            gps_key = f"{lat_now},{lon_now}"
            if st.session_state.gps_applied != gps_key:
                st.session_state.gps_applied = gps_key
                st.session_state.live_gps_coords = (lat_now, lon_now)
                resolved_lbl = reverse_geocode_coords(lat_now, lon_now)
                st.session_state.live_gps_label = resolved_lbl
                st.session_state.from_place = resolved_lbl
                if dest_pt:
                    st.session_state.routes_ready = True
                st.rerun()
    with g_col2:
        if st.session_state.live_gps_coords:
            if st.button("Use My Live Location", use_container_width=True):
                st.session_state.from_place = st.session_state.live_gps_label
                if dest_pt:
                    st.session_state.routes_ready = True
                st.rerun()
        else:
            st.caption("Tap the GPS icon to route from your live location.")
    with g_col3:
        if st.session_state.live_gps_label:
            st.markdown(f'<span class="live-gps-pill">● Live GPS: {st.session_state.live_gps_label}</span>', unsafe_allow_html=True)

    col_f, col_t = st.columns(2)
    with col_f:
        from_query = st.text_input("From (journey start)", value=st.session_state.from_place, placeholder="Enter starting point or station...")
        if len(from_query.strip()) >= 2 and from_query != st.session_state.from_place:
            sugg_from = get_suggestions(from_query)
            if sugg_from:
                st.session_state.from_place = st.selectbox("Select start location", sugg_from, key="pick_from")
            else:
                st.session_state.from_place = from_query
        elif from_query.strip() != st.session_state.from_place:
            st.session_state.from_place = from_query

    with col_t:
        to_query = st.text_input("To (destination)", value=st.session_state.to_place, placeholder="Enter destination...")
        if len(to_query.strip()) >= 2 and to_query != st.session_state.to_place:
            sugg_to = get_suggestions(to_query)
            if sugg_to:
                st.session_state.to_place = st.selectbox("Select destination", sugg_to, key="pick_to")
            else:
                st.session_state.to_place = to_query
        elif to_query.strip() != st.session_state.to_place:
            st.session_state.to_place = to_query

    m_col1, m_col2, m_col3, m_col4 = st.columns([2.3, 1.3, 1.2, 0.9])
    with m_col1:
        chosen_modes = st.multiselect(
            "Travel by (one mode or many)",
            ["Local", "BEST Bus", "Metro", "Monorail", "Walking"],
            default=["Local", "BEST Bus", "Metro", "Monorail", "Walking"],
        )
    with m_col2:
        travel_date = st.date_input("Date", value=now_ist.date())
    with m_col3:
        leave_time = st.time_input("Leave at", value=now_ist.time().replace(second=0, microsecond=0))
    with m_col4:
        st.write("")
        st.write("")
        plan_raining = st.toggle("Raining", value=is_raining or (rain_mm >= 2.0))

    p_col1, p_col2 = st.columns([1.6, 4.4])
    with p_col1:
        rail_class = st.radio("Local train class", ["Second", "First"], horizontal=True) if "Local" in chosen_modes else "Second"
    with p_col2:
        passengers = st.number_input("Passengers", min_value=1, max_value=10, value=1, step=1)

    orig_pt = get_place_point(st.session_state.from_place)
    dest_pt = get_place_point(st.session_state.to_place)

    if st.button("Find best routes", type="primary", use_container_width=True):
        if not orig_pt or not dest_pt:
            st.warning("Please enter both a start location and a destination.")
        else:
            st.session_state.routes_ready = True

    if st.session_state.get("routes_ready") and orig_pt and dest_pt:
        active_modes = chosen_modes if chosen_modes else ["Local", "BEST Bus", "Metro", "Monorail", "Walking"]
        depart_dt = datetime.combine(travel_date, leave_time, tzinfo=ZoneInfo("Asia/Kolkata"))
        is_wknd = 1 if travel_date.weekday() >= 5 else 0

        route_plans = build_plans(
            orig_pt,
            dest_pt,
            active_modes,
            depart_dt,
            plan_raining,
            rail_class,
            passengers,
            lambda s, m, h, r, t: _score_leg(bundle, s, m, h, r, t, is_wknd=is_wknd),
        )

        st.markdown(f"### {orig_pt['name']} → {dest_pt['name']}")

        def _set_crit(crit_val: str):
            st.session_state.selected_route_crit = crit_val
            st.session_state["compare_routes_radio"] = crit_val

        selected_crit = st.radio(
            "Compare routes",
            ["Fastest", "Cheapest", "Least walking"],
            key="compare_routes_radio",
            horizontal=True,
            label_visibility="collapsed",
        )
        st.session_state.selected_route_crit = selected_crit

        c1, c2, c3 = st.columns(3)
        for col_widget, crit_name in zip([c1, c2, c3], ["Fastest", "Cheapest", "Least walking"]):
            rp = route_plans[crit_name]
            is_sel = st.session_state.selected_route_crit == crit_name
            card_cls = "kit-card kit-card-active" if is_sel else "kit-card"
            with col_widget:
                st.markdown(f"""
                <div class="{card_cls}">
                    <div style="font-size:0.8rem; font-weight:700; color:#1d6f84;">{crit_name}</div>
                    <div style="font-size:1.65rem; font-weight:700; color:#1b2a30; margin:4px 0;">{rp['total_mins']} min</div>
                    <div style="font-size:0.84rem; color:#1b2a30;">₹{rp['fare_per_pax']} • walk {int(rp['walk_km'] * 5)} min ({rp['walk_km']} km)</div>
                    <div style="font-size:0.8rem; color:#52666e; margin-top:2px;">{rp['changes']} change(s) • crowd: {rp['crowd_label']}</div>
                </div>
                """, unsafe_allow_html=True)
                st.button(
                    "Selected" if is_sel else f"Choose {crit_name}",
                    key=f"btn_crit_{crit_name}",
                    use_container_width=True,
                    on_click=_set_crit,
                    args=(crit_name,),
                )

        active_plan = route_plans[st.session_state.selected_route_crit]
        st.caption(
            f"Total time includes waiting and ML-predicted delays (scheduled: {max(5, active_plan['total_mins'] - int(round(active_plan['pred_delay'])))} min, "
            f"predicted delay: +{active_plan['pred_delay']} min)."
        )

        col_steps, col_map = st.columns([1.25, 1.15])
        with col_steps:
            mode_icons = {"Mumbai Local": "T", "Metro": "M", "Monorail": "R", "BEST Bus": "B", "BEST Bus Feeder": "B", "Walk": "W", "Walking": "W"}
            for leg in active_plan["legs"]:
                ic = mode_icons.get(leg["mode"], "•")
                c_cls = "crowd-pill-high" if leg["crowd_pct"] >= 72 else ("crowd-pill-med" if leg["crowd_pct"] >= 48 else "crowd-pill-low")
                st.markdown(f"""
                <div class="kit-leg">
                    <div class="kit-badge">{ic}</div>
                    <div style="flex:1;">
                        <div style="font-weight:700; font-size:0.98rem; color:#1b2a30;">{leg['title']}</div>
                        <div style="font-size:0.86rem; color:#1b2a30; margin-top:2px;">{leg['instruction']}</div>
                        <div style="font-size:0.82rem; color:#52666e; margin-top:2px;">{leg['detail']}</div>
                        <div style="margin-top:6px; display:flex; flex-wrap:wrap; gap:8px; align-items:center;">
                            <span class="{c_cls}">{leg['crowd_label']}</span>
                            <span style="font-size:0.78rem; color:#1d6f84; font-weight:600;">{leg['backup_info']}</span>
                        </div>
                    </div>
                </div>
                """, unsafe_allow_html=True)

            summary_rows = [
                {
                    "Option": k,
                    "Total Mins": v["total_mins"],
                    "Fare / Pax (₹)": v["fare_per_pax"],
                    "Walk (km)": v["walk_km"],
                    "Changes": v["changes"],
                    "Crowd": v["crowd_label"],
                }
                for k, v in route_plans.items()
            ]
            st.download_button(
                "Download Route Options (CSV)",
                data=pd.DataFrame(summary_rows).to_csv(index=False).encode("utf-8"),
                file_name="pravas_route_comparison.csv",
                mime="text/csv",
                use_container_width=True,
            )

        with col_map:
            m = folium.Map(
                tiles="https://{s}.basemaps.cartocdn.com/rastertiles/voyager/{z}/{x}/{y}{r}.png",
                attr="CARTO & OpenStreetMap",
                zoom_control=True,
                scrollWheelZoom=True,
            )
            folium.TileLayer(
                tiles="https://tile.openstreetmap.org/{z}/{x}/{y}.png",
                attr="OpenStreetMap",
                name="OpenStreetMap",
                overlay=False,
            ).add_to(m)

            pts = active_plan["coords"]
            if len(pts) >= 2:
                m.fit_bounds([[min(p[0] for p in pts), min(p[1] for p in pts)], [max(p[0] for p in pts), max(p[1] for p in pts)]], padding=(30, 30))
                folium.PolyLine(pts, color="#2aa7b5", weight=5, opacity=0.92).add_to(m)

            start_marker_color = "blue" if orig_pt.get("is_live_gps") else "green"
            start_marker_icon = "record" if orig_pt.get("is_live_gps") else "play"
            folium.Marker(
                [orig_pt["lat"], orig_pt["lon"]],
                popup=orig_pt["name"],
                icon=folium.Icon(color=start_marker_color, icon=start_marker_icon),
            ).add_to(m)
            folium.Marker([dest_pt["lat"], dest_pt["lon"]], popup=dest_pt["name"], icon=folium.Icon(color="red", icon="flag")).add_to(m)
            st_folium(m, width=None, height=340, returned_objects=[])

            gmaps_url = f"https://www.google.com/maps/dir/?api=1&origin={orig_pt['lat']},{orig_pt['lon']}&destination={dest_pt['lat']},{dest_pt['lon']}&travelmode=transit"
            st.link_button("Open in Google Maps", gmaps_url, use_container_width=True)

        st.divider()
        st.subheader("Book your tickets")
        book_mode = st.radio("How would you like to book?", ["All modes at once (one QR)", "Individual tickets (pick rides)"], horizontal=True)

        paid_legs = [l for l in active_plan["legs"] if l["fare_per_pax"] > 0]
        if book_mode == "All modes at once (one QR)":
            chosen_legs = paid_legs
        else:
            if not paid_legs:
                st.info("This route requires ₹0 fare (walking only).")
                chosen_legs = []
            else:
                leg_labels = [l["leg_id"] for l in paid_legs]
                picked_labels = st.multiselect("Rides to book", leg_labels, default=leg_labels)
                chosen_legs = [l for l, lbl in zip(paid_legs, leg_labels) if lbl in picked_labels]

        total_ticket_inr = sum(l["fare_per_pax"] for l in chosen_legs) * passengers
        st.caption(f"Total for {passengers} passenger(s)")
        st.markdown(f"## ₹{total_ticket_inr}")

        b_c1, b_c2 = st.columns(2)
        with b_c1:
            pax_name = st.text_input("Passenger name", placeholder="Enter full name", key="tkt_name")
        with b_c2:
            pax_mobile = st.text_input("Mobile number", placeholder="10-digit mobile number", key="tkt_mob")

        if st.button("Pay & Book", type="primary"):
            if not chosen_legs and total_ticket_inr == 0:
                st.warning("Select at least one paid transit leg to book a ticket.")
            else:
                booking = create_ticket_booking(
                    booking_kind="Unified Journey Ticket" if book_mode.startswith("All modes") else "Individual Mode Ticket",
                    origin=orig_pt["name"],
                    destination=dest_pt["name"],
                    legs=chosen_legs,
                    total_fare_inr=total_ticket_inr,
                    passengers=passengers,
                    passenger_name=pax_name,
                    mobile_number=pax_mobile,
                    rail_class=rail_class,
                    valid_days=1,
                )
                st.success(f"Booked! Ticket ID: **{booking['booking_id']}** • Valid across {', '.join(booking['operators'])}")
                qr_bytes = generate_qr_bytes({
                    "id": booking["booking_id"],
                    "from": booking["origin"],
                    "to": booking["destination"],
                    "operators": booking["operators"],
                    "pax": booking["passengers"],
                    "fare": booking["total_fare_inr"],
                    "valid": booking["valid_until"],
                })
                q_col1, q_col2 = st.columns([1, 2.5])
                with q_col1:
                    st.image(qr_bytes, caption=booking["booking_id"], width=190)
                with q_col2:
                    st.markdown(f"""
                    **Passenger:** {booking['passenger_name']} ({booking['mobile_number']})  
                    **Route:** {booking['origin']} → {booking['destination']}  
                    **Operators Covered:** {', '.join(booking['operators'])}  
                    **Passengers & Class:** {booking['passengers']} • {booking['rail_class']} Class  
                    **Total Paid:** ₹{booking['total_fare_inr']}  
                    **Valid Until:** {booking['valid_until']} (11:59 PM)
                    """)

with tab_pass:
    st.subheader("Monthly Pass")
    st.caption("Monthly passes are booked separately for each mode, valid 30 days.")
    pass_mode = st.selectbox("Transport mode", ["Mumbai Local", "Metro", "Monorail", "BEST Bus"])

    if pass_mode == "Mumbai Local":
        local_lines = [c[0] for c in CORRIDOR_SEQUENCES if c[1] == "LOCAL_RAIL"]
        sel_line = st.selectbox("Line / route", local_lines)
        line_sts = next(c[3] for c in CORRIDOR_SEQUENCES if c[0] == sel_line)
        p_c1, p_c2 = st.columns(2)
        with p_c1:
            p_from = st.selectbox("From", line_sts, index=0)
        with p_c2:
            p_to = st.selectbox("To", line_sts, index=min(len(line_sts) - 1, 28 if "Virar" in line_sts else len(line_sts) - 1))
        pass_class = st.radio("Class", ["Second", "First"], horizontal=True, key="pass_cls")
        dist_km = _km(STATIONS[p_from]["lat"], STATIONS[p_from]["lon"], STATIONS[p_to]["lat"], STATIONS[p_to]["lon"]) * 1.15
        pass_price = calculate_monthly_pass_price("Mumbai Local", distance_km=dist_km, rail_class=pass_class)
        pass_leg_desc = f"{sel_line}: {p_from} ↔ {p_to} ({pass_class} Class)"
    elif pass_mode == "Metro":
        metro_lines = [c[0] for c in CORRIDOR_SEQUENCES if c[1] == "METRO"]
        sel_line = st.selectbox("Metro line", metro_lines)
        line_sts = next(c[3] for c in CORRIDOR_SEQUENCES if c[0] == sel_line)
        p_c1, p_c2 = st.columns(2)
        with p_c1:
            p_from = st.selectbox("From station", line_sts, index=0)
        with p_c2:
            p_to = st.selectbox("To station", line_sts, index=len(line_sts) - 1)
        pass_class = "AC Metro"
        dist_km = _km(STATIONS[p_from]["lat"], STATIONS[p_from]["lon"], STATIONS[p_to]["lat"], STATIONS[p_to]["lon"]) * 1.15
        pass_price = calculate_monthly_pass_price("Metro", distance_km=dist_km)
        pass_leg_desc = f"{sel_line}: {p_from} ↔ {p_to} (30-Day Pass)"
    elif pass_mode == "Monorail":
        mono_sts = next((c[3] for c in CORRIDOR_SEQUENCES if "MONORAIL" in (c[1] + c[0]).upper()), ["Sant Gadge Maharaj Chowk (Monorail)", "Chembur (Monorail)"])
        p_c1, p_c2 = st.columns(2)
        with p_c1:
            p_from = st.selectbox("From station", mono_sts, index=0)
        with p_c2:
            p_to = st.selectbox("To station", mono_sts, index=len(mono_sts) - 1)
        pass_class = "AC Monorail"
        dist_km = _km(STATIONS[p_from]["lat"], STATIONS[p_from]["lon"], STATIONS[p_to]["lat"], STATIONS[p_to]["lon"]) * 1.15
        pass_price = calculate_monthly_pass_price("Monorail", distance_km=dist_km)
        pass_leg_desc = f"Monorail Line 1: {p_from} ↔ {p_to} (30-Day Pass)"
    else:
        bus_pass_tier = st.selectbox("BEST pass category", ["BEST AC All-Route Monthly Pass", "BEST Non-AC All-Route Monthly Pass"])
        p_from, p_to = "All MMR BEST Stops", "Unlimited Rides"
        pass_class = "AC" if "AC All-Route" in bus_pass_tier else "Non-AC"
        pass_price = calculate_monthly_pass_price("BEST Bus", bus_pass_type=bus_pass_tier)
        pass_leg_desc = bus_pass_tier

    pass_start = st.date_input("Pass start date", value=now_ist.date())
    st.caption("Monthly pass price")
    st.markdown(f"## ₹{pass_price}")

    mp_c1, mp_c2 = st.columns(2)
    with mp_c1:
        mp_name = st.text_input("Passenger name", placeholder="Enter passenger name", key="mp_name")
    with mp_c2:
        mp_mob = st.text_input("Mobile number", placeholder="10-digit mobile number", key="mp_mob")

    if st.button("Pay & Book Pass", type="primary"):
        pass_rec = create_ticket_booking(
            booking_kind="Monthly Pass",
            origin=p_from,
            destination=p_to,
            legs=[{"operator": pass_mode, "mode": pass_mode, "leg_id": pass_leg_desc, "fare_per_pax": pass_price}],
            total_fare_inr=pass_price,
            passengers=1,
            passenger_name=mp_name,
            mobile_number=mp_mob,
            rail_class=pass_class,
            valid_days=30,
            start_date_str=pass_start.strftime("%Y-%m-%d"),
        )
        st.success(f"Monthly Pass Issued! Pass ID: **{pass_rec['booking_id']}** (Valid {pass_rec['valid_from']} to {pass_rec['valid_until']})")
        qr_bytes = generate_qr_bytes({
            "pass_id": pass_rec["booking_id"],
            "mode": pass_mode,
            "corridor": pass_leg_desc,
            "holder": pass_rec["passenger_name"],
            "valid_until": pass_rec["valid_until"],
        })
        st.image(qr_bytes, caption=f"{pass_rec['booking_id']} • {pass_mode} 30-Day Pass", width=190)

with tab_bookings:
    lookup_id = st.text_input("Look up a booking by ID (e.g. TKT-A83C21E4 or PASS-19F04B21)", placeholder="Enter Booking or Pass ID...")
    st.subheader("Recent bookings")
    all_bookings = load_bookings()
    if lookup_id.strip():
        all_bookings = [b for b in all_bookings if lookup_id.strip().upper() in b["booking_id"].upper()]
    if not all_bookings:
        st.info("Nothing booked yet.")
    else:
        for b in all_bookings:
            with st.expander(f"{b['booking_id']} • {b['booking_kind']} ({b['origin']} → {b['destination']}) — ₹{b['total_fare_inr']}", expanded=True):
                bc1, bc2 = st.columns([1, 2.5])
                with bc1:
                    st.image(generate_qr_bytes({"id": b["booking_id"], "kind": b["booking_kind"], "from": b["origin"], "to": b["destination"], "valid": b["valid_until"]}), width=165)
                with bc2:
                    st.markdown(f"""
                    **Type:** {b['booking_kind']}  
                    **Passenger:** {b['passenger_name']} ({b['mobile_number']})  
                    **Route / Corridor:** {b['origin']} → {b['destination']}  
                    **Operators:** {', '.join(b['operators'])}  
                    **Amount Paid:** ₹{b['total_fare_inr']}  
                    **Issued:** {b['issued_at']} | **Valid Until:** {b['valid_until']}
                    """)

with tab_timetables:
    st.subheader("Live Schedules & Vehicle Tracking")
    tc1, tc2, tc3, tc4 = st.columns([1.2, 1.7, 1.7, 1.8])
    with tc1:
        mode_cat = st.selectbox("Mode", ["Local Train", "Metro", "Monorail", "BEST Bus"])

    def render_highlighted_timetable(raw_rows: list[dict]):
        df_full = pd.DataFrame(raw_rows)
        highlight_mask = df_full["is_current"].tolist()
        display_df = df_full.drop(columns=["is_current"])
        st.dataframe(
            display_df.style.apply(
                lambda r: ["background-color: #dcfce7; color: #14532d; font-weight: 600;" if highlight_mask[r.name] else "" for _ in r],
                axis=1,
            ),
            use_container_width=True,
            hide_index=True,
        )

    high_tide_flag = 1 if rain_mm >= 25.0 else 0
    is_wknd_now = 1 if now_ist.weekday() >= 5 else 0

    if mode_cat == "BEST Bus":
        with tc2:
            bus_route = st.selectbox("BEST Route", list(BEST_BUS_ROUTES.keys()))
        stops_list = BEST_BUS_ROUTES[bus_route]["stops"]
        with tc3:
            board_stop = st.selectbox("Boarding Bus Stop", stops_list)
        dir_options = [f"Towards {stops_list[-1]}", f"Towards {stops_list[0]}"]
        with tc4:
            dir_choice = st.selectbox("Direction", dir_options)
        dir_end = stops_list[-1] if dir_choice == dir_options[0] else stops_list[0]
        bus_delay, _ = _score_leg(bundle, "Andheri", "BEST_BUS", now_ist.hour, rain_mm, high_tide_flag, is_wknd_now)
        b1, b2 = st.columns([3.5, 1.3])
        with b1:
            st.caption(f"Route: {BEST_BUS_ROUTES[bus_route]['corridor']} • Green rows = arriving within 35 mins")
        with b2:
            show_full_bus = st.toggle("Show Full Day Timetable", value=False, key="full_bus_tt")
        render_highlighted_timetable(get_dynamic_best_bus_schedule(bus_route, board_stop, dir_end, delay_mins=bus_delay, full_day=show_full_bus, now_ist=now_ist))
    else:
        matching_lines = [k for k, v in LINE_OPERATIONS.items() if v["category"] == mode_cat]
        with tc2:
            selected_line = st.selectbox("Line", matching_lines)
        line_stations = next((seq for cname, _, _, seq in CORRIDOR_SEQUENCES if cname == selected_line), sorted(STATIONS.keys()))
        with tc3:
            default_idx = line_stations.index("Andheri") if "Andheri" in line_stations else 0
            board_station = st.selectbox("Boarding Station", line_stations, index=default_idx)
        dir_options = [f"Towards {line_stations[0]} (Up)", f"Towards {line_stations[-1]} (Down)"]
        with tc4:
            dir_choice = st.selectbox("Direction", dir_options)
        dir_terminal = line_stations[0] if dir_choice == dir_options[0] else line_stations[-1]
        m_code = {"Local Train": "LOCAL_RAIL", "Metro": "METRO", "Monorail": "MONORAIL"}[mode_cat]
        live_delay_mins, crowd_pct_now = _score_leg(bundle, board_station, m_code, now_ist.hour, rain_mm, high_tide_flag, is_wknd_now)
        t1, t2 = st.columns([3.5, 1.3])
        with t1:
            st.caption("Green rows = current & upcoming departures within the next 35 mins")
        with t2:
            show_full_rail = st.toggle("Show Full Day Timetable", value=False, key="full_rail_tt")
        render_highlighted_timetable(
            _call_rail_metro_schedule(
                selected_line,
                board_station,
                dir_terminal,
                delay_mins=live_delay_mins,
                full_day=show_full_rail,
                now_ist=now_ist,
                base_dir=".",
            )
        )
        if mode_cat == "Local Train":
            st.subheader("12-Car Coach Crowd Guide")
            st.dataframe(pd.DataFrame(get_coach_crowd_guidance(crowd_pct_now / 100.0)), use_container_width=True, hide_index=True)

with tab_news:
    st.subheader("Mumbai Transit News")
    for item in live_news:
        tag = "<span class='line-tag' style='background:#fee2e2; color:#991b1b;'>Disruption Alert</span>" if item.get("is_alert") else "<span class='line-tag'>Transit Update</span>"
        link_html = f"<a href='{item['link']}' target='_blank' style='font-size:1rem; font-weight:600; color:#1b2a30; text-decoration:none;'>{item['headline']} ↗</a>" if item.get("link") else f"<strong style='font-size:1rem;'>{item['headline']}</strong>"
        st.markdown(f'<div class="news-item"><div>{tag} &nbsp;<span style="color:#52666e; font-size:0.8rem;">{item.get("published", "")}</span></div><div style="margin-top:6px;">{link_html}</div></div>', unsafe_allow_html=True)

with tab_sathi:
    st.subheader("Pravas Sathi")
    for msg in st.session_state.sathi_messages:
        with st.chat_message(msg["role"]):
            st.markdown(msg["content"])

    with st.form("pravas_sathi_form", clear_on_submit=True):
        f_col1, f_col2 = st.columns([5, 1])
        with f_col1:
            typed_query = st.text_input("Ask Pravas Sathi", placeholder="Ask why trains are delayed, cheapest route, monthly passes, or timings...", label_visibility="collapsed")
        with f_col2:
            send_clicked = st.form_submit_button("Ask", use_container_width=True)

    if send_clicked and typed_query.strip():
        user_text = typed_query.strip()
        st.session_state.sathi_messages.append({"role": "user", "content": user_text})
        depart_dt_now = datetime.combine(now_ist.date(), now_ist.time().replace(second=0, microsecond=0), tzinfo=ZoneInfo("Asia/Kolkata"))
        current_plans = route_plans or (
            build_plans(
                orig_pt,
                dest_pt,
                ["Local", "BEST Bus", "Metro", "Monorail", "Walking"],
                depart_dt_now,
                is_raining or (rain_mm >= 2.0),
                rail_class,
                passengers,
                lambda s, m, h, r, t: _score_leg(bundle, s, m, h, r, t, is_wknd_now),
            )
            if orig_pt and dest_pt
            else {}
        )
        ai_context = {
            "origin": orig_pt["name"] if orig_pt else "",
            "destination": dest_pt["name"] if dest_pt else "",
            "time_str": now_ist.strftime("%I:%M %p IST, %d %b %Y"),
            "depart_dt": depart_dt_now,
            "is_raining": is_raining or (rain_mm >= 2.0),
            "rail_class": rail_class,
            "passengers": passengers,
            "ml_scorer": lambda s, m, h, r, t: _score_leg(bundle, s, m, h, r, t, is_wknd_now),
            "weather": live_weather,
            "rain_mm": rain_mm,
            "all_news": live_news,
            "best_plan": current_plans.get("Fastest") or (next(iter(current_plans.values())) if current_plans else None),
            "route_plans": current_plans,
        }
        reply = ask_pravas_sathi(user_text, ai_context, llm_api_key=sidebar_ai_key)
        st.session_state.sathi_messages.append({"role": "assistant", "content": reply})
        st.rerun()

st.markdown("""
<div class="pravas-waves-footer">
    <svg viewBox="0 0 1200 110" preserveAspectRatio="none" style="width:100%; height:100%; display:block;">
        <path d="M0 30C200 0 420 8 620 35S1000 55 1200 22V110H0z" fill="#58c6cc"/>
        <path d="M0 64C240 40 500 54 740 76S1060 88 1200 60V110H0z" fill="#3aaec0"/>
        <path d="M0 88C280 72 560 80 820 94S1100 98 1200 86V110H0z" fill="#8d86c9"/>
    </svg>
</div>
""", unsafe_allow_html=True)