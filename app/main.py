"""FastAPI application entrypoint and REST/HTML routes for White Lion."""

from __future__ import annotations

import json
import re
import secrets
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

import aiofiles
from fastapi import Cookie, Depends, FastAPI, File, HTTPException, Query, Request, Response, UploadFile, status
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app.database import UPLOADS_DIR, db_session, init_db
from app.models import (
    AdminLoginRequest,
    AppointmentCreate,
    AppointmentStatusUpdate,
    BlockedSlotCreate,
    MediaAssignRequest,
    OrderCreate,
    OrderStatusUpdate,
    ProductPayload,
    ServicePayload,
    SettingsUpdate,
)
from app.services import (
    build_admin_call_next_message,
    build_admin_reminder_message,
    build_appointment_whatsapp_message,
    build_order_whatsapp_message,
    build_whatsapp_url,
    compute_available_slots,
    find_next_available_day,
    format_cop,
    format_time_12h,
    generate_next_code,
    get_settings_dict,
    is_slot_available,
    minutes_to_time,
    normalize_phone,
    time_to_minutes,
)

BASE_DIR = Path(__file__).resolve().parent.parent
ACTIVE_ADMIN_SESSIONS: set[str] = set()
ADMIN_COOKIE_NAME = "wl_admin_session"


@asynccontextmanager
async def lifespan(_: FastAPI):
    """Initialize SQLite schema and seed data on application startup."""
    init_db()
    yield


app = FastAPI(
    title="White Lion Barbería & Care",
    description="Plataforma de reservas, tienda y gestión para White Lion.",
    version="1.0.0",
    lifespan=lifespan,
)

app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))
templates.env.filters["cop"] = format_cop
templates.env.filters["time12"] = format_time_12h


def _is_admin_authenticated(session_token: Optional[str]) -> bool:
    return bool(session_token and session_token in ACTIVE_ADMIN_SESSIONS)


def require_admin(
    wl_admin_session: Optional[str] = Cookie(default=None, alias=ADMIN_COOKIE_NAME),
) -> str:
    """Dependency protecting admin API routes."""
    if not _is_admin_authenticated(wl_admin_session):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Sesión administrativa requerida.",
        )
    return wl_admin_session


def _list_media_files() -> List[Dict[str, Any]]:
    """List built-in and uploaded images available for assignment."""
    allowed_exts = {".jpg", ".jpeg", ".png", ".webp", ".gif"}
    items: List[Dict[str, Any]] = []
    images_dir = BASE_DIR / "static" / "images"

    if images_dir.exists():
        for file_path in sorted(images_dir.iterdir()):
            if file_path.is_file() and file_path.suffix.lower() in allowed_exts:
                items.append(
                    {
                        "filename": file_path.name,
                        "url": f"/static/images/{file_path.name}",
                        "is_upload": False,
                    }
                )

    if UPLOADS_DIR.exists():
        for file_path in sorted(UPLOADS_DIR.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True):
            if file_path.is_file() and file_path.suffix.lower() in allowed_exts:
                items.append(
                    {
                        "filename": file_path.name,
                        "url": f"/static/images/uploads/{file_path.name}",
                        "is_upload": True,
                    }
                )
    return items


def _serialize_order(row: Any) -> Dict[str, Any]:
    data = dict(row)
    try:
        data["items"] = json.loads(data.get("items_json") or "[]")
    except json.JSONDecodeError:
        data["items"] = []
    return data


