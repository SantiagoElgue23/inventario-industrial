"""Herramientas de consulta del asistente CIRA.

Cada herramienta lee la base con los mismos criterios que la API y devuelve un
resumen compacto en español para el modelo. Ninguna modifica datos.

Permisos: los importes solo se incluyen si la cuenta puede verlos (no ``user``);
el resultado lo indica con ``valores_visibles`` para que el asistente lo explique.
Las búsquedas se limitan para que una respuesta no consuma demasiados tokens.
"""
from __future__ import annotations

import json
from datetime import date, datetime, timezone
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session, selectinload

from . import models as m
from .auth import CurrentUser, redact_values

MAX_RESULTADOS = 30
MAX_CARACTERES = 20_000

ESTADO_FUNCIONAL = {"unverified": "sin verificar", "functional": "operativo", "damaged": "averiado"}
SITUACION = {"in_stock": "en depósito", "sold": "vendida", "disposed": "dada de baja", "lost": "perdida"}
ESTADO_PROYECTO = {
    "planning": "en planificación", "active": "activo", "on_hold": "en pausa",
    "completed": "finalizado", "cancelled": "cancelado",
}
ESTADO_TRABAJO = {"draft": "borrador", "open": "en curso", "closed": "cerrado"}
TIPO_MOVIMIENTO = {"entry": "ingreso", "exit": "retiro", "count": "ajuste por conteo"}
ROL_ASOCIACION = {"controller": "controlador", "smartpad": "SmartPad"}


class ErrorHerramienta(Exception):
    """Error que se informa al modelo como resultado de la herramienta."""


# ============================================================
# DEFINICIONES PARA LA API (orden fijo: forma parte del prefijo en caché)
# ============================================================

