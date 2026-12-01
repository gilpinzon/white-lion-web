"""SQLite database connection, schema initialization, migrations, and automatic seed data."""

from __future__ import annotations

import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Iterator

BASE_DIR = Path(__file__).resolve().parent.parent
DB_PATH = Path(os.environ.get("WHITELION_DB_PATH", str(BASE_DIR / "whitelion.db")))
UPLOADS_DIR = BASE_DIR / "static" / "images" / "uploads"


def get_connection() -> sqlite3.Connection:
    """Create a SQLite connection configured with row factory and foreign keys."""
    conn = sqlite3.connect(str(DB_PATH), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA journal_mode = WAL;")
    return conn


@contextmanager
def db_session() -> Iterator[sqlite3.Connection]:
    """Context manager for transactional database operations."""
    conn = get_connection()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db() -> None:
    """Create tables if needed, run idempotent migrations, and populate initial data."""
    UPLOADS_DIR.mkdir(parents=True, exist_ok=True)

    with db_session() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS services (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                description TEXT NOT NULL DEFAULT '',
                price_cop INTEGER NOT NULL,
                duration_min INTEGER NOT NULL,
                category TEXT NOT NULL DEFAULT 'Cortes y Estilos',
                image_url TEXT NOT NULL DEFAULT '/static/images/navaja.jpeg',
                active INTEGER NOT NULL DEFAULT 1,
                sort_order INTEGER NOT NULL DEFAULT 0
            );

            CREATE TABLE IF NOT EXISTS products (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                subtitle TEXT NOT NULL DEFAULT '',
                description TEXT NOT NULL DEFAULT '',
                category TEXT NOT NULL DEFAULT 'Productos Capilares',
                price_cop INTEGER NOT NULL,
                stock INTEGER NOT NULL DEFAULT 0,
                image_url TEXT NOT NULL DEFAULT '/static/images/productos.jpeg',
                image_position TEXT NOT NULL DEFAULT '50% 50%',
                active INTEGER NOT NULL DEFAULT 1
            );

            CREATE TABLE IF NOT EXISTS appointments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                code TEXT NOT NULL UNIQUE,
                customer_name TEXT NOT NULL,
                customer_phone TEXT NOT NULL,
                service_id INTEGER NOT NULL,
                service_name TEXT NOT NULL,
                service_price_cop INTEGER NOT NULL,
                duration_min INTEGER NOT NULL,
                date TEXT NOT NULL,
                start_time TEXT NOT NULL,
                end_time TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'Pendiente',
                notes TEXT NOT NULL DEFAULT '',
                linked_order_code TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS orders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                code TEXT NOT NULL UNIQUE,
                customer_name TEXT NOT NULL,
                customer_phone TEXT NOT NULL,
                items_json TEXT NOT NULL,
                total_cop INTEGER NOT NULL,
                delivery_type TEXT NOT NULL DEFAULT 'Recoger en Barbería',
                notes TEXT NOT NULL DEFAULT '',
                appointment_code TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'Pendiente',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS blocked_slots (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                date TEXT NOT NULL,
                start_time TEXT NOT NULL,
                end_time TEXT NOT NULL,
                reason TEXT NOT NULL DEFAULT 'Horario bloqueado',
                created_at TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_appointments_date
                ON appointments(date);
            CREATE INDEX IF NOT EXISTS idx_blocked_slots_date
                ON blocked_slots(date);
            CREATE INDEX IF NOT EXISTS idx_orders_created_at
                ON orders(created_at);
            """
        )

        _run_migrations(conn)
        _seed_defaults(conn)


def _run_migrations(conn: sqlite3.Connection) -> None:
    """Safely migrate existing SQLite schemas to newer columns/categories."""
    svc_cols = {
        row["name"]
        for row in conn.execute("PRAGMA table_info(services)").fetchall()
    }
    if "image_url" not in svc_cols:
        conn.execute(
            "ALTER TABLE services ADD COLUMN image_url TEXT NOT NULL DEFAULT '/static/images/navaja.jpeg'"
        )

    # Normalize legacy seed categories into the 4 visual catalog categories
    conn.execute(
        "UPDATE services SET category = 'Cortes y Estilos' WHERE category IN ('Corte', 'Ritual', 'Barbería')"
    )
    conn.execute(
        "UPDATE services SET category = 'Barba y Afeitado' WHERE category IN ('Barba & Navaja', 'Detalles')"
    )
    conn.execute(
        "UPDATE products SET category = 'Productos Capilares' WHERE category = 'Capilar y Afeitado'"
    )
    conn.execute(
        "UPDATE products SET category = 'Gorras y Accesorios' WHERE category = 'Accesorios'"
    )
    conn.execute(
        """
        UPDATE settings
        SET value = '/static/images/logo-whitelion.png'
        WHERE key = 'logo_image' AND value = '/static/images/logo-whitelion.jpeg'
        """
    )


def _seed_defaults(conn: sqlite3.Connection) -> None:
    """Seed settings, services, products, and sample daily activity if empty."""
    default_settings = {
        "whatsapp_number": "573000000000",
        "admin_pin": "1234",
        "open_hour": "09:00",
        "close_hour": "20:00",
        "slot_step_minutes": "30",
        "shop_name": "White Lion Barbería & Care",
        "shop_address": "Sede Principal · Atención con Cita Previa",
        "logo_image": "/static/images/logo-whitelion.png",
        "hero_image": "/static/images/navaja.jpeg",
        "services_banner_image": "/static/images/navaja.jpeg",
        "products_banner_image": "/static/images/productos.jpeg",
        "accessories_banner_image": "/static/images/gorras.jpeg",
    }
    for key, value in default_settings.items():
        conn.execute(
            "INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)",
            (key, value),
        )

    service_count = conn.execute("SELECT COUNT(*) FROM services").fetchone()[0]
    if service_count == 0:
        services = [
            (
                "Corte Clásico White Lion",
                "Corte de precisión a tijera y máquina, lavado revitalizante y styling con cera o pomada White Lion.",
                45000,
                45,
                "Cortes y Estilos",
                "/static/images/navaja.jpeg",
                1,
                1,
            ),
            (
                "Corte + Barba Ritual",
                "Corte personalizado más ritual de barba con toalla caliente, vapor, aceite esencial y navaja.",
                75000,
                75,
                "Cortes y Estilos",
                "/static/images/navaja.jpeg",
                1,
                2,
            ),
            (
                "Afeitado Tradicional con Navaja",
                "Afeitado clásico con Gel de Afeitar White Lion, toalla caliente/fría y bálsamo hidratante.",
                40000,
                40,
                "Barba y Afeitado",
                "/static/images/navaja.jpeg",
                1,
                3,
            ),
            (
                "Diseño y Perfilado de Barba",
                "Definición milimétrica de contornos con navaja, hidratación profunda y fijación natural.",
                35000,
                30,
                "Barba y Afeitado",
                "/static/images/navaja.jpeg",
                1,
                4,
            ),
            (
                "Perfilado de Cejas",
                "Limpieza y arquitectura facial masculina sutil con navaja de precisión.",
                15000,
                15,
                "Barba y Afeitado",
                "/static/images/navaja.jpeg",
                1,
                5,
            ),
            (
                "Experiencia Rey León (Full VIP)",
                "Corte + Ritual de Barba + Perfilado de Cejas + Masaje capilar relajante y bebida de cortesía.",
                95000,
                90,
                "Cortes y Estilos",
                "/static/images/navaja.jpeg",
                1,
                6,
            ),
        ]
        conn.executemany(
            """
            INSERT INTO services (
                name, description, price_cop, duration_min, category, image_url, active, sort_order
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            services,
        )

    product_count = conn.execute("SELECT COUNT(*) FROM products").fetchone()[0]
    if product_count == 0:
        products = [
            (
                "Gel para Peinar (200 ml)",
                "Fijación Fuerte · Control Total · Sin Residuos",
                "Fórmula cristalina de alto rendimiento que define y mantiene el peinado intacto todo el día sin dejar escamas.",
                "Productos Capilares",
                38000,
                18,
                "/static/images/productos.jpeg",
                "50% 50%",
                1,
            ),
            (
                "Gel de Afeitar (150 ml)",
                "Desliza · Protege · Suaviza",
                "Gel transparente de precisión para afeitado con navaja. Permite visibilidad total del contorno y evita irritación.",
                "Productos Capilares",
                35000,
                15,
                "/static/images/productos.jpeg",
                "50% 50%",
                1,
            ),
            (
                "Cera Moldeadora de Peinados (100 g)",
                "Fijación Media · Brillo Natural · Estilo Duradero",
                "Textura cremosa y maleable ideal para looks estructurados o naturales con acabado limpio y flexible.",
                "Productos Capilares",
                42000,
                20,
                "/static/images/productos.jpeg",
                "50% 50%",
                1,
            ),
            (
                "Pomada Capilar (100 g)",
                "Nutre · Fortalece · Da Brillo",
                "Pomada premium enriquecida para peinados clásicos, slick-back y estilos definidos con brillo elegante.",
                "Productos Capilares",
                44000,
                14,
                "/static/images/productos.jpeg",
                "50% 50%",
                1,
            ),
            (
                "Gorra White Lion Edición Negra",
                "Bordado 3D León Blanco · Algodón Premium",
                "Gorra negra estructurada con el emblema del león bordado en alto relieve y firma lateral White Lion.",
                "Gorras y Accesorios",
                65000,
                12,
                "/static/images/gorras.jpeg",
                "50% 50%",
                1,
            ),
            (
                "Gorra White Lion Edición Crema/Hueso",
                "Bordado León Negro · Edición Limitada",
                "Elegante contraste hueso y negro con visera curva reforzada y ajuste metálico posterior.",
                "Gorras y Accesorios",
                65000,
                10,
                "/static/images/gorras.jpeg",
                "50% 50%",
                1,
            ),
        ]
        conn.executemany(
            """
            INSERT INTO products (
                name, subtitle, description, category, price_cop, stock, image_url, image_position, active
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            products,
        )

    appt_count = conn.execute("SELECT COUNT(*) FROM appointments").fetchone()[0]
    if appt_count == 0:
        today_str = datetime.now().strftime("%Y-%m-%d")
        now_iso = datetime.now().isoformat(timespec="seconds")
        sample_appointments = [
            (
                "WL-001",
                "Mateo Restrepo",
                "573104458890",
                2,
                "Corte + Barba Ritual",
                75000,
                75,
                today_str,
                "09:00",
                "10:15",
                "Completado",
                "Cliente frecuente · Prefiere toalla tibia",
                "",
                now_iso,
            ),
            (
                "WL-002",
                "Julián Vélez",
                "573157782210",
                1,
                "Corte Clásico White Lion",
                45000,
                45,
                today_str,
                "10:30",
                "11:15",
                "En atención",
                "Fade medio con tijera arriba",
                "",
                now_iso,
            ),
            (
                "WL-003",
                "Santiago Ospina",
                "573009914432",
                3,
                "Afeitado Tradicional con Navaja",
                40000,
                40,
                today_str,
                "16:00",
                "16:40",
                "Pendiente",
                "",
                "",
                now_iso,
            ),
        ]
        conn.executemany(
            """
            INSERT INTO appointments (
                code, customer_name, customer_phone, service_id, service_name,
                service_price_cop, duration_min, date, start_time, end_time,
                status, notes, linked_order_code, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            sample_appointments,
        )

    order_count = conn.execute("SELECT COUNT(*) FROM orders").fetchone()[0]
    if order_count == 0:
        now_iso = datetime.now().isoformat(timespec="seconds")
        sample_items = json.dumps(
            [
                {
                    "product_id": 3,
                    "name": "Cera Moldeadora de Peinados (100 g)",
                    "quantity": 1,
                    "unit_price_cop": 42000,
                    "subtotal_cop": 42000,
                },
                {
                    "product_id": 5,
                    "name": "Gorra White Lion Edición Negra",
                    "quantity": 1,
                    "unit_price_cop": 65000,
                    "subtotal_cop": 65000,
                },
            ],
            ensure_ascii=False,
        )
        conn.execute(
            """
            INSERT INTO orders (
                code, customer_name, customer_phone, items_json, total_cop,
                delivery_type, notes, appointment_code, status, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "WL-P001",
                "Mateo Restrepo",
                "573104458890",
                sample_items,
                107000,
                "Recoger en Barbería",
                "Entregado tras su cita WL-001",
                "WL-001",
                "Completado",
                now_iso,
            ),
        )