def _create_order_tx(
    conn: Any,
    customer_name: str,
    customer_phone: str,
    cart_items: List[Any],
    delivery_type: str,
    notes: str,
    appointment_code: str = "",
) -> Dict[str, Any]:
    """Validate stock, deduct inventory, and insert an order inside an open transaction."""
    resolved_items: List[Dict[str, Any]] = []
    total_cop = 0

    for item in cart_items:
        product = conn.execute(
            "SELECT * FROM products WHERE id = ? AND active = 1",
            (item.product_id,),
        ).fetchone()
        if not product:
            raise HTTPException(
                status_code=404,
                detail=f"Producto ID {item.product_id} no encontrado o inactivo.",
            )
        if product["stock"] < item.quantity:
            raise HTTPException(
                status_code=400,
                detail=f"Stock insuficiente para {product['name']} (disponible: {product['stock']}).",
            )

        subtotal = int(product["price_cop"]) * int(item.quantity)
        total_cop += subtotal
        resolved_items.append(
            {
                "product_id": product["id"],
                "name": product["name"],
                "quantity": item.quantity,
                "unit_price_cop": int(product["price_cop"]),
                "subtotal_cop": subtotal,
            }
        )
        conn.execute(
            "UPDATE products SET stock = stock - ? WHERE id = ?",
            (item.quantity, product["id"]),
        )

    order_code = generate_next_code(conn, "orders", "WL-P")
    now_iso = datetime.now().isoformat(timespec="seconds")
    conn.execute(
        """
        INSERT INTO orders (
            code, customer_name, customer_phone, items_json, total_cop,
            delivery_type, notes, appointment_code, status, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'Pendiente', ?)
        """,
        (
            order_code,
            customer_name.strip(),
            customer_phone.strip(),
            json.dumps(resolved_items, ensure_ascii=False),
            total_cop,
            delivery_type,
            notes.strip(),
            appointment_code,
            now_iso,
        ),
    )

    return {
        "code": order_code,
        "customer_name": customer_name.strip(),
        "customer_phone": customer_phone.strip(),
        "items": resolved_items,
        "total_cop": total_cop,
        "delivery_type": delivery_type,
        "notes": notes.strip(),
        "appointment_code": appointment_code,
        "status": "Pendiente",
        "created_at": now_iso,
    }


# ---------------------------------------------------------------------------
# HTML Page Routes
# ---------------------------------------------------------------------------


@app.get("/", response_class=HTMLResponse)
async def client_portal(request: Request):
    """Render the public White Lion client portal."""
    with db_session() as conn:
        settings = get_settings_dict(conn)
        services = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM services WHERE active = 1 ORDER BY sort_order ASC, id ASC"
            ).fetchall()
        ]
        products = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM products WHERE active = 1 ORDER BY category DESC, id ASC"
            ).fetchall()
        ]

    today_str = datetime.now().strftime("%Y-%m-%d")
    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context={
            "settings": settings,
            "services": services,
            "products": products,
            "today_str": today_str,
        },
    )


@app.get("/admin/login", response_class=HTMLResponse)
async def admin_login_page(
    request: Request,
    wl_admin_session: Optional[str] = Cookie(default=None, alias=ADMIN_COOKIE_NAME),
):
    """Render the PIN login screen or redirect if already authenticated."""
    if _is_admin_authenticated(wl_admin_session):
        return RedirectResponse(url="/admin", status_code=302)

    with db_session() as conn:
        settings = get_settings_dict(conn)
    return templates.TemplateResponse(
        request=request,
        name="admin_login.html",
        context={"settings": settings},
    )


@app.get("/admin", response_class=HTMLResponse)
async def admin_dashboard_page(
    request: Request,
    wl_admin_session: Optional[str] = Cookie(default=None, alias=ADMIN_COOKIE_NAME),
):
    """Render the admin/barber management dashboard."""
    if not _is_admin_authenticated(wl_admin_session):
        return RedirectResponse(url="/admin/login", status_code=302)

    with db_session() as conn:
        settings = get_settings_dict(conn)

    today_str = datetime.now().strftime("%Y-%m-%d")
    return templates.TemplateResponse(
        request=request,
        name="admin.html",
        context={
            "settings": settings,
            "today_str": today_str,
        },
    )


# ---------------------------------------------------------------------------
# Public API Routes
# ---------------------------------------------------------------------------


@app.get("/api/health")
async def health_check():
    """Health check endpoint."""
    return {"status": "ok", "brand": "White Lion"}


@app.get("/api/catalog")
async def get_public_catalog():
    """Return active services, products, and shop config."""
    with db_session() as conn:
        settings = get_settings_dict(conn)
        services = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM services WHERE active = 1 ORDER BY sort_order ASC, id ASC"
            ).fetchall()
        ]
        products = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM products WHERE active = 1 ORDER BY category DESC, id ASC"
            ).fetchall()
        ]
    return {
        "shop_name": settings.get("shop_name", "White Lion"),
        "whatsapp_number": settings.get("whatsapp_number", "573000000000"),
        "services": services,
        "products": products,
    }


