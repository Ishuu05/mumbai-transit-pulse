import heapq
import math
from datetime import datetime, timedelta
import requests
from mmr_stations import CORRIDOR_SEQUENCES, INTERCHANGES, STATIONS

POPULAR_MUMBAI_PLACES = {
    "Gateway of India": (18.9220, 72.8347),
    "Colaba Causeway": (18.9151, 72.8259),
    "Nariman Point": (18.9256, 72.8242),
    "Worli Sea Face": (19.0091, 72.8157),
    "Phoenix Palladium (Lower Parel)": (18.9946, 72.8247),
    "Antop Hill": (19.0298, 72.8672),
    "BKC (Bandra Kurla Complex)": (19.0674, 72.8689),
    "Phoenix Marketcity (Kurla)": (19.0865, 72.8890),
    "Juhu Beach": (19.0988, 72.8264),
    "Lokhandwala Market": (19.1432, 72.8245),
    "IIT Bombay (Powai)": (19.1334, 72.9133),
    "Powai Lake": (19.1273, 72.9048),
    "Hiranandani Gardens (Powai)": (19.1197, 72.9113),
    "Infinity Mall (Malad)": (19.1846, 72.8348),
    "Inorbit Mall (Malad)": (19.1731, 72.8355),
}


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def calculate_mumbai_leg_fare(mode: str, distance_km: float, rail_class: str = "Second") -> int:
    """Official MMR Suburban II/I Class, Metro slab, Monorail slab, BEST slab, and Auto fares."""
    if mode in ("WALK", "INTERCHANGE_WALK") or distance_km <= 0.35:
        return 0
    if mode == "LOCAL_RAIL":
        if distance_km <= 10:
            base = 5
        elif distance_km <= 25:
            base = 10
        elif distance_km <= 45:
            base = 15
        elif distance_km <= 65:
            base = 20
        else:
            base = 30
        return int(round(base * 5.0)) if rail_class == "First" else base
    if mode in ("METRO", "MONORAIL"):
        if distance_km <= 3:
            return 10
        if distance_km <= 12:
            return 20
        if distance_km <= 18:
            return 30
        if distance_km <= 24:
            return 40
        if distance_km <= 30:
            return 50
        return 60
    if mode == "BEST_BUS":
        if distance_km <= 5:
            return 6
        if distance_km <= 10:
            return 13
        if distance_km <= 15:
            return 19
        return 25
    if distance_km <= 1.5:
        return 23
    return int(round(23 + (distance_km - 1.5) * 15.33))


def search_place_suggestions(query: str) -> list[str]:
    q = query.strip().lower()
    matches: list[str] = []
    for name in POPULAR_MUMBAI_PLACES:
        if not q or q in name.lower():
            matches.append(name)
    for st_name in STATIONS:
        if not q or q in st_name.lower():
            matches.append(f"{st_name} Station")
    if len(q) >= 3:
        try:
            r = requests.get(
                "https://photon.komoot.io/api/",
                params={"q": f"{query} Mumbai", "lat": 19.0760, "lon": 72.8777, "limit": 6},
                headers={"User-Agent": "PravasMaaS/2.0"},
                timeout=3,
            )
            if r.status_code == 200:
                for feat in r.json().get("features", []):
                    lon_v, lat_v = feat["geometry"]["coordinates"]
                    if 18.70 <= lat_v <= 20.10 and 72.65 <= lon_v <= 73.60:
                        props = feat.get("properties", {})
                        lbl = props.get("name")
                        sub = props.get("suburb") or props.get("city")
                        if lbl:
                            full = f"{lbl} ({sub})" if sub and sub.lower() not in lbl.lower() else lbl
                            if full not in matches:
                                matches.append(full)
        except Exception:
            pass
    return matches[:12]


