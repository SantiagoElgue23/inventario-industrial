"""Exportación del inventario a Excel.

Genera un libro con tres hojas: artículos del catálogo, existencias por ubicación
y unidades físicas. Los importes solo se incluyen si la cuenta puede verlos
(el filtro de claves sensibles de la API no actúa sobre archivos).
"""
from __future__ import annotations

from decimal import Decimal
from io import BytesIO

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from . import models as m
from .common import asset_effective_value

ESTADO_FUNCIONAL = {"unverified": "Sin verificar", "functional": "Operativo", "damaged": "Averiado"}
SITUACION = {"in_stock": "En depósito", "sold": "Vendida", "disposed": "Dada de baja", "lost": "Perdida"}
SIN_UBICACION = "Sin ubicación identificada"

ENCABEZADO_FONDO = PatternFill("solid", fgColor="1D4ED8")
ENCABEZADO_LETRA = Font(bold=True, color="FFFFFF")


def etiqueta_ubicacion(location: m.Location | None) -> str:
    if location is None:
        return SIN_UBICACION
    return f"{location.parent.name} / {location.name}" if location.parent else location.name


def numero(valor: Decimal | None):
    """Cantidades enteras como enteros (5 y no 5.000) para que Excel las muestre limpias."""
    if valor is None:
        return None
    return int(valor) if valor == valor.to_integral_value() else float(valor)


def agregar_hoja(libro: Workbook, titulo: str, columnas: list[str], filas: list[list]) -> None:
    hoja = libro.create_sheet(titulo)
    hoja.append(columnas)
    for fila in filas:
        hoja.append(fila)
    for celda in hoja[1]:
        celda.fill = ENCABEZADO_FONDO
        celda.font = ENCABEZADO_LETRA
        celda.alignment = Alignment(vertical="center")
    hoja.freeze_panes = "A2"
    if filas:
        hoja.auto_filter.ref = hoja.dimensions
    # Ancho de cada columna según su contenido, con un tope para los textos largos.
    for indice, titulo_columna in enumerate(columnas, start=1):
        largo = max([len(str(titulo_columna))] + [len(str(f[indice - 1])) for f in filas if f[indice - 1] is not None])
        hoja.column_dimensions[get_column_letter(indice)].width = min(max(largo + 2, 10), 60)


def generar_inventario(db: Session, ver_valores: bool) -> bytes:
    productos = db.scalars(
        select(m.Product)
        .options(
            selectinload(m.Product.category),
            selectinload(m.Product.component_type),
            selectinload(m.Product.balances).selectinload(m.StockBalance.location).selectinload(m.Location.parent),
            selectinload(m.Product.assets),
            selectinload(m.Product.attribute_values).selectinload(m.ProductAttributeValue.definition),
        )
        .where(m.Product.active.is_(True))
        .order_by(m.Product.name.nulls_last(), m.Product.id)
    ).all()
    unidades = db.scalars(
        select(m.Asset)
        .options(
            selectinload(m.Asset.product),
            selectinload(m.Asset.location).selectinload(m.Location.parent),
        )
        .where(m.Asset.active.is_(True))
        .order_by(m.Asset.asset_code)
    ).all()

    # Hoja 1: artículos
    columnas = ["Artículo", "Marca", "Modelo", "Categoría", "Tipo", "Seguimiento", "Existencias / Unidades",
                "Ubicaciones", "Características", "Descripción"]
    if ver_valores:
        columnas += ["Valor unitario", "Moneda"]
    filas = []
    for p in productos:
        if p.tracking_mode == "quantity":
            con_stock = sorted(
                (b for b in p.balances if b.quantity > 0), key=lambda b: etiqueta_ubicacion(b.location),
            )
            existencias = numero(sum((b.quantity for b in p.balances), Decimal("0")))
            ubicaciones = "; ".join(f"{etiqueta_ubicacion(b.location)}: {numero(b.quantity)}" for b in con_stock)
        else:
            existencias = sum(1 for a in p.assets if a.active and a.lifecycle_status == "in_stock")
            ubicaciones = "Ver hoja Unidades"
        caracteristicas = "; ".join(
            f"{v.definition.name}: {v.value}{' ' + v.definition.unit if v.definition.unit else ''}"
            for v in p.attribute_values
            if v.definition.active and v.definition.component_type_id == p.component_type_id
        )
        fila = [
            p.name, p.brand, p.model,
            p.category.name if p.category else None,
            p.component_type.name if p.component_type else None,
            "Por cantidad" if p.tracking_mode == "quantity" else "Por unidad",
            existencias, ubicaciones or None, caracteristicas or None, p.description,
        ]
        if ver_valores:
            fila += [numero(p.unit_value), p.value_currency if p.unit_value is not None else None]
        filas.append(fila)

    # Hoja 2: existencias por ubicación (solo artículos por cantidad con saldo)
    por_ubicacion = sorted(
        (
            [etiqueta_ubicacion(b.location), p.name, numero(b.quantity)]
            for p in productos if p.tracking_mode == "quantity"
            for b in p.balances if b.quantity > 0
        ),
        key=lambda fila: (fila[0] == SIN_UBICACION, fila[0], fila[1] or ""),
    )

    # Hoja 3: unidades físicas
    columnas_unidades = ["Código interno", "Artículo / Modelo", "Fabricante", "Serie fabricante", "Ubicación",
                         "Estado", "Situación", "Observaciones"]
    if ver_valores:
        columnas_unidades += ["Valor", "Moneda", "Valor del modelo"]
    filas_unidades = []
    for a in unidades:
        fila = [
            a.asset_code, a.product.name if a.product else None, a.manufacturer_brand, a.manufacturer_serial,
            etiqueta_ubicacion(a.location),
            ESTADO_FUNCIONAL.get(a.functional_status, a.functional_status),
            SITUACION.get(a.lifecycle_status, a.lifecycle_status),
            a.observations,
        ]
        if ver_valores:
            valor = asset_effective_value(a)
            fila += [numero(valor[0]), valor[1], "Sí" if valor[2] else "No"] if valor else [None, None, None]
        filas_unidades.append(fila)

    libro = Workbook()
    libro.remove(libro.active)
    agregar_hoja(libro, "Artículos", columnas, filas)
    agregar_hoja(libro, "Existencias por ubicación", ["Ubicación", "Artículo", "Cantidad"], por_ubicacion)
    agregar_hoja(libro, "Unidades", columnas_unidades, filas_unidades)
    salida = BytesIO()
    libro.save(salida)
    return salida.getvalue()