@app.get("/api/availability")
async def get_availability(
    date: str = Query(..., pattern=r"^\d{4}-\d{2}-\d{2}$"),
    service_id: int = Query(..., ge=1),
):
    """Calculate available booking slots for a date and service; suggest next day if full."""
    with db_session() as conn:
        service = conn.execute(
            "SELECT * FROM services WHERE id = ? AND active = 1",
            (service_id,),
        ).fetchone()
        if not service:
            raise HTTPException(status_code=404, detail="Servicio no encontrado.")

        slots = compute_available_slots(conn, date, int(service["duration_min"]))
        next_available = None
        if not slots:
            next_available = find_next_available_day(
                conn, date, int(service["duration_min"])
            )

    return {
        "date": date,
        "service": dict(service),
        "slots": slots,
        "next_available": next_available,
    }


@app.post("/api/appointments", status_code=201)
async def create_appointment(payload: AppointmentCreate):
    """Book an appointment (and optional cart products) and return receipt + WhatsApp URL."""
    with db_session() as conn:
        service = conn.execute(
            "SELECT * FROM services WHERE id = ? AND active = 1",
            (payload.service_id,),
        ).fetchone()
        if not service:
            raise HTTPException(status_code=404, detail="El servicio seleccionado no existe.")

        duration_min = int(service["duration_min"])
        if not is_slot_available(conn, payload.date, payload.start_time, duration_min):
            raise HTTPException(
                status_code=409,
                detail="El horario seleccionado ya no está disponible. Por favor elige otro.",
            )

        appt_code = generate_next_code(conn, "appointments", "WL-")
        start_min = time_to_minutes(payload.start_time)
        end_time = minutes_to_time(start_min + duration_min)
        now_iso = datetime.now().isoformat(timespec="seconds")

        linked_order: Optional[Dict[str, Any]] = None
        linked_order_code = ""
        if payload.cart_items:
            linked_order = _create_order_tx(
                conn=conn,
                customer_name=payload.customer_name,
                customer_phone=payload.customer_phone,
                cart_items=payload.cart_items,
                delivery_type="Entregar en la cita",
                notes=f"Incluido con reserva {appt_code}",
                appointment_code=appt_code,
            )
            linked_order_code = linked_order["code"]

        conn.execute(
            """
            INSERT INTO appointments (
                code, customer_name, customer_phone, service_id, service_name,
                service_price_cop, duration_min, date, start_time, end_time,
                status, notes, linked_order_code, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'Pendiente', ?, ?, ?)
            """,
            (
                appt_code,
                payload.customer_name.strip(),
                payload.customer_phone.strip(),
                service["id"],
                service["name"],
                int(service["price_cop"]),
                duration_min,
                payload.date,
                payload.start_time,
                end_time,
                payload.notes.strip(),
                linked_order_code,
                now_iso,
            ),
        )

        settings = get_settings_dict(conn)
        appt_data = {
            "code": appt_code,
            "customer_name": payload.customer_name.strip(),
            "customer_phone": payload.customer_phone.strip(),
            "service_name": service["name"],
            "service_price_cop": int(service["price_cop"]),
            "duration_min": duration_min,
            "date": payload.date,
            "start_time": payload.start_time,
            "start_time_label": format_time_12h(payload.start_time),
            "end_time": end_time,
            "status": "Pendiente",
            "notes": payload.notes.strip(),
            "linked_order_code": linked_order_code,
        }

        wa_message = build_appointment_whatsapp_message(appt_data, linked_order)
        wa_url = build_whatsapp_url(settings.get("whatsapp_number", "573000000000"), wa_message)
        total_cop = int(service["price_cop"]) + (
            int(linked_order["total_cop"]) if linked_order else 0
        )

    return {
        "type": "appointment",
        "appointment": appt_data,
        "order": linked_order,
        "total_cop": total_cop,
        "total_formatted": format_cop(total_cop),
        "whatsapp_url": wa_url,
        "whatsapp_message": wa_message,
    }


@app.post("/api/orders", status_code=201)
async def create_order(payload: OrderCreate):
    """Create a standalone product order and return receipt + WhatsApp URL."""
    with db_session() as conn:
        order = _create_order_tx(
            conn=conn,
            customer_name=payload.customer_name,
            customer_phone=payload.customer_phone,
            cart_items=payload.cart_items,
            delivery_type=payload.delivery_type,
            notes=payload.notes,
        )
        settings = get_settings_dict(conn)
        wa_message = build_order_whatsapp_message(order)
        wa_url = build_whatsapp_url(settings.get("whatsapp_number", "573000000000"), wa_message)

    return {
        "type": "order",
        "order": order,
        "total_cop": order["total_cop"],
        "total_formatted": format_cop(order["total_cop"]),
        "whatsapp_url": wa_url,
        "whatsapp_message": wa_message,
    }