def resolve_mumbai_place(query: str) -> dict:
    q_clean = query.strip()
    if "," in q_clean:
        parts = [p.strip() for p in q_clean.split(",")]
        if len(parts) == 2:
            try:
                lat_v, lon_v = float(parts[0]), float(parts[1])
                if 18.7 <= lat_v <= 20.1 and 72.6 <= lon_v <= 73.6:
                    return {
                        "name": f"Current GPS ({lat_v:.4f}, {lon_v:.4f})",
                        "lat": lat_v,
                        "lon": lon_v,
                        "is_station": False,
                    }
            except ValueError:
                pass

    for name, (lat_v, lon_v) in POPULAR_MUMBAI_PLACES.items():
        if q_clean.lower() == name.lower():
            return {"name": name, "lat": lat_v, "lon": lon_v, "is_station": False}

    st_key = q_clean.replace(" Station", "").strip()
    for st_name, info in STATIONS.items():
        if st_key.lower() == st_name.lower():
            return {"name": st_name, "lat": info["lat"], "lon": info["lon"], "is_station": True}

    try:
        r = requests.get(
            "https://photon.komoot.io/api/",
            params={"q": f"{q_clean} Mumbai", "lat": 19.0760, "lon": 72.8777, "limit": 3},
            headers={"User-Agent": "PravasMaaS/2.0"},
            timeout=5,
        )
        if r.status_code == 200:
            for feat in r.json().get("features", []):
                lon_v, lat_v = feat["geometry"]["coordinates"]
                if 18.70 <= lat_v <= 20.10 and 72.65 <= lon_v <= 73.60:
                    props = feat.get("properties", {})
                    lbl = props.get("name") or q_clean
                    sub = props.get("suburb") or ""
                    full = f"{lbl} ({sub})" if sub and sub.lower() not in lbl.lower() else lbl
                    return {"name": full, "lat": float(lat_v), "lon": float(lon_v), "is_station": False}
    except Exception:
        pass

    return {"name": q_clean or "Lower Parel", "lat": 18.9953, "lon": 72.8300, "is_station": False}


def get_osrm_road_route(lat1: float, lon1: float, lat2: float, lon2: float) -> dict:
    url = f"https://router.project-osrm.org/route/v1/driving/{lon1},{lat1};{lon2},{lat2}?overview=full&geometries=geojson"
    try:
        r = requests.get(url, timeout=5)
        if r.status_code == 200:
            data = r.json()
            if data.get("routes"):
                rt = data["routes"][0]
                coords = [[pt[1], pt[0]] for pt in rt["geometry"]["coordinates"]]
                dist_km = round(rt["distance"] / 1000.0, 2)
                bus_mins = round((dist_km / 18.5) * 60.0, 1)
                walk_mins = round((dist_km / 4.8) * 60.0, 1)
                return {
                    "coords": coords,
                    "dist_km": dist_km,
                    "bus_mins": max(4.0, bus_mins),
                    "walk_mins": max(3.0, walk_mins),
                }
    except Exception:
        pass
    dist_km = round(haversine_km(lat1, lon1, lat2, lon2) * 1.25, 2)
    return {
        "coords": [[lat1, lon1], [lat2, lon2]],
        "dist_km": dist_km,
        "bus_mins": max(4.0, round((dist_km / 18.5) * 60.0, 1)),
        "walk_mins": max(3.0, round((dist_km / 4.8) * 60.0, 1)),
    }


def _normalize_mode_type(raw_mode: str, line_name: str) -> str:
    rm = (raw_mode or "").upper()
    ln = (line_name or "").upper()
    if "MONORAIL" in rm or "MONORAIL" in ln:
        return "MONORAIL"
    if "METRO" in rm or "METRO" in ln:
        return "METRO"
    return "LOCAL_RAIL"


def _build_filtered_graph(allowed_modes: set[str], is_raining: bool) -> dict[str, list[dict]]:
    adj: dict[str, list[dict]] = {st: [] for st in STATIONS}
    speed_kmh = {"LOCAL_RAIL": 38.0, "METRO": 33.0, "MONORAIL": 28.0}

    for line_name, mode_type, _, seq in CORRIDOR_SEQUENCES:
        norm_mode = _normalize_mode_type(mode_type, line_name)
        if norm_mode not in allowed_modes:
            continue
        v_kmh = speed_kmh.get(norm_mode, 33.0)
        for i in range(len(seq) - 1):
            u, v = seq[i], seq[i + 1]
            if u in adj and v in adj:
                dist = round(haversine_km(STATIONS[u]["lat"], STATIONS[u]["lon"], STATIONS[v]["lat"], STATIONS[v]["lon"]) * 1.12, 2)
                mins = round(max(1.8, (dist / v_kmh) * 60.0 + 0.55), 2)
                if is_raining and norm_mode == "LOCAL_RAIL":
                    mins += 1.5
                adj[u].append({"to": v, "line": line_name, "mode": norm_mode, "base_mins": mins, "dist_km": dist})
                adj[v].append({"to": u, "line": line_name, "mode": norm_mode, "base_mins": mins, "dist_km": dist})

    for u, v, walk_mins, label in INTERCHANGES:
        if u in adj and v in adj:
            dist = round(haversine_km(STATIONS[u]["lat"], STATIONS[u]["lon"], STATIONS[v]["lat"], STATIONS[v]["lon"]), 2)
            adj[u].append({"to": v, "line": label, "mode": "INTERCHANGE_WALK", "base_mins": float(walk_mins), "dist_km": dist})
            adj[v].append({"to": u, "line": label, "mode": "INTERCHANGE_WALK", "base_mins": float(walk_mins), "dist_km": dist})

    return adj


