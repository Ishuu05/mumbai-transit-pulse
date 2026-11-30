import io
import json
import os
import uuid
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
import qrcode

BOOKINGS_FILE = "pravas_bookings.json"

def load_bookings() -> list[dict]:
    if os.path.exists(BOOKINGS_FILE):
        try:
            with open(BOOKINGS_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return []

def save_booking(record: dict) -> dict:
    bookings = load_bookings()
    bookings.insert(0, record)
    with open(BOOKINGS_FILE, "w", encoding="utf-8") as f:
        json.dump(bookings[:200], f, indent=2)
    return record

def generate_qr_bytes(payload_dict: dict) -> bytes:
    qr = qrcode.QRCode(version=1, error_correction=qrcode.constants.ERROR_CORRECT_M, box_size=8, border=2)
    qr.add_data(json.dumps(payload_dict, separators=(",", ":")))
    qr.make(fit=True)
    img = qr.make_image(fill_color="#0f172a", back_color="#ffffff").convert("RGB")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()

def calculate_monthly_pass_price(
    mode: str,
    distance_km: float = 15.0,
    rail_class: str = "Second",
    bus_pass_type: str = "BEST AC All-Route Monthly Pass",
) -> int:
    if mode == "Mumbai Local":
        if distance_km <= 10:
            base_ii = 100
        elif distance_km <= 20:
            base_ii = 185
        elif distance_km <= 35:
            base_ii = 280
        elif distance_km <= 50:
            base_ii = 365
        else:
            base_ii = 450
        return int(round(base_ii * 3.22)) if rail_class == "First" else base_ii

    if mode == "Metro":
        if distance_km <= 5:
            return 400
        if distance_km <= 12:
            return 750
        if distance_km <= 20:
            return 1100
        return 1400

    if mode == "Monorail":
        return 350 if distance_km <= 8 else 650

    if mode == "BEST Bus":
        return 1250 if "AC" in bus_pass_type else 750

    return 450

def create_ticket_booking(
    booking_kind: str,
    origin: str,
    destination: str,
    legs: list[dict],
    total_fare_inr: int,
    passengers: int,
    passenger_name: str,
    mobile_number: str,
    rail_class: str = "Second",
    valid_days: int = 1,
    start_date_str: str | None = None,
) -> dict:
    now_ist = datetime.now(ZoneInfo("Asia/Kolkata"))
    start_dt = datetime.strptime(start_date_str, "%Y-%m-%d") if start_date_str else now_ist
    expiry_dt = start_dt + timedelta(days=valid_days)

    prefix = "PASS" if booking_kind == "Monthly Pass" else "TKT"
    booking_id = f"{prefix}-{uuid.uuid4().hex[:8].upper()}"

    operators = sorted(list({leg.get("mode", "MMR Transit") for leg in legs}))
    record = {
        "booking_id": booking_id,
        "booking_kind": booking_kind,
        "origin": origin,
        "destination": destination,
        "operators": operators,
        "legs": legs,
        "passengers": passengers,
        "rail_class": rail_class,
        "total_fare_inr": total_fare_inr,
        "passenger_name": passenger_name.strip() or "Commuter",
        "mobile_number": mobile_number.strip() or "N/A",
        "issued_at": now_ist.strftime("%d %b %Y, %I:%M %p IST"),
        "valid_from": start_dt.strftime("%d %b %Y"),
        "valid_until": expiry_dt.strftime("%d %b %Y"),
    }
    return save_booking(record)