HERRAMIENTAS = [
    {
        "name": "buscar_articulos",
        "description": (
            "Busca artículos del catálogo por palabras (nombre, marca, modelo, descripción, categoría, "
            "tipo de componente, características y nombres anteriores). Todas las palabras deben coincidir. "
            "Devuelve existencia total (artículos por cantidad) o unidades disponibles (artículos por unidad). "
            "Si no hay resultados, probá con menos palabras, sinónimos o la forma singular."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "texto": {"type": "string", "description": "Palabras a buscar, p. ej. 'mecha' o 'bornera 4mm'."},
                "solo_con_existencias": {"type": "boolean", "description": "Si es true, omite artículos sin existencias."},
            },
            "required": ["texto"],
            "additionalProperties": False,
        },
    },
    {
        "name": "existencias_de_articulo",
        "description": (
            "Detalle de dónde está un artículo: cantidad por ubicación (artículos por cantidad) o cada unidad "
            "con su código interno y ubicación (artículos por unidad). Incluye lo que está afuera en trabajos en curso."
        ),
        "input_schema": {
            "type": "object",
            "properties": {"articulo_id": {"type": "integer"}},
            "required": ["articulo_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "contenido_de_ubicacion",
        "description": (
            "Lista lo que hay en una ubicación (y en las ubicaciones que contiene): artículos con existencias "
            "y unidades individuales. Acepta el nombre, p. ej. 'D1', 'Estantería D1' o 'Depósito / D1'."
        ),
        "input_schema": {
            "type": "object",
            "properties": {"ubicacion": {"type": "string"}},
            "required": ["ubicacion"],
            "additionalProperties": False,
        },
    },
    {
        "name": "listar_ubicaciones",
        "description": "Lista todas las ubicaciones activas (depósitos, estanterías y áreas).",
        "input_schema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "buscar_unidades",
        "description": (
            "Busca unidades individuales (robots, controladores, equipos) por código interno, número de serie, "
            "fabricante o nombre del artículo. Devuelve estado, ubicación y proyectos asignados."
        ),
        "input_schema": {
            "type": "object",
            "properties": {"texto": {"type": "string"}},
            "required": ["texto"],
            "additionalProperties": False,
        },
    },
    {
        "name": "listar_asociaciones",
        "description": (
            "Lista los robots que tienen componentes asociados actualmente (controlador, SmartPad), "
            "con código interno, serie y ubicación de cada uno. Usala para preguntas como "
            "'¿qué robot tiene tal controlador?' o '¿qué robots tienen controlador?'."
        ),
        "input_schema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "buscar_proyectos",
        "description": "Lista proyectos activos, opcionalmente filtrados por texto o estado.",
        "input_schema": {
            "type": "object",
            "properties": {
                "texto": {"type": "string"},
                "estado": {"type": "string", "enum": list(ESTADO_PROYECTO)},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "detalle_proyecto",
        "description": "Unidades y artículos asignados a un proyecto, y sus trabajos.",
        "input_schema": {
            "type": "object",
            "properties": {"proyecto_id": {"type": "integer"}},
            "required": ["proyecto_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "detalle_trabajo",
        "description": "Detalle de un trabajo: materiales y unidades despachados, devueltos, consumidos y pendientes.",
        "input_schema": {
            "type": "object",
            "properties": {"trabajo_id": {"type": "integer"}},
            "required": ["trabajo_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "trabajos_en_curso",
        "description": (
            "Trabajos en borrador o en curso de todos los proyectos, con fechas previstas, "
            "elementos pendientes de devolución y si están demorados."
        ),
        "input_schema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "historial_de_articulo",
        "description": "Últimos movimientos y traslados de un artículo por cantidad, con fecha y cuenta que los registró.",
        "input_schema": {
            "type": "object",
            "properties": {
                "articulo_id": {"type": "integer"},
                "limite": {"type": "integer", "description": "Cantidad de registros (máximo 30)."},
            },
            "required": ["articulo_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "historial_de_unidad",
        "description": "Cambios de ubicación de una unidad individual (alta, traslados, salidas a trabajos y devoluciones), con fecha y cuenta.",
        "input_schema": {
            "type": "object",
            "properties": {"codigo": {"type": "string", "description": "Código interno, p. ej. C-KR210-02."}},
            "required": ["codigo"],
            "additionalProperties": False,
        },
    },
    {
        "name": "catalogo",
        "description": (
            "Cómo está organizado el catálogo: categorías y tipos de componente existentes (con sus características "
            "y cuáles son obligatorias), cuántos artículos tiene cada uno, y los prefijos de código interno en uso. "
            "Consultalo antes de dar de alta un artículo para clasificarlo como los demás."
        ),
        "input_schema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
]

ETIQUETAS = {
    "buscar_articulos": "Buscando artículos",
    "existencias_de_articulo": "Consultando existencias",
    "contenido_de_ubicacion": "Revisando la ubicación",
    "listar_ubicaciones": "Revisando ubicaciones",
    "buscar_unidades": "Buscando unidades",
    "listar_asociaciones": "Revisando asociaciones",
    "buscar_proyectos": "Buscando proyectos",
    "detalle_proyecto": "Consultando el proyecto",
    "detalle_trabajo": "Consultando el trabajo",
    "trabajos_en_curso": "Revisando trabajos",
    "historial_de_articulo": "Revisando el historial",
    "historial_de_unidad": "Revisando el historial",
    "catalogo": "Revisando el catálogo",
}


# ============================================================
# FORMATO
# ============================================================


def numero(value: Decimal | int | None) -> str | None:
    if value is None:
        return None
    text = f"{Decimal(value).normalize():f}"
    return text


def importe(value: Decimal | None, currency: str | None) -> str | None:
    return None if value is None else f"{numero(value)} {currency or ''}".strip()


def fecha(value: datetime | date | None) -> str | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.astimezone().strftime("%Y-%m-%d %H:%M")
    return value.isoformat()


def etiqueta_ubicacion(location: m.Location | None) -> str:
    if location is None:
        return "Sin ubicación identificada"
    return f"{location.parent.name} / {location.name}" if location.parent else location.name


def nombre_articulo(product: m.Product | None) -> str:
    if product is None:
        return "Sin artículo asociado"
    return product.name or f"Artículo #{product.id}"


def variantes(palabra: str) -> set[str]:
    """'5.5' también busca '5,5' (y al revés), por las distintas formas de escribir decimales."""
    return {palabra, palabra.replace(",", "."), palabra.replace(".", ",")}


def palabras(texto: str) -> list[str]:
    return [p for p in (texto or "").split() if p][:8]


def ver_valores(user: CurrentUser) -> bool:
    return user.role != "user"


# ============================================================
# HERRAMIENTAS
# ============================================================


def buscar_articulos(db: Session, user: CurrentUser, texto: str, solo_con_existencias: bool = False) -> dict:
    terms = palabras(texto)
    if not terms:
        raise ErrorHerramienta("Indicá al menos una palabra para buscar.")
    condiciones = []
    for palabra in terms:
        opciones = []
        for v in variantes(palabra):
            like = f"%{v}%"
            opciones += [
                m.Product.name.ilike(like),
                m.Product.description.ilike(like),
                m.Product.brand.ilike(like),
                m.Product.model.ilike(like),
                m.Product.category.has(m.Category.name.ilike(like)),
                m.Product.component_type.has(m.ComponentType.name.ilike(like)),
                m.Product.source_records.any(m.SourceRecord.original_name.ilike(like)),
                m.Product.attribute_values.any(m.ProductAttributeValue.value.ilike(like)),
            ]
        condiciones.append(or_(*opciones))
    stmt = (
        select(m.Product)
        .options(
            selectinload(m.Product.category),
            selectinload(m.Product.component_type),
            selectinload(m.Product.balances),
            selectinload(m.Product.assets),
            selectinload(m.Product.source_records),
            selectinload(m.Product.attribute_values).selectinload(m.ProductAttributeValue.definition),
        )
        .where(m.Product.active.is_(True), and_(*condiciones))
        .order_by(m.Product.name.nulls_last(), m.Product.id)
    )
    rows = db.scalars(stmt).all()
    items = [resumen_articulo(p, ver_valores(user)) for p in rows]
    if solo_con_existencias:
        items = [
            i for i in items
            if (i["existencia_total"] != "0" if "existencia_total" in i else i["unidades_disponibles"] > 0)
        ]
    return {
        "total_encontrados": len(items),
        "articulos": items[:MAX_RESULTADOS],
        "nota": "Se muestran solo los primeros resultados; afiná la búsqueda." if len(items) > MAX_RESULTADOS else None,
        "valores_visibles": ver_valores(user),
    }


def resumen_articulo(product: m.Product, valores: bool) -> dict:
    item = {
        "id": product.id,
        "nombre": nombre_articulo(product),
        "marca": product.brand,
        "modelo": product.model,
        "categoria": product.category.name if product.category else None,
        "tipo": product.component_type.name if product.component_type else None,
        "seguimiento": "por cantidad" if product.tracking_mode == "quantity" else "por unidad",
    }
    if product.tracking_mode == "quantity":
        item["existencia_total"] = numero(sum((b.quantity for b in product.balances), Decimal("0")))
    else:
        item["unidades_disponibles"] = sum(1 for a in product.assets if a.active and a.lifecycle_status == "in_stock")
    caracteristicas = [
        f"{v.definition.name}: {v.value}{' ' + v.definition.unit if v.definition.unit else ''}"
        for v in product.attribute_values
        if v.definition.active and v.definition.component_type_id == product.component_type_id
    ]
    if caracteristicas:
        item["caracteristicas"] = caracteristicas
    if product.description:
        item["descripcion"] = product.description[:200]
    alias = sorted({
        r.original_name.strip() for r in product.source_records
        if r.original_name and r.original_name.strip() and r.original_name.strip() != product.name
    })[:3]
    if alias:
        item["nombres_anteriores"] = alias
    if valores and product.unit_value is not None:
        item["valor_unitario"] = importe(product.unit_value, product.value_currency)
    return {k: v for k, v in item.items() if v is not None}


def cantidad_en_trabajos(db: Session, product_id: int) -> Decimal:
    lines = db.scalars(
        select(m.WorkProductLine).join(m.Work).where(
            m.WorkProductLine.product_id == product_id,
            m.WorkProductLine.dispatched_at.is_not(None),
            m.Work.status == "open",
        )
    ).all()
    return sum(
        (l.quantity - l.returned_quantity - l.consumed_quantity - l.lost_quantity for l in lines),
        Decimal("0"),
    )


def existencias_de_articulo(db: Session, user: CurrentUser, articulo_id: int) -> dict:
    product = db.get(m.Product, articulo_id)
    if product is None or not product.active:
        raise ErrorHerramienta("No existe un artículo activo con ese id.")
    result: dict = {"articulo": nombre_articulo(product)}
    if product.tracking_mode == "quantity":
        balances = db.scalars(
            select(m.StockBalance)
            .options(selectinload(m.StockBalance.location).selectinload(m.Location.parent))
            .where(m.StockBalance.product_id == product.id, m.StockBalance.quantity > 0)
        ).all()
        por_ubicacion = sorted(
            ({"ubicacion": etiqueta_ubicacion(b.location), "cantidad": numero(b.quantity)} for b in balances),
            key=lambda row: row["ubicacion"],
        )
        result["existencia_total"] = numero(sum((b.quantity for b in balances), Decimal("0")))
        result["por_ubicacion"] = por_ubicacion
        result["nota"] = "Las ubicaciones que no aparecen tienen 0 unidades."
        afuera = cantidad_en_trabajos(db, product.id)
        if afuera:
            result["afuera_en_trabajos"] = numero(afuera)
    else:
        assets = db.scalars(
            select(m.Asset)
            .options(selectinload(m.Asset.location).selectinload(m.Location.parent), *opciones_asociaciones())
            .where(m.Asset.product_id == product.id, m.Asset.active.is_(True))
            .order_by(m.Asset.asset_code)
        ).all()
        result["unidades"] = [
            {
                "serie": a.manufacturer_serial,
                "estado": ESTADO_FUNCIONAL.get(a.functional_status, a.functional_status),
                "situacion": SITUACION.get(a.lifecycle_status, a.lifecycle_status),
                "ubicacion": etiqueta_ubicacion(a.location),
                **({"asociaciones": asociaciones_de(a)} if asociaciones_de(a) else {}),
                "codigo": a.asset_code,
            }
            for a in assets[:MAX_RESULTADOS]
        ]
        result["total_unidades"] = len(assets)
    return result


def buscar_ubicaciones(db: Session, texto: str) -> list[m.Location]:
    texto = (texto or "").strip()
    if not texto:
        raise ErrorHerramienta("Indicá el nombre de la ubicación.")
    base = select(m.Location).options(selectinload(m.Location.parent)).where(m.Location.active.is_(True))
    if "/" in texto:
        padre, _, hijo = (p.strip() for p in texto.partition("/"))
        exactas = db.scalars(base.where(
            func.lower(m.Location.name) == hijo.lower(),
            m.Location.parent.has(func.lower(m.Location.name) == padre.lower()),
        )).all()
        if exactas:
            return list(exactas)
        texto = hijo
    exactas = db.scalars(base.where(func.lower(m.Location.name) == texto.lower())).all()
    if exactas:
        return list(exactas)
    # "D1" debe encontrar "Estantería D1": se busca como palabra final o parte del nombre.
    return list(db.scalars(base.where(m.Location.name.ilike(f"%{texto}%")).order_by(m.Location.name)).all())


def descendientes(db: Session, raiz: m.Location) -> list[int]:
    ids, pendientes = [raiz.id], [raiz.id]
    for _ in range(4):
        hijos = db.scalars(select(m.Location.id).where(m.Location.parent_id.in_(pendientes), m.Location.active.is_(True))).all()
        if not hijos:
            break
        ids += hijos
        pendientes = hijos
    return ids


def contenido_de_ubicacion(db: Session, user: CurrentUser, ubicacion: str) -> dict:
    encontradas = buscar_ubicaciones(db, ubicacion)
    if not encontradas:
        raise ErrorHerramienta(f"No hay ninguna ubicación activa que coincida con '{ubicacion}'.")
    if len(encontradas) > 1:
        return {
            "varias_coincidencias": [etiqueta_ubicacion(l) for l in encontradas[:20]],
            "nota": "Preguntá a cuál se refiere.",
        }
    location = encontradas[0]
    ids = descendientes(db, location)
    balances = db.scalars(
        select(m.StockBalance)
        .options(
            selectinload(m.StockBalance.product),
            selectinload(m.StockBalance.location).selectinload(m.Location.parent),
        )
        .where(m.StockBalance.location_id.in_(ids), m.StockBalance.quantity > 0)
    ).all()
    assets = db.scalars(
        select(m.Asset)
        .options(selectinload(m.Asset.product), selectinload(m.Asset.location).selectinload(m.Location.parent))
        .where(m.Asset.location_id.in_(ids), m.Asset.active.is_(True), m.Asset.lifecycle_status == "in_stock")
        .order_by(m.Asset.asset_code)
    ).all()
    articulos = sorted(
        (
            {"articulo": nombre_articulo(b.product), "cantidad": numero(b.quantity), "ubicacion": etiqueta_ubicacion(b.location)}
            for b in balances if b.product.active
        ),
        key=lambda row: (row["ubicacion"], row["articulo"]),
    )
    unidades = [
        {"articulo": nombre_articulo(a.product), "serie": a.manufacturer_serial, "ubicacion": etiqueta_ubicacion(a.location),
         "codigo": a.asset_code}
        for a in assets
    ]
    limite = 100
    return {
        "ubicacion": etiqueta_ubicacion(location),
        "incluye_sububicaciones": len(ids) > 1,
        "articulos": articulos[:limite],
        "unidades": unidades[:limite],
        "nota": "Lista recortada; hay más elementos." if len(articulos) > limite or len(unidades) > limite else None,
    }


def listar_ubicaciones(db: Session, user: CurrentUser) -> dict:
    rows = db.scalars(
        select(m.Location).options(selectinload(m.Location.parent)).where(m.Location.active.is_(True))
    ).all()
    tipos = {"warehouse": "depósito", "shelf": "estantería", "area": "área"}
    return {"ubicaciones": sorted(f"{etiqueta_ubicacion(l)} ({tipos.get(l.location_type, l.location_type)})" for l in rows)}


def describir_unidad(asset: m.Asset) -> str:
    """Nombre primero; el código interno al final, como dato de referencia."""
    serie = f"serie {asset.manufacturer_serial}, " if asset.manufacturer_serial else ""
    return f"{nombre_articulo(asset.product)} ({serie}código {asset.asset_code})"


def asociaciones_de(asset: m.Asset) -> list[str]:
    """Asociaciones vigentes de una unidad, en ambos sentidos (robot -> componente y componente -> robot)."""
    textos = [
        f"tiene {ROL_ASOCIACION.get(r.relationship_type, r.relationship_type)}: {describir_unidad(r.target_asset)}"
        for r in asset.relationships_as_parent if r.ended_at is None
    ]
    textos += [
        f"es {ROL_ASOCIACION.get(r.relationship_type, r.relationship_type)} de {describir_unidad(r.source_asset)}"
        for r in asset.relationships_as_component if r.ended_at is None
    ]
    return textos


def opciones_asociaciones():
    return (
        selectinload(m.Asset.relationships_as_parent)
        .selectinload(m.AssetRelationship.target_asset).selectinload(m.Asset.product),
        selectinload(m.Asset.relationships_as_component)
        .selectinload(m.AssetRelationship.source_asset).selectinload(m.Asset.product),
    )


def listar_asociaciones(db: Session, user: CurrentUser) -> dict:
    rows = db.scalars(
        select(m.AssetRelationship)
        .options(
            selectinload(m.AssetRelationship.source_asset).selectinload(m.Asset.product),
            selectinload(m.AssetRelationship.source_asset).selectinload(m.Asset.location).selectinload(m.Location.parent),
            selectinload(m.AssetRelationship.target_asset).selectinload(m.Asset.product),
            selectinload(m.AssetRelationship.target_asset).selectinload(m.Asset.location).selectinload(m.Location.parent),
        )
        .where(m.AssetRelationship.ended_at.is_(None))
        .order_by(m.AssetRelationship.source_asset_id, m.AssetRelationship.relationship_type)
    ).all()
    robots: dict[int, dict] = {}
    for r in rows:
        robot = robots.setdefault(r.source_asset_id, {
            "robot": describir_unidad(r.source_asset),
            "ubicacion": etiqueta_ubicacion(r.source_asset.location),
            "componentes": [],
        })
        robot["componentes"].append({
            "rol": ROL_ASOCIACION.get(r.relationship_type, r.relationship_type),
            "unidad": describir_unidad(r.target_asset),
            "ubicacion": etiqueta_ubicacion(r.target_asset.location),
            "desde": fecha(r.started_at),
        })
    return {
        "robots_con_componentes": list(robots.values()),
        "nota": "Las asociaciones se registran en la ficha de cada robot (Inventario o Robots).",
    }


def buscar_unidades(db: Session, user: CurrentUser, texto: str) -> dict:
    terms = palabras(texto)
    if not terms:
        raise ErrorHerramienta("Indicá un código, serie o nombre para buscar.")
    condiciones = []
    for palabra in terms:
        like = f"%{palabra}%"
        condiciones.append(or_(
            m.Asset.asset_code.ilike(like),
            m.Asset.manufacturer_serial.ilike(like),
            m.Asset.manufacturer_brand.ilike(like),
            m.Asset.observations.ilike(like),
            m.Asset.product.has(m.Product.name.ilike(like)),
            m.Asset.product.has(m.Product.model.ilike(like)),
            m.Asset.product.has(m.Product.brand.ilike(like)),
        ))
    rows = db.scalars(
        select(m.Asset)
        .options(
            selectinload(m.Asset.product),
            selectinload(m.Asset.location).selectinload(m.Location.parent),
            selectinload(m.Asset.project_assignments).selectinload(m.ProjectAsset.project),
            *opciones_asociaciones(),
        )
        .where(m.Asset.active.is_(True), and_(*condiciones))
        .order_by(m.Asset.asset_code)
    ).all()
    valores = ver_valores(user)
    unidades = []
    for a in rows[:MAX_RESULTADOS]:
        item = {
            "articulo": nombre_articulo(a.product),
            "serie": a.manufacturer_serial,
            "fabricante": a.manufacturer_brand or (a.product.brand if a.product else None),
            "estado": ESTADO_FUNCIONAL.get(a.functional_status, a.functional_status),
            "situacion": SITUACION.get(a.lifecycle_status, a.lifecycle_status),
            "ubicacion": etiqueta_ubicacion(a.location),
            "proyectos": sorted({r.project.name for r in a.project_assignments if r.released_at is None}) or None,
            "asociaciones": asociaciones_de(a) or None,
            "observaciones": a.observations[:150] if a.observations else None,
            "codigo": a.asset_code,
        }
        if valores:
            if a.estimated_value is not None:
                item["valor"] = importe(a.estimated_value, a.value_currency)
            elif a.product and a.product.unit_value is not None:
                item["valor"] = importe(a.product.unit_value, a.product.value_currency) + " (valor del modelo)"
        unidades.append({k: v for k, v in item.items() if v is not None})
    return {"total_encontradas": len(rows), "unidades": unidades, "valores_visibles": valores}


def valuacion_texto(project: m.Project) -> str | None:
    from .common import project_valuation

    valuation, complete = project_valuation(project)
    if not valuation:
        return None
    texto = " + ".join(importe(v, c) for c, v in sorted(valuation.items()))
    return texto if complete else f"{texto} (incompleto: hay elementos sin valor)"


def opciones_proyecto():
    return (
        selectinload(m.Project.asset_assignments).selectinload(m.ProjectAsset.asset).selectinload(m.Asset.product),
        selectinload(m.Project.product_assignments).selectinload(m.ProjectProduct.product),
    )


def buscar_proyectos(db: Session, user: CurrentUser, texto: str | None = None, estado: str | None = None) -> dict:
    stmt = select(m.Project).options(*opciones_proyecto()).where(m.Project.active.is_(True))
    if estado:
        stmt = stmt.where(m.Project.status == estado)
    for palabra in palabras(texto or ""):
        like = f"%{palabra}%"
        stmt = stmt.where(or_(m.Project.name.ilike(like), m.Project.description.ilike(like)))
    rows = db.scalars(stmt.order_by(m.Project.name)).all()
    valores = ver_valores(user)
    proyectos = []
    for p in rows[:MAX_RESULTADOS]:
        item = {
            "id": p.id,
            "nombre": p.name,
            "estado": ESTADO_PROYECTO.get(p.status, p.status),
            "inicio": fecha(p.start_date),
            "fin": fecha(p.end_date),
            "unidades_asignadas": sum(1 for r in p.asset_assignments if r.released_at is None),
            "articulos_asignados": sum(1 for r in p.product_assignments if r.released_at is None),
        }
        if valores:
            item["valor_acumulado"] = valuacion_texto(p)
        proyectos.append({k: v for k, v in item.items() if v is not None})
    return {"total": len(rows), "proyectos": proyectos, "valores_visibles": valores}


def detalle_proyecto(db: Session, user: CurrentUser, proyecto_id: int) -> dict:
    project = db.scalar(select(m.Project).options(*opciones_proyecto()).where(m.Project.id == proyecto_id))
    if project is None or not project.active:
        raise ErrorHerramienta("No existe un proyecto activo con ese id.")
    valores = ver_valores(user)
    unidades = []
    for r in project.asset_assignments:
        if r.released_at is not None:
            continue
        item = {"articulo": nombre_articulo(r.asset.product), "serie": r.asset.manufacturer_serial, "codigo": r.asset.asset_code}
        if valores:
            from .common import asset_effective_value

            efectivo = asset_effective_value(r.asset)
            if efectivo:
                item["valor"] = importe(efectivo[0], efectivo[1]) + (" (valor del modelo)" if efectivo[2] else "")
        unidades.append({k: v for k, v in item.items() if v is not None})
    articulos = [
        {"articulo": nombre_articulo(r.product), "cantidad": numero(r.quantity)}
        for r in project.product_assignments if r.released_at is None
    ]
    trabajos = db.scalars(select(m.Work).where(m.Work.project_id == project.id).order_by(m.Work.created_at.desc())).all()
    result = {
        "proyecto": project.name,
        "estado": ESTADO_PROYECTO.get(project.status, project.status),
        "descripcion": project.description,
        "unidades_asignadas": unidades,
        "articulos_asignados": articulos,
        "trabajos": [
            {
                "id": w.id, "nombre": w.name, "estado": ESTADO_TRABAJO.get(w.status, w.status),
                "responsable": w.responsible, "regreso_previsto": fecha(w.planned_return_date),
            }
            for w in trabajos
        ],
        "valores_visibles": valores,
    }
    if valores:
        result["valor_acumulado"] = valuacion_texto(project)
    return {k: v for k, v in result.items() if v is not None}


def detalle_trabajo(db: Session, user: CurrentUser, trabajo_id: int) -> dict:
    from .routers.works import work_view

    work = db.get(m.Work, trabajo_id)
    if work is None:
        raise ErrorHerramienta("No existe un trabajo con ese id.")
    view = work_view(db, work)
    result = {
        "trabajo": view["name"],
        "proyecto": work.project.name,
        "estado": ESTADO_TRABAJO.get(view["status"], view["status"]),
        "responsable": view["responsible"],
        "salida_prevista": fecha(view["planned_out_date"]),
        "regreso_previsto": fecha(view["planned_return_date"]),
        "salio": fecha(view["departed_at"]),
        "cerrado": fecha(view["closed_at"]),
        "creado_por": view["created_by"],
        "materiales": [
            {
                "articulo": p["name"], "origen": p["location"], "cantidad": numero(p["quantity"]),
                "devuelto": numero(p["returned"]), "consumido": numero(p["consumed"]),
                "perdido": numero(p["lost"]), "pendiente": numero(p["pending"]),
                "despachado": "sí" if p["dispatched_at"] else "no (preparado)",
            }
            for p in view["products"]
        ],
        "unidades": [
            {
                "articulo": a["name"], "codigo": a["asset_code"],
                "despachada": "sí" if a["dispatched_at"] else "no (preparada)",
                "devuelta": fecha(a["returned_at"]) or "no",
            }
            for a in view["assets"]
        ],
        "valores_visibles": ver_valores(user),
    }
    if ver_valores(user):
        result["costo_consumido"] = {c: numero(v) for c, v in view["material_cost"].items()} or None
        result["costo_perdido"] = {c: numero(v) for c, v in view["loss_cost"].items()} or None
    return {k: v for k, v in result.items() if v is not None}


def trabajos_en_curso(db: Session, user: CurrentUser) -> dict:
    hoy = date.today()
    works = db.scalars(
        select(m.Work).options(selectinload(m.Work.project))
        .where(m.Work.status.in_(("draft", "open")))
        .order_by(m.Work.planned_return_date.nulls_last(), m.Work.id)
    ).all()
    trabajos = []
    for w in works:
        p_lines = db.scalars(select(m.WorkProductLine).where(m.WorkProductLine.work_id == w.id)).all()
        a_lines = db.scalars(select(m.WorkAssetLine).where(m.WorkAssetLine.work_id == w.id)).all()
        pendientes_materiales = sum(
            1 for l in p_lines
            if l.dispatched_at and l.quantity - l.returned_quantity - l.consumed_quantity - l.lost_quantity > 0
        )
        pendientes_unidades = sum(1 for l in a_lines if l.dispatched_at and l.returned_at is None)
        trabajos.append({
            "id": w.id,
            "nombre": w.name,
            "proyecto": w.project.name,
            "estado": ESTADO_TRABAJO.get(w.status, w.status),
            "responsable": w.responsible,
            "regreso_previsto": fecha(w.planned_return_date),
            "demorado": bool(w.status == "open" and w.planned_return_date and w.planned_return_date < hoy),
            "materiales_pendientes": pendientes_materiales,
            "unidades_pendientes": pendientes_unidades,
        })
    return {"hoy": hoy.isoformat(), "trabajos": trabajos}


def historial_de_articulo(db: Session, user: CurrentUser, articulo_id: int, limite: int = 15) -> dict:
    product = db.get(m.Product, articulo_id)
    if product is None:
        raise ErrorHerramienta("No existe un artículo con ese id.")
    limite = max(1, min(int(limite or 15), 30))
    movimientos = db.scalars(
        select(m.StockMovement)
        .options(
            selectinload(m.StockMovement.location).selectinload(m.Location.parent),
            selectinload(m.StockMovement.created_by_user),
        )
        .where(m.StockMovement.product_id == product.id)
        .order_by(m.StockMovement.created_at.desc(), m.StockMovement.id.desc())
        .limit(limite)
    ).all()
    traslados = db.scalars(
        select(m.StockTransfer)
        .options(
            selectinload(m.StockTransfer.source_location).selectinload(m.Location.parent),
            selectinload(m.StockTransfer.destination_location).selectinload(m.Location.parent),
            selectinload(m.StockTransfer.created_by_user),
        )
        .where(m.StockTransfer.product_id == product.id)
        .order_by(m.StockTransfer.created_at.desc(), m.StockTransfer.id.desc())
        .limit(limite)
    ).all()
    registros = [
        (mv.created_at, {
            "fecha": fecha(mv.created_at),
            "tipo": TIPO_MOVIMIENTO.get(mv.movement_type, mv.movement_type),
            "cantidad": numero(mv.quantity),
            "ubicacion": etiqueta_ubicacion(mv.location),
            "saldo": f"{numero(mv.quantity_before)} → {numero(mv.quantity_after)}",
            "cuenta": mv.created_by,
            "nota": mv.note,
        })
        for mv in movimientos
    ] + [
        (t.created_at, {
            "fecha": fecha(t.created_at),
            "tipo": "traslado",
            "cantidad": numero(t.quantity),
            "desde": etiqueta_ubicacion(t.source_location),
            "hacia": etiqueta_ubicacion(t.destination_location),
            "cuenta": t.created_by,
            "nota": t.note,
        })
        for t in traslados
    ]
    registros.sort(key=lambda row: fecha(row[0]) or "", reverse=True)
    return {
        "articulo": nombre_articulo(product),
        "registros": [{k: v for k, v in r.items() if v is not None} for _, r in registros[:limite]],
    }


def historial_de_unidad(db: Session, user: CurrentUser, codigo: str) -> dict:
    asset = db.scalar(
        select(m.Asset)
        .options(
            selectinload(m.Asset.product),
            selectinload(m.Asset.location_changes).selectinload(m.AssetLocationChange.from_location).selectinload(m.Location.parent),
            selectinload(m.Asset.location_changes).selectinload(m.AssetLocationChange.to_location).selectinload(m.Location.parent),
            selectinload(m.Asset.location_changes).selectinload(m.AssetLocationChange.created_by_user),
        )
        .where(func.lower(m.Asset.asset_code) == (codigo or "").strip().lower())
    )
    if asset is None:
        raise ErrorHerramienta(f"No existe una unidad con el código '{codigo}'.")
    return {
        "unidad": describir_unidad(asset),
        "registros": [
            {
                "fecha": fecha(c.created_at),
                "desde": etiqueta_ubicacion(c.from_location) if c.from_location else None,
                "hacia": etiqueta_ubicacion(c.to_location) if c.to_location else "Sin ubicación (afuera)",
                "cuenta": c.created_by,
                "nota": c.note,
            }
            for c in asset.location_changes[:30]
        ],
        "nota": "Antes de esta versión no se registraban los cambios de ubicación de las unidades.",
    }


def catalogo(db: Session, user: CurrentUser) -> dict:
    conteo_categoria = dict(db.execute(
        select(m.Product.category_id, func.count()).where(m.Product.active.is_(True)).group_by(m.Product.category_id)
    ).all())
    conteo_tipo = dict(db.execute(
        select(m.Product.component_type_id, func.count()).where(m.Product.active.is_(True)).group_by(m.Product.component_type_id)
    ).all())
    categorias = db.scalars(select(m.Category).where(m.Category.active.is_(True)).order_by(m.Category.name)).all()
    tipos = db.scalars(
        select(m.ComponentType).options(selectinload(m.ComponentType.attributes))
        .where(m.ComponentType.active.is_(True)).order_by(m.ComponentType.name)
    ).all()
    # Categoría más usada por cada tipo, para clasificar los artículos nuevos igual que los existentes.
    uso = db.execute(
        select(m.Product.component_type_id, m.Category.name, func.count())
        .join(m.Category, m.Product.category_id == m.Category.id)
        .where(m.Product.active.is_(True), m.Product.component_type_id.is_not(None))
        .group_by(m.Product.component_type_id, m.Category.name)
    ).all()
    categoria_habitual: dict[int, tuple[str, int]] = {}
    for tipo_id, nombre, cantidad in uso:
        if tipo_id not in categoria_habitual or cantidad > categoria_habitual[tipo_id][1]:
            categoria_habitual[tipo_id] = (nombre, cantidad)
    prefijos = db.execute(
        select(m.Product.asset_code_prefix, m.Product.name)
        .where(m.Product.active.is_(True), m.Product.asset_code_prefix.is_not(None))
        .order_by(m.Product.asset_code_prefix)
    ).all()
    return {
        "categorias": [{"nombre": c.name, "articulos": conteo_categoria.get(c.id, 0)} for c in categorias],
        "tipos_de_componente": [
            {
                "nombre": t.name,
                "articulos": conteo_tipo.get(t.id, 0),
                "categoria_habitual": categoria_habitual.get(t.id, (None, 0))[0],
                "caracteristicas": [
                    f"{a.name}{' (' + a.unit + ')' if a.unit else ''}{' — obligatoria' if a.required else ''}"
                    for a in sorted(t.attributes, key=lambda a: (a.sort_order, a.id)) if a.active
                ],
            }
            for t in tipos
        ],
        "prefijos_en_uso": [f"{p} → {n}" for p, n in prefijos],
        "nota": "CIRA no crea categorías, tipos ni características: si no hay uno adecuado, se deja vacío y se avisa.",
    }


FUNCIONES = {
    "buscar_articulos": buscar_articulos,
    "existencias_de_articulo": existencias_de_articulo,
    "contenido_de_ubicacion": contenido_de_ubicacion,
    "listar_ubicaciones": listar_ubicaciones,
    "buscar_unidades": buscar_unidades,
    "listar_asociaciones": listar_asociaciones,
    "buscar_proyectos": buscar_proyectos,
    "detalle_proyecto": detalle_proyecto,
    "detalle_trabajo": detalle_trabajo,
    "trabajos_en_curso": trabajos_en_curso,
    "historial_de_articulo": historial_de_articulo,
    "historial_de_unidad": historial_de_unidad,
    "catalogo": catalogo,
}


def ejecutar(db: Session, user: CurrentUser, nombre: str, entrada: dict) -> tuple[str, bool]:
    """Ejecuta una herramienta y devuelve (texto para el modelo, es_error)."""
    funcion = FUNCIONES.get(nombre)
    if funcion is None:
        return f"La herramienta '{nombre}' no existe.", True
    try:
        resultado = funcion(db, user, **(entrada or {}))
    except ErrorHerramienta as exc:
        return str(exc), True
    except HTTPException as exc:
        return str(exc.detail), True
    except (TypeError, ValueError) as exc:
        return f"Parámetros inválidos: {exc}", True
    if user.role == "user":
        resultado = redact_values(resultado)  # resguardo adicional: nunca enviar importes a una cuenta user
    resultado = {k: v for k, v in resultado.items() if v is not None}
    texto = json.dumps(resultado, ensure_ascii=False, default=str)
    if len(texto) > MAX_CARACTERES:
        texto = texto[:MAX_CARACTERES] + ' … (resultado recortado; pedí una búsqueda más concreta)'
    return texto, False