def _find_candidate_hubs(pt: dict, allowed_modes: set[str], k: int = 3) -> list[tuple[str, dict]]:
    scored = []
    for st, info in STATIONS.items():
        st_modes = {_normalize_mode_type("", ln) for ln in info.get("lines", [])}
        if allowed_modes and not (st_modes & allowed_modes):
            continue
        d = haversine_km(pt["lat"], pt["lon"], info["lat"], info["lon"])
        scored.append((d, st))
    scored.sort(key=lambda x: x[0])

    hubs: list[tuple[str, dict]] = []
    for _, st in scored[:k]:
        if pt.get("is_station") and st == pt["name"]:
            hubs.append((st, {"coords": [], "dist_km": 0.0, "bus_mins": 0.0, "walk_mins": 0.0}))
        else:
            road = get_osrm_road_route(pt["lat"], pt["lon"], STATIONS[st]["lat"], STATIONS[st]["lon"])
            hubs.append((st, road))
    return hubs


def _dijkstra_path(adj: dict, start_st: str, end_st: str, criterion: str, rail_class: str) -> list[dict] | None:
    counter = 0
    pq = [(0.0, counter, start_st, None, [])]
    best: dict[tuple[str, str | None], float] = {}

    while pq:
        cost, _, u, prev_line, path = heapq.heappop(pq)
        state = (u, prev_line)
        if state in best and best[state] <= cost:
            continue
        best[state] = cost

        if u == end_st:
            return path

        for edge in adj.get(u, []):
            v = edge["to"]
            is_transfer = prev_line is not None and edge["line"] != prev_line
            fare_est = calculate_mumbai_leg_fare(edge["mode"], edge["dist_km"], rail_class=rail_class)

            if criterion == "Cheapest":
                step_w = float(fare_est) + (edge["dist_km"] * 0.15) + (2.0 if is_transfer else 0.0)
            elif criterion == "Least walking":
                walk_pen = 50.0 if edge["mode"] == "INTERCHANGE_WALK" else (20.0 if is_transfer else 0.0)
                step_w = edge["base_mins"] + walk_pen
            else:  # Fastest
                step_w = edge["base_mins"] + (4.5 if is_transfer else 0.0)

            counter += 1
            heapq.heappush(pq, (cost + step_w, counter, v, edge["line"], path + [{"from": u, **edge}]))

    return None


def _next_train_backup_str(depart_dt: datetime, mode: str, line_name: str) -> tuple[str, str, str]:
    headway = 4 if "Western" in line_name or "Central" in line_name or "Metro Line 1" in line_name else 7
    if mode == "MONORAIL":
        headway = 15
    elif mode == "BEST_BUS":
        headway = 10

    st_off = sum(ord(c) for c in line_name) % headway
    board_dt = depart_dt + timedelta(minutes=st_off + 2)
    backup_dt = board_dt + timedelta(minutes=headway)

    if mode == "LOCAL_RAIL":
        pf = "Platform 1 / 2 (Slow)" if "Line" in line_name else "Platform 3 / 4"
    elif mode == "METRO":
        pf = "Elevated Concourse • Platform 1"
    elif mode == "MONORAIL":
        pf = "Monorail Level 2 • Bay 1"
    else:
        pf = "BEST Bus Stop Bay A"

    return board_dt.strftime("%I:%M %p"), backup_dt.strftime("%I:%M %p"), pf


def _route_signature(plan: dict) -> tuple:
    return tuple((l["title"], l["instruction"], l["fare_per_pax"]) for l in plan["legs"])


