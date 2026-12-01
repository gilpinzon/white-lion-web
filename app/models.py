"""Pydantic schemas for White Lion API endpoints."""

from __future__ import annotations

from typing import List, Optional
from pydantic import BaseModel, Field, field_validator


class CartItemInput(BaseModel):
    product_id: int
    quantity: int = Field(ge=1, le=50)


class AppointmentCreate(BaseModel):
    customer_name: str = Field(min_length=2, max_length=100)
    customer_phone: str = Field(min_length=7, max_length=25)
    service_id: int
    date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    start_time: str = Field(pattern=r"^\d{2}:\d{2}$")
    notes: str = Field(default="", max_length=300)
    cart_items: List[CartItemInput] = Field(default_factory=list)


class OrderCreate(BaseModel):
    customer_name: str = Field(min_length=2, max_length=100)
    customer_phone: str = Field(min_length=7, max_length=25)
    delivery_type: str = Field(default="Recoger en Barbería", max_length=80)
    notes: str = Field(default="", max_length=300)
    cart_items: List[CartItemInput] = Field(min_length=1)


class AppointmentStatusUpdate(BaseModel):
    status: str

    @field_validator("status")
    @classmethod
    def validate_status(cls, value: str) -> str:
        allowed = {"Pendiente", "En atención", "Completado", "Cancelado"}
        if value not in allowed:
            raise ValueError(f"Estado inválido. Permitidos: {', '.join(sorted(allowed))}")
        return value


class OrderStatusUpdate(BaseModel):
    status: str

    @field_validator("status")
    @classmethod
    def validate_status(cls, value: str) -> str:
        allowed = {"Pendiente", "Completado", "Cancelado"}
        if value not in allowed:
            raise ValueError(f"Estado inválido. Permitidos: {', '.join(sorted(allowed))}")
        return value


class ServicePayload(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    description: str = Field(default="", max_length=400)
    price_cop: int = Field(ge=1000, le=5000000)
    duration_min: int = Field(ge=10, le=300)
    category: str = Field(default="Cortes y Estilos", max_length=60)
    image_url: str = Field(default="/static/images/navaja.jpeg", max_length=250)
    active: bool = True


class ProductPayload(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    subtitle: str = Field(default="", max_length=160)
    description: str = Field(default="", max_length=400)
    category: str = Field(default="Productos Capilares", max_length=60)
    price_cop: int = Field(ge=1000, le=5000000)
    stock: int = Field(ge=0, le=10000)
    image_url: str = Field(default="/static/images/productos.jpeg", max_length=250)
    image_position: str = Field(default="50% 50%", max_length=40)
    active: bool = True


class BlockedSlotCreate(BaseModel):
    date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    start_time: str = Field(pattern=r"^\d{2}:\d{2}$")
    end_time: str = Field(pattern=r"^\d{2}:\d{2}$")
    reason: str = Field(default="Descanso / Bloqueo administrativo", max_length=120)


class SettingsUpdate(BaseModel):
    whatsapp_number: str = Field(min_length=7, max_length=20)
    open_hour: str = Field(pattern=r"^\d{2}:\d{2}$")
    close_hour: str = Field(pattern=r"^\d{2}:\d{2}$")
    slot_step_minutes: int = Field(ge=15, le=60)
    shop_name: str = Field(min_length=2, max_length=100)
    shop_address: str = Field(default="", max_length=160)
    new_admin_pin: Optional[str] = Field(default=None, min_length=4, max_length=12)


class MediaAssignRequest(BaseModel):
    image_url: str = Field(min_length=5, max_length=250)
    target_type: str = Field(pattern=r"^(setting|service|product)$")
    target_key: str = Field(min_length=1, max_length=80)


class AdminLoginRequest(BaseModel):
    pin: str = Field(min_length=1, max_length=20)