@app.get("/api/lookup/{code}")
async def lookup_code(code: str):
    """Look up an existing appointment or order by its unique code (e.g. WL-001)."""
    clean_code = code.strip().upper()
    with db_session() as conn:
        settings = get_settings_dict(conn)
        appt = conn.execute(
            "SELECT * FROM appointments WHERE UPPER(code) = ?",
            (clean_code,),
        ).fetchone()
        if appt:
            appt_dict = dict(appt)
            appt_dict["start_time_label"] = format_time_12h(appt_dict["start_time"])
            linked_order = None
            if appt_dict.get("linked_order_code"):
                order_row = conn.execute(
                    "SELECT * FROM orders WHERE code = ?",
                    (appt_dict["linked_order_code"],),
                ).fetchone()
                if order_row:
                    linked_order = _serialize_order(order_row)
            wa_message = build_appointment_whatsapp_message(appt_dict, linked_order)
            wa_url = build_whatsapp_url(settings.get("whatsapp_number", "573000000000"), wa_message)
            total_cop = int(appt_dict["service_price_cop"]) + (
                int(linked_order["total_cop"]) if linked_order else 0
            )
            return {
                "found": True,
                "type": "appointment",
                "appointment": appt_dict,
                "order": linked_order,
                "total_cop": total_cop,
                "total_formatted": format_cop(total_cop),
                "whatsapp_url": wa_url,
            }

        order_row = conn.execute(
            "SELECT * FROM orders WHERE UPPER(code) = ?",
            (clean_code,),
        ).fetchone()
        if order_row:
            order_dict = _serialize_order(order_row)
            wa_message = build_order_whatsapp_message(order_dict)
            wa_url = build_whatsapp_url(settings.get("whatsapp_number", "573000000000"), wa_message)
            return {
                "found": True,
                "type": "order",
                "order": order_dict,
                "total_cop": order_dict["total_cop"],
                "total_formatted": format_cop(order_dict["total_cop"]),
                "whatsapp_url": wa_url,
            }

    raise HTTPException(status_code=404, detail=f"No encontramos el código {clean_code}.")


# ---------------------------------------------------------------------------
# Admin Authentication Routes
# ---------------------------------------------------------------------------


@app.post("/api/admin/login")
async def admin_login(payload: AdminLoginRequest, response: Response):
    """Validate admin PIN and set HTTP-only session cookie."""
    with db_session() as conn:
        settings = get_settings_dict(conn)
        expected_pin = settings.get("admin_pin", "1234")

    if payload.pin.strip() != expected_pin:
        raise HTTPException(status_code=401, detail="PIN incorrecto. Verifica e intenta de nuevo.")

    token = secrets.token_urlsafe(32)
    ACTIVE_ADMIN_SESSIONS.add(token)
    response.set_cookie(
        key=ADMIN_COOKIE_NAME,
        value=token,
        httponly=True,
        samesite="lax",
        max_age=60 * 60 * 12,
    )
    return {"ok": True}


@app.post("/api/admin/logout")
async def admin_logout(
    response: Response,
    wl_admin_session: Optional[str] = Cookie(default=None, alias=ADMIN_COOKIE_NAME),
):
    """Invalidate current admin session cookie."""
    if wl_admin_session:
        ACTIVE_ADMIN_SESSIONS.discard(wl_admin_session)
    response.delete_cookie(ADMIN_COOKIE_NAME)
    return {"ok": True}


# ---------------------------------------------------------------------------
# Admin Media & Gallery Management Routes
# ---------------------------------------------------------------------------


@app.get("/api/admin/media")
async def list_admin_media(_: str = Depends(require_admin)):
    """Return all built-in and uploaded image assets."""
    return {"media_files": _list_media_files()}