def plan_multimodal_journey(
    orig_pt: dict,
    dest_pt: dict,
    selected_modes: list[str],
    depart_dt: datetime,
    is_raining: bool,
    rail_class: str,
    passengers: int,
    ml_predictor,
) -> dict[str, dict]:
    """
    Plans distinct journey options across chosen modes ('Local', 'BEST Bus', 'Metro',
    'Monorail', 'Walking') for 'Fastest', 'Cheapest', and 'Least walking'.
    """
    mode_map = {"Local": "LOCAL_RAIL", "Metro": "METRO", "Monorail": "MONORAIL"}
    allowed_graph_modes = {mode_map[m] for m in selected_modes if m in mode_map}
    allow_best = "BEST Bus" in selected_modes
    allow_walk = "Walking" in selected_modes or True

    hour = depart_dt.hour
    rain_mm = 38.0 if is_raining else 0.0
    high_tide = 1 if is_raining else 0

    all_candidates: list[dict] = []

    if allowed_graph_modes:
        orig_hubs = _find_candidate_hubs(orig_pt, allowed_graph_modes, k=3)
        dest_hubs = _find_candidate_hubs(dest_pt, allowed_graph_modes, k=3)

        for crit_pass in ["Fastest", "Cheapest", "Least walking"]:
            adj = _build_filtered_graph(allowed_graph_modes, is_raining)
            for st_a, road_a in orig_hubs:
                for st_b, road_b in dest_hubs:
                    if st_a == st_b:
                        continue
                    edges = _dijkstra_path(adj, st_a, st_b, crit_pass, rail_class)
                    if not edges:
                        continue

                    use_bus_a = allow_best and road_a["dist_km"] > 1.5 and crit_pass != "Cheapest"
                    acc_a_mins = road_a["bus_mins"] if use_bus_a else road_a["walk_mins"]
                    acc_a_fare = calculate_mumbai_leg_fare("BEST_BUS", road_a["dist_km"]) if use_bus_a else 0
                    acc_a_mode = "BEST Bus Feeder" if use_bus_a else "Walk"

                    use_bus_b = allow_best and road_b["dist_km"] > 1.5 and crit_pass != "Cheapest"
                    acc_b_mins = road_b["bus_mins"] if use_bus_b else road_b["walk_mins"]
                    acc_b_fare = calculate_mumbai_leg_fare("BEST_BUS", road_b["dist_km"]) if use_bus_b else 0
                    acc_b_mode = "BEST Bus Feeder" if use_bus_b else "Walk"

                    walk_km = (0.0 if use_bus_a else road_a["dist_km"]) + (0.0 if use_bus_b else road_b["dist_km"])

                    grouped: list[dict] = []
                    curr = {
                        "line": edges[0]["line"],
                        "mode": edges[0]["mode"],
                        "start": edges[0]["from"],
                        "end": edges[0]["to"],
                        "mins": edges[0]["base_mins"],
                        "dist": edges[0]["dist_km"],
                        "stops": 1,
                    }
                    for e in edges[1:]:
                        if e["line"] == curr["line"]:
                            curr["end"] = e["to"]
                            curr["mins"] += e["base_mins"]
                            curr["dist"] += e["dist_km"]
                            curr["stops"] += 1
                        else:
                            grouped.append(curr)
                            curr = {
                                "line": e["line"],
                                "mode": e["mode"],
                                "start": e["from"],
                                "end": e["to"],
                                "mins": e["base_mins"],
                                "dist": e["dist_km"],
                                "stops": 1,
                            }
                    grouped.append(curr)

                    legs: list[dict] = []
                    total_mins = acc_a_mins
                    total_fare_per_pax = acc_a_fare
                    total_pred_delay = 0.0
                    running_dt = depart_dt

                    if road_a["dist_km"] > 0.05:
                        legs.append({
                            "leg_id": f"Walk/Feeder to {st_a}",
                            "mode": acc_a_mode,
                            "operator": "BEST" if use_bus_a else "Walking",
                            "line": acc_a_mode,
                            "title": f"{acc_a_mode} to {st_a}",
                            "instruction": f"{road_a['dist_km']} km • about {int(round(acc_a_mins))} min",
                            "detail": f"Depart {orig_pt['name']} at {running_dt.strftime('%I:%M %p')} → reach {st_a}",
                            "mins": round(acc_a_mins, 1),
                            "wait_mins": 0,
                            "fare_per_pax": acc_a_fare,
                            "pred_delay": 0.0,
                            "crowd_pct": 30,
                            "crowd_label": "Low crowd",
                            "backup_info": "Continuous walk / frequent feeder",
                        })
                        running_dt += timedelta(minutes=acc_a_mins)

                    changes = max(0, len(grouped) - 1)
                    for seg in grouped:
                        if seg["mode"] == "INTERCHANGE_WALK":
                            walk_km += seg["dist"]
                            total_mins += seg["mins"]
                            legs.append({
                                "leg_id": f"Interchange {seg['start']} → {seg['end']}",
                                "mode": "Walk",
                                "operator": "Walking",
                                "line": seg["line"],
                                "title": f"Transfer: {seg['start']} → {seg['end']}",
                                "instruction": f"{seg['line']} • {int(round(seg['mins']))} min walk",
                                "detail": "Follow station skywalk / FOB signage",
                                "mins": round(seg["mins"], 1),
                                "wait_mins": 0,
                                "fare_per_pax": 0,
                                "pred_delay": 0.0,
                                "crowd_pct": 45,
                                "crowd_label": "Moderate crowd",
                                "backup_info": "Pedestrian walkway",
                            })
                            running_dt += timedelta(minutes=seg["mins"])
                            continue

                        wait_m = 4
                        delay_m, crowd_pct = ml_predictor(seg["start"], seg["mode"], hour, rain_mm, high_tide)
                        leg_fare = calculate_mumbai_leg_fare(seg["mode"], seg["dist"], rail_class=rail_class)
                        board_t, backup_t, pf_info = _next_train_backup_str(running_dt, seg["mode"], seg["line"])

                        crowd_lbl = "High crowd" if crowd_pct >= 72 else ("Medium crowd" if crowd_pct >= 48 else "Low crowd")
                        op_name = "Mumbai Local" if seg["mode"] == "LOCAL_RAIL" else ("Metro" if seg["mode"] == "METRO" else "Monorail")

                        legs.append({
                            "leg_id": f"{seg['line']}: {seg['start']} → {seg['end']} (₹{leg_fare})",
                            "mode": op_name,
                            "operator": op_name,
                            "line": seg["line"],
                            "title": seg["line"],
                            "instruction": f"Board at {seg['start']} ({pf_info}) → get off at {seg['end']}",
                            "detail": f"{seg['stops']} stops • {int(round(seg['mins']))} min ride + {wait_m} min wait • ₹{leg_fare}",
                            "mins": round(seg["mins"] + wait_m + delay_m, 1),
                            "wait_mins": wait_m,
                            "fare_per_pax": leg_fare,
                            "pred_delay": delay_m,
                            "crowd_pct": crowd_pct,
                            "crowd_label": f"{crowd_lbl} ({crowd_pct}%)",
                            "backup_info": f"Next train/service backup: {backup_t} (if {board_t} missed)",
                        })
                        total_mins += seg["mins"] + wait_m + delay_m
                        total_fare_per_pax += leg_fare
                        total_pred_delay += delay_m
                        running_dt += timedelta(minutes=seg["mins"] + wait_m + delay_m)

                    if road_b["dist_km"] > 0.05:
                        legs.append({
                            "leg_id": f"Walk/Feeder to {dest_pt['name']}",
                            "mode": acc_b_mode,
                            "operator": "BEST" if use_bus_b else "Walking",
                            "line": acc_b_mode,
                            "title": f"{acc_b_mode} to {dest_pt['name']}",
                            "instruction": f"{road_b['dist_km']} km • about {int(round(acc_b_mins))} min",
                            "detail": f"Arrive {dest_pt['name']} around {(running_dt + timedelta(minutes=acc_b_mins)).strftime('%I:%M %p')}",
                            "mins": round(acc_b_mins, 1),
                            "wait_mins": 0,
                            "fare_per_pax": acc_b_fare,
                            "pred_delay": 0.0,
                            "crowd_pct": 30,
                            "crowd_label": "Low crowd",
                            "backup_info": "Continuous walk / frequent feeder",
                        })
                        total_mins += acc_b_mins
                        total_fare_per_pax += acc_b_fare

                    coords = []
                    if road_a["coords"]:
                        coords.extend(road_a["coords"])
                    else:
                        coords.append([orig_pt["lat"], orig_pt["lon"]])
                    for e in edges:
                        coords.append([STATIONS[e["to"]]["lat"], STATIONS[e["to"]]["lon"]])
                    if road_b["coords"]:
                        coords.extend(road_b["coords"])
                    else:
                        coords.append([dest_pt["lat"], dest_pt["lon"]])

                    avg_crowd_pct = int(round(sum(l["crowd_pct"] for l in legs) / max(1, len(legs))))
                    avg_crowd_lbl = "High" if avg_crowd_pct >= 72 else ("Medium" if avg_crowd_pct >= 48 else "Low")

                    all_candidates.append({
                        "total_mins": int(round(total_mins)),
                        "fare_per_pax": total_fare_per_pax,
                        "total_fare": total_fare_per_pax * passengers,
                        "walk_km": round(walk_km, 1),
                        "changes": changes,
                        "crowd_label": avg_crowd_lbl,
                        "pred_delay": round(total_pred_delay, 1),
                        "legs": legs,
                        "coords": coords,
                    })

    if allow_best:
        road = get_osrm_road_route(orig_pt["lat"], orig_pt["lon"], dest_pt["lat"], dest_pt["lon"])
        bus_delay, bus_crowd = ml_predictor("Andheri", "BEST_BUS", hour, rain_mm, high_tide)
        bus_fare = calculate_mumbai_leg_fare("BEST_BUS", road["dist_km"])
        wait_m = 6
        total_bus_mins = int(round(road["bus_mins"] + wait_m + bus_delay))
        board_t, backup_t, pf_info = _next_train_backup_str(depart_dt, "BEST_BUS", "BEST Express")
        crowd_lbl = "High" if bus_crowd >= 72 else ("Medium" if bus_crowd >= 48 else "Low")

        all_candidates.append({
            "total_mins": total_bus_mins,
            "fare_per_pax": bus_fare,
            "total_fare": bus_fare * passengers,
            "walk_km": 0.2,
            "changes": 0,
            "crowd_label": crowd_lbl,
            "pred_delay": bus_delay,
            "legs": [{
                "leg_id": f"BEST Bus: {orig_pt['name']} → {dest_pt['name']} (₹{bus_fare})",
                "mode": "BEST Bus",
                "operator": "BEST Bus",
                "line": "BEST Direct / Express",
                "title": "BEST Bus Corridor",
                "instruction": f"Board at {orig_pt['name']} ({pf_info}) → alight at {dest_pt['name']}",
                "detail": f"{road['dist_km']} km road route • {int(round(road['bus_mins']))} min ride + {wait_m} min wait • ₹{bus_fare}",
                "mins": total_bus_mins,
                "wait_mins": wait_m,
                "fare_per_pax": bus_fare,
                "pred_delay": bus_delay,
                "crowd_pct": bus_crowd,
                "crowd_label": f"{crowd_lbl} crowd ({bus_crowd}%)",
                "backup_info": f"Next bus backup: {backup_t} (if {board_t} missed)",
            }],
            "coords": road["coords"],
        })

    if not all_candidates and allow_walk:
        road = get_osrm_road_route(orig_pt["lat"], orig_pt["lon"], dest_pt["lat"], dest_pt["lon"])
        w_mins = int(round(road["walk_mins"]))
        all_candidates.append({
            "total_mins": w_mins,
            "fare_per_pax": 0,
            "total_fare": 0,
            "walk_km": road["dist_km"],
            "changes": 0,
            "crowd_label": "Low",
            "pred_delay": 0.0,
            "legs": [{
                "leg_id": f"Walk: {orig_pt['name']} → {dest_pt['name']} (₹0)",
                "mode": "Walking",
                "operator": "Walking",
                "line": "Pedestrian Walk",
                "title": f"Walk to {dest_pt['name']}",
                "instruction": f"{road['dist_km']} km • about {w_mins} min",
                "detail": "Direct pedestrian route via OSRM",
                "mins": w_mins,
                "wait_mins": 0,
                "fare_per_pax": 0,
                "pred_delay": 0.0,
                "crowd_pct": 20,
                "crowd_label": "Low crowd (20%)",
                "backup_info": "Direct walk",
            }],
            "coords": road["coords"],
        })

    by_fastest = sorted(all_candidates, key=lambda x: (x["total_mins"], x["fare_per_pax"], x["walk_km"]))
    by_cheapest = sorted(all_candidates, key=lambda x: (x["fare_per_pax"], x["total_mins"], x["walk_km"]))
    by_least_walk = sorted(all_candidates, key=lambda x: (x["walk_km"], x["changes"], x["total_mins"]))

    def _pick_distinct(ranked: list[dict], used_sigs: set[tuple]) -> dict:
        for cand in ranked:
            sig = _route_signature(cand)
            if sig not in used_sigs:
                used_sigs.add(sig)
                return cand
        return ranked[0]

    used: set[tuple] = set()
    fastest_plan = _pick_distinct(by_fastest, used)
    cheapest_plan = _pick_distinct(by_cheapest, used)
    least_walk_plan = _pick_distinct(by_least_walk, used)

    return {
        "Fastest": fastest_plan,
        "Cheapest": cheapest_plan,
        "Least walking": least_walk_plan,
    }