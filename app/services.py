"""Business logic for scheduling, availability, codes, formatting, and WhatsApp links."""

from __future__ import annotations

import re
import sqlite3
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import quote


def format_cop(amount: int) -> str:
    """Format an integer amount in Colombian Pesos (e.g., $45.000 COP)."""
    return f"${amount:,}".replace(",", ".") + " COP"


def time_to_minutes(hhmm: str) -> int:
    """Convert HH:MM string to minutes since midnight."""
    parts = hhmm.strip().split(":")
    return int(parts[0]) * 60 + int(parts[1])


def minutes_to_time(total_minutes: int) -> str:
    """Convert minutes since midnight to HH:MM string."""
    hours = total_minutes // 60
    minutes = total_minutes % 60
    return f"{hours:02d}:{minutes:02d}"


def format_time_12h(hhmm: str) -> str:
    """Convert HH:MM (24h) to readable 12-hour format (e.g., 04:30 PM)."""
    dt = datetime.strptime(hhmm, "%H:%M")
    return dt.strftime("%I:%M %p")


def normalize_phone(phone: str, default_country_code: str = "57") -> str:
    """Strip non-digits and ensure Colombian country code when 10-digit mobile."""
    digits = re.sub(r"\D", "", phone or "")
    if len(digits) == 10 and digits.startswith("3"):
        return f"{default_country_code}{digits}"
    return digits


def get_settings_dict(conn: sqlite3.Connection) -> Dict[str, str]:
    """Return all application settings as a dictionary."""
    rows = conn.execute("SELECT key, value FROM settings").fetchall()
    return {row["key"]: row["value"] for row in rows}


def generate_next_code(conn: sqlite3.Connection, table: str, prefix: str) -> str:
    """Generate sequential code like WL-001 or WL-P001."""
    rows = conn.execute(f"SELECT code FROM {table}").fetchall()
    max_num = 0
    pattern = re.compile(rf"^{re.escape(prefix)}(\d+)$")
    for row in rows:
        match = pattern.match(row["code"])
        if match:
            max_num = max(max_num, int(match.group(1)))
    return f"{prefix}{max_num + 1:03d}"


def _get_busy_intervals(conn: sqlite3.Connection, date_str: str) -> List[Tuple[int, int]]:
    """Collect busy [start, end) intervals in minutes for appointments and blocked slots."""
    busy: List[Tuple[int, int]] = []

    appts = conn.execute(
        """
        SELECT start_time, end_time FROM appointments
        WHERE date = ? AND status != 'Cancelado'
        """,
        (date_str,),
    ).fetchall()
    for row in appts:
        busy.append((time_to_minutes(row["start_time"]), time_to_minutes(row["end_time"])))

    blocks = conn.execute(
        """
        SELECT start_time, end_time FROM blocked_slots
        WHERE date = ?
        """,
        (date_str,),
    ).fetchall()
    for row in blocks:
        busy.append((time_to_minutes(row["start_time"]), time_to_minutes(row["end_time"])))

    return busy


def compute_available_slots(
    conn: sqlite3.Connection,
    date_str: str,
    duration_min: int,
) -> List[Dict[str, str]]:
    """Calculate available start slots on a given date for a service duration."""
    settings = get_settings_dict(conn)
    open_min = time_to_minutes(settings.get("open_hour", "09:00"))
    close_min = time_to_minutes(settings.get("close_hour", "20:00"))
    step_min = max(15, int(settings.get("slot_step_minutes", "30")))

    now = datetime.now()
    today_str = now.strftime("%Y-%m-%d")

    if date_str < today_str:
        return []

    min_allowed_start = open_min
    if date_str == today_str:
        current_min = now.hour * 60 + now.minute + 15
        min_allowed_start = max(open_min, current_min)

    busy = _get_busy_intervals(conn, date_str)
    slots: List[Dict[str, str]] = []

    cursor = open_min
    while cursor + duration_min <= close_min:
        if cursor >= min_allowed_start:
            slot_end = cursor + duration_min
            overlaps = any(cursor < b_end and slot_end > b_start for b_start, b_end in busy)
            if not overlaps:
                start_hhmm = minutes_to_time(cursor)
                end_hhmm = minutes_to_time(slot_end)
                slots.append(
                    {
                        "start": start_hhmm,
                        "end": end_hhmm,
                        "label": format_time_12h(start_hhmm),
                    }
                )
        cursor += step_min

    return slots


def is_slot_available(
    conn: sqlite3.Connection,
    date_str: str,
    start_time: str,
    duration_min: int,
) -> bool:
    """Verify if a specific date and start time is available."""
    slots = compute_available_slots(conn, date_str, duration_min)
    return any(slot["start"] == start_time for slot in slots)