@app.post("/api/admin/media/upload", status_code=201)
async def upload_media_image(
    file: UploadFile = File(...),
    _: str = Depends(require_admin),
):
    """Upload a new image to static/images/uploads/ using aiofiles."""
    UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
    allowed_exts = {".jpg", ".jpeg", ".png", ".webp", ".gif"}
    orig_name = file.filename or "imagen.jpg"
    ext = Path(orig_name).suffix.lower()
    if ext not in allowed_exts:
        raise HTTPException(
            status_code=400,
            detail="Formato no soportado. Usa JPG, PNG, WEBP o GIF.",
        )

    stem = re.sub(r"[^a-zA-Z0-9_-]", "-", Path(orig_name).stem).strip("-") or "whitelion"
    stamp = datetime.now().strftime("%Y%m%d%H%M%S")
    safe_filename = f"{stamp}-{stem[:40]}{ext}"
    dest_path = UPLOADS_DIR / safe_filename

    content = await file.read()
    if len(content) == 0:
        raise HTTPException(status_code=400, detail="El archivo está vacío.")
    if len(content) > 10 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="La imagen supera el límite de 10 MB.")

    async with aiofiles.open(dest_path, "wb") as out_file:
        await out_file.write(content)

    return {
        "ok": True,
        "filename": safe_filename,
        "url": f"/static/images/uploads/{safe_filename}",
    }


@app.post("/api/admin/media/assign")
async def assign_media_image(
    payload: MediaAssignRequest,
    _: str = Depends(require_admin),
):
    """Assign an image URL to a site slot (logo, hero, banners) or to a service/product."""
    url = payload.image_url.strip()
    if not url.startswith("/static/images/"):
        raise HTTPException(status_code=400, detail="Ruta de imagen inválida.")

    allowed_setting_keys = {
        "logo_image",
        "hero_image",
        "services_banner_image",
        "products_banner_image",
        "accessories_banner_image",
    }

    with db_session() as conn:
        if payload.target_type == "setting":
            if payload.target_key not in allowed_setting_keys:
                raise HTTPException(status_code=400, detail="Espacio multimedia inválido.")
            conn.execute(
                """
                INSERT INTO settings (key, value) VALUES (?, ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value
                """,
                (payload.target_key, url),
            )
        elif payload.target_type == "service":
            svc_id = int(payload.target_key)
            row = conn.execute("SELECT id FROM services WHERE id = ?", (svc_id,)).fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="Servicio no encontrado.")
            conn.execute("UPDATE services SET image_url = ? WHERE id = ?", (url, svc_id))
        elif payload.target_type == "product":
            prod_id = int(payload.target_key)
            row = conn.execute("SELECT id FROM products WHERE id = ?", (prod_id,)).fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="Producto no encontrado.")
            conn.execute(
                "UPDATE products SET image_url = ?, image_position = '50% 50%' WHERE id = ?",
                (url, prod_id),
            )

    return {"ok": True}


@app.delete("/api/admin/media/uploads/{filename}")
async def delete_uploaded_media(filename: str, _: str = Depends(require_admin)):
    """Delete an uploaded image from static/images/uploads/."""
    safe_name = Path(filename).name
    target = UPLOADS_DIR / safe_name
    if not target.exists() or not target.is_file():
        raise HTTPException(status_code=404, detail="Archivo no encontrado.")
    target.unlink()
    return {"ok": True}



# ---------------------------------------------------------------------------
# Admin Protected API Routes
# ---------------------------------------------------------------------------


