"""Valor actual del inventario.

Suma lo que está en depósito:
- artículos por cantidad: existencias × valor unitario;
- unidades individuales en depósito: su valor propio o, si no tiene, el de su modelo.

Lo despachado en trabajos ya se descontó de las existencias y no se cuenta. No se
convierten monedas (el sistema no guarda tipos de cambio): cada moneda se informa aparte.
"""
from __future__ import annotations

from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from . import models as m
from .common import asset_effective_value

SIN_CATEGORIA = "Sin categoría"


def redondear(valor: Decimal) -> Decimal:
    return valor.quantize(Decimal("0.01"))


def valuar_inventario(db: Session) -> dict:
    productos = db.scalars(
        select(m.Product)
        .options(selectinload(m.Product.category), selectinload(m.Product.balances))
        .where(m.Product.active.is_(True), m.Product.tracking_mode == "quantity")
    ).all()
    unidades = db.scalars(
        select(m.Asset)
        .options(selectinload(m.Asset.product).selectinload(m.Product.category))
        .where(m.Asset.active.is_(True), m.Asset.lifecycle_status == "in_stock")
    ).all()

    monedas: dict[str, dict] = {}
    sin_valor = {"articulos": 0, "unidades": 0}

    def sumar(moneda: str, categoria: str, origen: str, valor: Decimal) -> None:
        datos = monedas.setdefault(moneda, {
            "total_value": Decimal("0"), "articulos": Decimal("0"), "unidades": Decimal("0"),
            "categorias": {},
        })
        datos["total_value"] += valor
        datos[origen] += valor
        cat = datos["categorias"].setdefault(categoria, {"total_value": Decimal("0"), "elementos": 0})
        cat["total_value"] += valor
        cat["elementos"] += 1

    for producto in productos:
        cantidad = sum((b.quantity for b in producto.balances), Decimal("0"))
        if cantidad <= 0:
            continue
        if producto.unit_value is None:
            sin_valor["articulos"] += 1
            continue
        sumar(
            producto.value_currency or "Sin moneda",
            producto.category.name if producto.category else SIN_CATEGORIA,
            "articulos",
            cantidad * producto.unit_value,
        )

    for unidad in unidades:
        valor = asset_effective_value(unidad)
        if valor is None:
            sin_valor["unidades"] += 1
            continue
        importe, moneda, _ = valor
        producto = unidad.product
        sumar(
            moneda or "Sin moneda",
            producto.category.name if producto and producto.category else SIN_CATEGORIA,
            "unidades",
            importe,
        )

    resultado = []
    for moneda, datos in sorted(monedas.items(), key=lambda item: -item[1]["total_value"]):
        total = datos["total_value"]
        resultado.append({
            "moneda": moneda,
            "total_value": redondear(total),
            "articulos_value": redondear(datos["articulos"]),
            "unidades_value": redondear(datos["unidades"]),
            "categorias": [
                {
                    "nombre": nombre,
                    "total_value": redondear(cat["total_value"]),
                    "porcentaje": float(cat["total_value"] / total * 100) if total else 0.0,
                    "elementos": cat["elementos"],
                }
                for nombre, cat in sorted(datos["categorias"].items(), key=lambda item: -item[1]["total_value"])
            ],
        })
    return {"monedas": resultado, "sin_valor": sin_valor}