def find_next_available_day(
    conn: sqlite3.Connection,
    from_date_str: str,
    duration_min: int,
    max_days: int = 14,
) -> Optional[Dict[str, Any]]:
    """Find the earliest subsequent date with at least one open slot."""
    try:
        base_date = datetime.strptime(from_date_str, "%Y-%m-%d").date()
    except ValueError:
        base_date = datetime.now().date()

    today = datetime.now().date()
    if base_date < today:
        base_date = today

    for offset in range(1, max_days + 1):
        candidate = (base_date + timedelta(days=offset)).strftime("%Y-%m-%d")
        slots = compute_available_slots(conn, candidate, duration_min)
        if slots:
            return {
                "date": candidate,
                "slots": slots,
            }
    return None


def build_whatsapp_url(phone_number: str, message: str) -> str:
    """Create an official wa.me deep link with URL-encoded message."""
    clean_phone = normalize_phone(phone_number)
    return f"https://wa.me/{clean_phone}?text={quote(message, safe='')}"


def build_appointment_whatsapp_message(
    appt: Dict[str, Any],
    order: Optional[Dict[str, Any]] = None,
) -> str:
    """Format a polished WhatsApp confirmation message for a booking."""
    lines = [
        "*WHITE LION BARBERÍA & CARE*",
        "_Más que cuidado, es actitud._",
        "",
        "Hola equipo *White Lion*, confirmo mi reserva:",
        f"• *Código de turno:* {appt['code']}",
        f"• *Cliente:* {appt['customer_name']}",
        f"• *Teléfono:* {appt['customer_phone']}",
        f"• *Servicio:* {appt['service_name']} ({appt['duration_min']} min)",
        f"• *Fecha:* {appt['date']}",
        f"• *Hora:* {format_time_12h(appt['start_time'])}",
    ]
    total_cop = int(appt["service_price_cop"])

    if order and order.get("items"):
        lines.append("• *Productos adicionales:*")
        for item in order["items"]:
            lines.append(
                f"   - {item['name']} x{item['quantity']} ({format_cop(item['subtotal_cop'])})"
            )
        total_cop += int(order["total_cop"])

    if appt.get("notes"):
        lines.append(f"• *Notas:* {appt['notes']}")

    lines.extend(
        [
            f"• *Total a pagar:* {format_cop(total_cop)}",
            "",
            "_Tradición · Disciplina · Estilo_",
        ]
    )
    return "\n".join(lines)


def build_order_whatsapp_message(order: Dict[str, Any]) -> str:
    """Format a polished WhatsApp confirmation message for a product order."""
    lines = [
        "*WHITE LION BARBERÍA & CARE*",
        "_Cuida tu esencia._",
        "",
        "Hola equipo *White Lion*, realizo el siguiente pedido:",
        f"• *Código de pedido:* {order['code']}",
        f"• *Cliente:* {order['customer_name']}",
        f"• *Teléfono:* {order['customer_phone']}",
        f"• *Entrega:* {order['delivery_type']}",
        "• *Detalle del pedido:*",
    ]
    for item in order["items"]:
        lines.append(
            f"   - {item['name']} x{item['quantity']} ({format_cop(item['subtotal_cop'])})"
        )

    if order.get("notes"):
        lines.append(f"• *Notas:* {order['notes']}")

    lines.extend(
        [
            f"• *Total a pagar:* {format_cop(order['total_cop'])}",
            "",
            "_Más que cuidado, es actitud._",
        ]
    )
    return "\n".join(lines)


def build_admin_reminder_message(appt: Dict[str, Any]) -> str:
    """Format a 1-tap WhatsApp reminder/confirmation sent by the barber to the client."""
    lines = [
        f"Hola *{appt['customer_name']}*, te saludamos de *White Lion Barbería & Care* 🦁",
        "",
        f"Confirmamos/recordamos tu turno *{appt['code']}*:",
        f"• *Servicio:* {appt['service_name']}",
        f"• *Fecha:* {appt['date']}",
        f"• *Hora:* {format_time_12h(appt['start_time'])}",
        f"• *Valor servicio:* {format_cop(appt['service_price_cop'])}",
        "",
        "Te esperamos 5 minutos antes. _Tradición · Disciplina · Estilo._",
    ]
    return "\n".join(lines)


def build_admin_call_next_message(appt: Dict[str, Any]) -> str:
    """Format an immediate WhatsApp call-up message ('Llamar / Avisar que ya sigue')."""
    lines = [
        f"¡Hola *{appt['customer_name']}*! Tu turno *{appt['code']}* en *White Lion* ya está listo 🦁💈",
        "",
        f"• *Servicio:* {appt['service_name']}",
        f"• *Hora programada:* {format_time_12h(appt['start_time'])}",
        "",
        "Ya puedes pasar a la silla. ¡Te esperamos!",
        "_Más que cuidado, es actitud._",
    ]
    return "\n".join(lines)