@app.get("/api/admin/overview")
async def admin_overview(
    date: Optional[str] = Query(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$"),
    _: str = Depends(require_admin),
):
    """Return daily agenda, cash summary, services, products, orders, blocks, and settings."""
    target_date = date or datetime.now().strftime("%Y-%m-%d")

    with db_session() as conn:
        settings = get_settings_dict(conn)
        appointments_rows = conn.execute(
            """
            SELECT * FROM appointments
            WHERE date = ?
            ORDER BY start_time ASC, id ASC
            """,
            (target_date,),
        ).fetchall()

        appointments: List[Dict[str, Any]] = []
        services_revenue_cop = 0
        completed_appts = 0
        pending_appts = 0

        for row in appointments_rows:
            appt = dict(row)
            appt["start_time_label"] = format_time_12h(appt["start_time"])
            appt["end_time_label"] = format_time_12h(appt["end_time"])
            reminder_msg = build_admin_reminder_message(appt)
            call_msg = build_admin_call_next_message(appt)
            appt["whatsapp_reminder_url"] = build_whatsapp_url(
                normalize_phone(appt["customer_phone"]),
                reminder_msg,
            )
            appt["whatsapp_call_url"] = build_whatsapp_url(
                normalize_phone(appt["customer_phone"]),
                call_msg,
            )
            appointments.append(appt)

            if appt["status"] == "Completado":
                services_revenue_cop += int(appt["service_price_cop"])
                completed_appts += 1
            elif appt["status"] in ("Pendiente", "En atención"):
                pending_appts += 1

        orders_rows = conn.execute(
            """
            SELECT * FROM orders
            ORDER BY created_at DESC, id DESC
            LIMIT 50
            """
        ).fetchall()
        orders = [_serialize_order(r) for r in orders_rows]

        products_revenue_cop = 0
        products_sold_units = 0
        for order in orders:
            order_date = (order.get("created_at") or "")[:10]
            if order_date == target_date and order["status"] == "Completado":
                products_revenue_cop += int(order["total_cop"])
                products_sold_units += sum(int(i.get("quantity", 0)) for i in order["items"])

        services = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM services ORDER BY sort_order ASC, id ASC"
            ).fetchall()
        ]
        products = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM products ORDER BY category DESC, id ASC"
            ).fetchall()
        ]
        blocked_slots = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM blocked_slots WHERE date = ? ORDER BY start_time ASC",
                (target_date,),
            ).fetchall()
        ]

    total_revenue_cop = services_revenue_cop + products_revenue_cop
    safe_settings = {k: v for k, v in settings.items() if k != "admin_pin"}

    return {
        "date": target_date,
        "summary": {
            "total_revenue_cop": total_revenue_cop,
            "services_revenue_cop": services_revenue_cop,
            "products_revenue_cop": products_revenue_cop,
            "completed_appointments": completed_appts,
            "pending_appointments": pending_appts,
            "products_sold_units": products_sold_units,
        },
        "appointments": appointments,
        "orders": orders,
        "services": services,
        "products": products,
        "blocked_slots": blocked_slots,
        "settings": safe_settings,
        "media_files": _list_media_files(),
    }


