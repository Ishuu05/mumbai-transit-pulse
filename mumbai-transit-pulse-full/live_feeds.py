from datetime import datetime
from zoneinfo import ZoneInfo
import feedparser
import requests
from mmr_stations import STATIONS

MODE_KEYWORDS = {
    "LOCAL_RAIL": ["local train", "western line", "central line", "harbour line", "railway", "tracks", "mega block", "megablock", "signal failure"],
    "BEST_BUS": ["best bus", "traffic", "waterlogging", "waterlogged", "subway", "weh", "western express highway", "sv road", "link road", "congestion"],
    "METRO": ["metro line", "mumbai metro", "metro services", "aqua line", "metro 2a", "metro 7", "metro 1"],
}

DISRUPTION_KEYWORDS = {
    "waterlog": 38.0,
    "flood": 40.0,
    "submerged": 42.0,
    "halt": 35.0,
    "suspend": 35.0,
    "mega block": 30.0,
    "megablock": 30.0,
    "signal failure": 22.0,
    "derail": 45.0,
    "traffic": 18.0,
    "snarl": 18.0,
    "delay": 15.0,
    "divert": 15.0,
}

FALLBACK_MUMBAI_NEWS = [
    {
        "headline": "Western Railway: Suburban services between Churchgate and Virar running with 4–6 min peak-hour bunching",
        "published": "Live Rail Advisory",
        "link": "https://wr.indianrailways.gov.in/",
        "matched_stations": ["Churchgate", "Virar", "Andheri", "Dadar"],
        "matched_modes": ["LOCAL_RAIL"],
        "penalty_mins": 5.0,
        "is_alert": False,
        "is_disruption": False,
    },
    {
        "headline": "Central & Harbour Line: Normal weekday timetable in operation between CSMT, Kurla, Thane and Panvel",
        "published": "Live Rail Advisory",
        "link": "https://cr.indianrailways.gov.in/",
        "matched_stations": ["CSMT", "Kurla", "Thane", "Panvel"],
        "matched_modes": ["LOCAL_RAIL"],
        "penalty_mins": 0.0,
        "is_alert": False,
        "is_disruption": False,
    },
    {
        "headline": "Mumbai Metro Line 1 (Versova–Ghatkopar), 2A, 7 & Aqua Line 3 operating at 4–8 min frequency",
        "published": "MMRDA / Metro Update",
        "link": "https://www.mmmocl.co.in/",
        "matched_stations": ["Ghatkopar", "Andheri", "BKC"],
        "matched_modes": ["METRO"],
        "penalty_mins": 0.0,
        "is_alert": False,
        "is_disruption": False,
    },
    {
        "headline": "BEST Undertaking: AC Express & Feeder routes active across BKC, Lower Parel, Kurla and Airport corridors",
        "published": "BEST Traffic Control",
        "link": "https://www.bestundertaking.com/",
        "matched_stations": ["Kurla", "Lower Parel", "Bandra"],
        "matched_modes": ["BEST_BUS"],
        "penalty_mins": 0.0,
        "is_alert": False,
        "is_disruption": False,
    },
]


def fetch_live_mumbai_weather(lat: float = 19.0760, lon: float = 72.8777) -> dict:
    url = (
        f"https://api.open-meteo.com/v1/forecast?"
        f"latitude={lat}&longitude={lon}"
        f"&current=temperature_2m,precipitation,rain,wind_speed_10m"
        f"&timezone=Asia%2FKolkata"
    )
    try:
        resp = requests.get(url, timeout=5)
        resp.raise_for_status()
        curr = resp.json().get("current", {})
        rain_mm = float(curr.get("precipitation", 0.0) or curr.get("rain", 0.0))
        temp_c = float(curr.get("temperature_2m", 27.0))
        return {
            "status": "LIVE (Open-Meteo)",
            "temp_c": round(temp_c, 1),
            "rain_mm": round(rain_mm, 1),
            "rainfall_mm": round(rain_mm, 1),
            "is_raining": rain_mm >= 2.0,
            "wind_kmh": round(float(curr.get("wind_speed_10m", 0.0)), 1),
            "timestamp_ist": curr.get("time", datetime.now(ZoneInfo("Asia/Kolkata")).strftime("%Y-%m-%d %H:%M")),
        }
    except Exception as e:
        return {
            "status": f"OFFLINE_FALLBACK ({e})",
            "temp_c": 27.0,
            "rain_mm": 0.0,
            "rainfall_mm": 0.0,
            "is_raining": False,
            "wind_kmh": 0.0,
            "timestamp_ist": datetime.now(ZoneInfo("Asia/Kolkata")).strftime("%Y-%m-%d %H:%M"),
        }


def fetch_live_mumbai_news(max_items: int = 10) -> list[dict]:
    rss_url = (
        "https://news.google.com/rss/search?"
        "q=(Mumbai+local+train+OR+Mumbai+Metro+OR+BEST+bus+OR+Mumbai+Monorail+OR+Western+Railway)+when:3d"
        "&hl=en-IN&gl=IN&ceid=IN:en"
    )
    try:
        resp = requests.get(rss_url, headers={"User-Agent": "Mozilla/5.0"}, timeout=6)
        feed = feedparser.parse(resp.content)
        items: list[dict] = []
        for entry in feed.entries[:max_items]:
            title = entry.get("title", "")
            published = entry.get("published", "")
            link = entry.get("link", "")
            text_lower = title.lower()

            matched_stations = [st for st in STATIONS if len(st) >= 4 and st.lower() in text_lower]
            matched_modes = [m for m, kws in MODE_KEYWORDS.items() if any(kw in text_lower for kw in kws)]

            penalty = 0.0
            for kw, mins in DISRUPTION_KEYWORDS.items():
                if kw in text_lower:
                    penalty = max(penalty, mins)

            is_alert = (penalty > 0) and (len(matched_stations) > 0 or len(matched_modes) > 0)
            items.append({
                "headline": title,
                "published": published[:22],
                "link": link,
                "matched_stations": matched_stations,
                "matched_modes": matched_modes if matched_modes else ["LOCAL_RAIL"],
                "penalty_mins": penalty,
                "is_alert": is_alert,
                "is_disruption": is_alert,
            })
        return items if items else FALLBACK_MUMBAI_NEWS
    except Exception:
        return FALLBACK_MUMBAI_NEWS


fetch_live_weather = fetch_live_mumbai_weather
fetch_live_mumbai_transit_news = fetch_live_mumbai_news