@app.patch("/api/admin/appointments/{appointment_id}/status")
async def update_appointment_status(
    appointment_id: int,
    payload: AppointmentStatusUpdate,
    _: str = Depends(require_admin),
):
    """Update an appointment status (Pendiente, En atención, Completado, Cancelado)."""
    with db_session() as conn:
        row = conn.execute(
            "SELECT * FROM appointments WHERE id = ?",
            (appointment_id,),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Turno no encontrado.")
        conn.execute(
            "UPDATE appointments SET status = ? WHERE id = ?",
            (payload.status, appointment_id),
        )
    return {"ok": True, "id": appointment_id, "status": payload.status}


@app.patch("/api/admin/orders/{order_id}/status")
async def update_order_status(
    order_id: int,
    payload: OrderStatusUpdate,
    _: str = Depends(require_admin),
):
    """Update a product order status and restore/deduct stock on cancel transition."""
    with db_session() as conn:
        row = conn.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Pedido no encontrado.")

        prev_status = row["status"]
        new_status = payload.status
        items = json.loads(row["items_json"] or "[]")

        if prev_status != "Cancelado" and new_status == "Cancelado":
            for item in items:
                conn.execute(
                    "UPDATE products SET stock = stock + ? WHERE id = ?",
                    (int(item["quantity"]), int(item["product_id"])),
                )
        elif prev_status == "Cancelado" and new_status != "Cancelado":
            for item in items:
                prod = conn.execute(
                    "SELECT stock, name FROM products WHERE id = ?",
                    (int(item["product_id"]),),
                ).fetchone()
                if not prod or prod["stock"] < int(item["quantity"]):
                    raise HTTPException(
                        status_code=400,
                        detail=f"Stock insuficiente para reactivar {item['name']}.",
                    )
            for item in items:
                conn.execute(
                    "UPDATE products SET stock = stock - ? WHERE id = ?",
                    (int(item["quantity"]), int(item["product_id"])),
                )

        conn.execute("UPDATE orders SET status = ? WHERE id = ?", (new_status, order_id))

    return {"ok": True, "id": order_id, "status": new_status}


@app.post("/api/admin/services", status_code=201)
async def create_service(payload: ServicePayload, _: str = Depends(require_admin)):
    """Create a new barbershop service."""
    with db_session() as conn:
        max_order = conn.execute(
            "SELECT COALESCE(MAX(sort_order), 0) FROM services"
        ).fetchone()[0]
        cur = conn.execute(
            """
            INSERT INTO services (name, description, price_cop, duration_min, category, image_url, active, sort_order)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                payload.name.strip(),
                payload.description.strip(),
                payload.price_cop,
                payload.duration_min,
                payload.category.strip(),
                payload.image_url.strip(),
                1 if payload.active else 0,
                max_order + 1,
            ),
        )
        new_id = cur.lastrowid
    return {"ok": True, "id": new_id}


@app.put("/api/admin/services/{service_id}")
async def update_service(
    service_id: int,
    payload: ServicePayload,
    _: str = Depends(require_admin),
):
    """Update an existing barbershop service."""
    with db_session() as conn:
        existing = conn.execute(
            "SELECT id FROM services WHERE id = ?", (service_id,)
        ).fetchone()
        if not existing:
            raise HTTPException(status_code=404, detail="Servicio no encontrado.")
        conn.execute(
            """
            UPDATE services
            SET name = ?, description = ?, price_cop = ?, duration_min = ?, category = ?, image_url = ?, active = ?
            WHERE id = ?
            """,
            (
                payload.name.strip(),
                payload.description.strip(),
                payload.price_cop,
                payload.duration_min,
                payload.category.strip(),
                payload.image_url.strip(),
                1 if payload.active else 0,
                service_id,
            ),
        )
    return {"ok": True, "id": service_id}


@app.post("/api/admin/products", status_code=201)
async def create_product(payload: ProductPayload, _: str = Depends(require_admin)):
    """Create a new product in catalog."""
    with db_session() as conn:
        cur = conn.execute(
            """
            INSERT INTO products (
                name, subtitle, description, category, price_cop,
                stock, image_url, image_position, active
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                payload.name.strip(),
                payload.subtitle.strip(),
                payload.description.strip(),
                payload.category.strip(),
                payload.price_cop,
                payload.stock,
                payload.image_url.strip(),
                payload.image_position.strip(),
                1 if payload.active else 0,
            ),
        )
        new_id = cur.lastrowid
    return {"ok": True, "id": new_id}


@app.put("/api/admin/products/{product_id}")
async def update_product(
    product_id: int,
    payload: ProductPayload,
    _: str = Depends(require_admin),
):
    """Update an existing product and its stock."""
    with db_session() as conn:
        existing = conn.execute(
            "SELECT id FROM products WHERE id = ?", (product_id,)
        ).fetchone()
        if not existing:
            raise HTTPException(status_code=404, detail="Producto no encontrado.")
        conn.execute(
            """
            UPDATE products
            SET name = ?, subtitle = ?, description = ?, category = ?, price_cop = ?,
                stock = ?, image_url = ?, image_position = ?, active = ?
            WHERE id = ?
            """,
            (
                payload.name.strip(),
                payload.subtitle.strip(),
                payload.description.strip(),
                payload.category.strip(),
                payload.price_cop,
                payload.stock,
                payload.image_url.strip(),
                payload.image_position.strip(),
                1 if payload.active else 0,
                product_id,
            ),
        )
    return {"ok": True, "id": product_id}


@app.post("/api/admin/blocked-slots", status_code=201)
async def create_blocked_slot(
    payload: BlockedSlotCreate,
    _: str = Depends(require_admin),
):
    """Block a time range on a date (breaks, meetings, or closed hours)."""
    if time_to_minutes(payload.end_time) <= time_to_minutes(payload.start_time):
        raise HTTPException(
            status_code=400,
            detail="La hora de fin debe ser posterior a la hora de inicio.",
        )

    now_iso = datetime.now().isoformat(timespec="seconds")
    with db_session() as conn:
        cur = conn.execute(
            """
            INSERT INTO blocked_slots (date, start_time, end_time, reason, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                payload.date,
                payload.start_time,
                payload.end_time,
                payload.reason.strip(),
                now_iso,
            ),
        )
        new_id = cur.lastrowid
    return {"ok": True, "id": new_id}


@app.delete("/api/admin/blocked-slots/{block_id}")
async def delete_blocked_slot(block_id: int, _: str = Depends(require_admin)):
    """Remove a blocked schedule slot."""
    with db_session() as conn:
        conn.execute("DELETE FROM blocked_slots WHERE id = ?", (block_id,))
    return {"ok": True}


@app.put("/api/admin/settings")
async def update_settings(payload: SettingsUpdate, _: str = Depends(require_admin)):
    """Update official WhatsApp number, operating hours, shop info, and optionally admin PIN."""
    if time_to_minutes(payload.close_hour) <= time_to_minutes(payload.open_hour):
        raise HTTPException(
            status_code=400,
            detail="La hora de cierre debe ser posterior a la hora de apertura.",
        )

    clean_wa = normalize_phone(payload.whatsapp_number)
    if len(clean_wa) < 7:
        raise HTTPException(status_code=400, detail="Número de WhatsApp inválido.")

    updates = {
        "whatsapp_number": clean_wa,
        "open_hour": payload.open_hour,
        "close_hour": payload.close_hour,
        "slot_step_minutes": str(payload.slot_step_minutes),
        "shop_name": payload.shop_name.strip(),
        "shop_address": payload.shop_address.strip(),
    }
    if payload.new_admin_pin:
        updates["admin_pin"] = payload.new_admin_pin.strip()

    with db_session() as conn:
        for key, value in updates.items():
            conn.execute(
                """
                INSERT INTO settings (key, value) VALUES (?, ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value
                """,
                (key, value),
            )

    return {"ok": True}


# ---------------------------------------------------------------------------
# Admin Media & Gallery Management Routes
# ---------------------------------------------------------------------------


@app.get("/api/admin/media")
async def list_admin_media(_: str = Depends(require_admin)):
    """Return all built-in and uploaded image assets."""
    return {"media_files": _list_media_files()}


@app.post("/api/admin/media/upload", status_code=201)
async def upload_media_image(
    file: UploadFile = File(...),
    _: str = Depends(require_admin),
):
    """Upload a new image to static/images/uploads/ using aiofiles."""
    UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
    allowed_exts = {".jpg", ".jpeg", ".png", ".webp", ".gif"}
    orig_name = file.filename or "imagen.jpg"
    ext = Path(orig_name).suffix.lower()
    if ext not in allowed_exts:
        raise HTTPException(
            status_code=400,
            detail="Formato no soportado. Usa JPG, PNG, WEBP o GIF.",
        )

    stem = re.sub(r"[^a-zA-Z0-9_-]", "-", Path(orig_name).stem).strip("-") or "whitelion"
    stamp = datetime.now().strftime("%Y%m%d%H%M%S")
    safe_filename = f"{stamp}-{stem[:40]}{ext}"
    dest_path = UPLOADS_DIR / safe_filename

    content = await file.read()
    if len(content) == 0:
        raise HTTPException(status_code=400, detail="El archivo está vacío.")
    if len(content) > 10 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="La imagen supera el límite de 10 MB.")

    async with aiofiles.open(dest_path, "wb") as out_file:
        await out_file.write(content)

    return {
        "ok": True,
        "filename": safe_filename,
        "url": f"/static/images/uploads/{safe_filename}",
    }


@app.post("/api/admin/media/assign")
async def assign_media_image(
    payload: MediaAssignRequest,
    _: str = Depends(require_admin),
):
    """Assign an image URL to a site slot (logo, hero, banners) or to a service/product."""
    url = payload.image_url.strip()
    if not url.startswith("/static/images/"):
        raise HTTPException(status_code=400, detail="Ruta de imagen inválida.")

    allowed_setting_keys = {
        "logo_image",
        "hero_image",
        "services_banner_image",
        "products_banner_image",
        "accessories_banner_image",
    }

    with db_session() as conn:
        if payload.target_type == "setting":
            if payload.target_key not in allowed_setting_keys:
                raise HTTPException(status_code=400, detail="Espacio multimedia inválido.")
            conn.execute(
                """
                INSERT INTO settings (key, value) VALUES (?, ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value
                """,
                (payload.target_key, url),
            )
        elif payload.target_type == "service":
            svc_id = int(payload.target_key)
            row = conn.execute("SELECT id FROM services WHERE id = ?", (svc_id,)).fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="Servicio no encontrado.")
            conn.execute("UPDATE services SET image_url = ? WHERE id = ?", (url, svc_id))
        elif payload.target_type == "product":
            prod_id = int(payload.target_key)
            row = conn.execute("SELECT id FROM products WHERE id = ?", (prod_id,)).fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="Producto no encontrado.")
            conn.execute(
                "UPDATE products SET image_url = ?, image_position = '50% 50%' WHERE id = ?",
                (url, prod_id),
            )

    return {"ok": True}


@app.delete("/api/admin/media/uploads/{filename}")
async def delete_uploaded_media(filename: str, _: str = Depends(require_admin)):
    """Delete an uploaded image from static/images/uploads/."""
    safe_name = Path(filename).name
    target = UPLOADS_DIR / safe_name
    if not target.exists() or not target.is_file():
        raise HTTPException(status_code=404, detail="Archivo no encontrado.")
    target.unlink()
    return {"ok": True}

