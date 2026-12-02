"""Cambios propuestos por el asistente CIRA.

CIRA nunca modifica datos por su cuenta. La herramienta ``proponer_cambios``
valida lo pedido y guarda una propuesta; la persona la ve como una tarjeta
(que puede editar para completar o corregir datos) y recién al confirmarla se
aplica, todo junto o nada, con las mismas funciones que usan las pantallas y
registrando la cuenta que confirmó.

Operaciones:
- ingreso, retiro, ajuste y traslado de artículos por cantidad;
- crear_articulo: alta en el catálogo (por cantidad o por unidad);
- crear_unidad: alta de una unidad individual con su código interno;
- mover_unidad: traslado de una unidad individual.

Cada operación se guarda como ``entrada`` normalizada (ids en lugar de nombres),
que es lo que la tarjeta edita y lo que se vuelve a validar al confirmar. Los
datos que faltan no impiden proponer: se marcan en ``faltan`` y bloquean la
confirmación hasta que se completen.
"""
from __future__ import annotations

import json
import re
from decimal import Decimal, InvalidOperation

from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import assistant_tools as tools
from . import models as m
from . import schemas as s
from .auth import CurrentUser
from .common import (
    apply_stock_movement,
    apply_stock_transfer,
    asset_out_in_work,
    create_asset_record,
    create_product_record,
    move_asset,
    utcnow,
    validate_quantity_product,
)

NOMBRE = "proponer_cambios"
MAX_OPERACIONES = 50
FIRMA = "vía CIRA"
# Los avisos del sistema se agregan al historial para que CIRA sepa qué pasó con cada propuesta;
# no se muestran como mensajes de la persona.
AVISO = "[Aviso del sistema]"
MOVIMIENTOS = {"ingreso": "entry", "retiro": "exit", "ajuste": "count"}
TIPOS = (*MOVIMIENTOS, "traslado", "crear_articulo", "crear_unidad", "mover_unidad")
SIN = "sin"  # existencias sin ubicación identificada
ESTADOS_UNIDAD = {
    "operativo": "functional", "functional": "functional",
    "averiado": "damaged", "damaged": "damaged",
    "sin verificar": "unverified", "unverified": "unverified",
}
ESTADO_TEXTO = {"functional": "operativo", "damaged": "averiado", "unverified": "sin verificar"}

HERRAMIENTA = {
    "name": NOMBRE,
    "description": (
        "Prepara cambios para que la persona los revise en una tarjeta y los confirme: ingresos, retiros, "
        "ajustes por conteo y traslados de artículos por cantidad; altas de artículos nuevos en el catálogo; "
        "altas de unidades individuales; y traslados de unidades. No aplica nada. Si falta un dato (ubicación, "
        "cantidad, prefijo, etc.) podés omitirlo: la tarjeta lo marca para que la persona lo complete. "
        "Agrupá en una sola llamada todo el pedido. Una propuesta nueva reemplaza a la anterior pendiente."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "operaciones": {
                "type": "array",
                "minItems": 1,
                "maxItems": MAX_OPERACIONES,
                "items": {
                    "type": "object",
                    "properties": {
                        "tipo": {"type": "string", "enum": list(TIPOS)},
                        "ref": {
                            "type": "string",
                            "description": "En crear_articulo: nombre corto para referirse al artículo nuevo desde otros cambios.",
                        },
                        "articulo_id": {"type": "integer", "description": "Artículo existente."},
                        "articulo_ref": {"type": "string", "description": "Artículo creado en esta misma propuesta (su ref)."},
                        "cantidad": {"type": "number", "description": "En ajustes, la cantidad contada."},
                        "ubicacion": {
                            "type": "string",
                            "description": (
                                "Ingreso, retiro, ajuste y crear_unidad. Para existencias sin ubicación identificada "
                                "(solo retiro y ajuste) usá 'sin ubicación'."
                            ),
                        },
                        "origen": {"type": "string", "description": "Traslado. Acepta 'sin ubicación'."},
                        "destino": {"type": "string", "description": "Traslado y mover_unidad."},
                        "nombre": {"type": "string", "description": "crear_articulo."},
                        "seguimiento": {"type": "string", "enum": ["cantidad", "unidad"], "description": "crear_articulo."},
                        "categoria": {"type": "string", "description": "crear_articulo: una categoría existente."},
                        "tipo_componente": {"type": "string", "description": "crear_articulo: un tipo de componente existente."},
                        "marca": {"type": "string"},
                        "modelo": {"type": "string"},
                        "descripcion": {"type": "string"},
                        "prefijo": {
                            "type": "string",
                            "description": "crear_articulo por unidad: prefijo del código interno (2 a 10 letras o números, sin repetir).",
                        },
                        "caracteristicas": {
                            "type": "object",
                            "additionalProperties": {"type": "string"},
                            "description": "crear_articulo: nombre de la característica del tipo → valor.",
                        },
                        "valor": {"type": "number", "description": "crear_articulo: valor unitario (solo cuentas master)."},
                        "moneda": {"type": "string", "description": "Código de 3 letras, por ejemplo USD o PYG."},
                        "codigo": {"type": "string", "description": "mover_unidad: código interno de la unidad."},
                        "serie": {"type": "string", "description": "crear_unidad: número de serie del fabricante."},
                        "fabricante": {"type": "string", "description": "crear_unidad: obligatorio si hay serie (por defecto, la marca del modelo)."},
                        "estado": {"type": "string", "enum": ["operativo", "averiado", "sin verificar"]},
                        "observaciones": {"type": "string"},
                    },
                    "required": ["tipo"],
                    "additionalProperties": False,
                },
            },
            "nota": {"type": "string", "description": "Motivo u observación que pidió registrar la persona."},
        },
        "required": ["operaciones"],
        "additionalProperties": False,
    },
}

ESTADOS = {
    "pending": "esperando confirmación",
    "applied": "aplicada",
    "cancelled": "cancelada",
    "replaced": "reemplazada por una propuesta posterior",
}


class ErrorCambio(tools.ErrorHerramienta):
    """Problema que impide preparar o aplicar un cambio."""


# ============================================================
# LECTURA DE DATOS (nombres del modelo o ids de la tarjeta)
# ============================================================


def texto(valor) -> str | None:
    if valor is None:
        return None
    limpio = str(valor).strip()
    return limpio or None


def es_sin_ubicacion(valor) -> bool:
    if not isinstance(valor, str):
        return False
    normalizado = valor.strip().lower().replace("ó", "o")
    return normalizado == SIN or normalizado.startswith("sin ubicacion") or normalizado in {"ninguna", "sin asignar"}


def leer_ubicacion(db: Session, valor, campo: str, permitir_sin: bool) -> int | str | None:
    """Devuelve el id de la ubicación, SIN, o None si falta."""
    if valor is None or (isinstance(valor, str) and not valor.strip()):
        return None
    if es_sin_ubicacion(valor):
        if not permitir_sin:
            raise ErrorCambio(f"la {campo} tiene que ser una ubicación real del sistema.")
        return SIN
    if isinstance(valor, int) or (isinstance(valor, str) and valor.isdigit()):
        location = db.get(m.Location, int(valor))
        if location is None or not location.active:
            raise ErrorCambio(f"la {campo} no existe o está inactiva.")
        return location.id
    encontradas = tools.buscar_ubicaciones(db, str(valor))
    if not encontradas:
        raise ErrorCambio(f"no hay ninguna ubicación activa que coincida con '{valor}'.")
    if len(encontradas) > 1:
        opciones = ", ".join(tools.etiqueta_ubicacion(l) for l in encontradas[:10])
        raise ErrorCambio(f"'{valor}' coincide con varias ubicaciones ({opciones}); preguntá cuál.")
    return encontradas[0].id


def etiqueta(db: Session, ubicacion: int | str | None) -> str:
    if ubicacion == SIN:
        return "Sin ubicación identificada"
    if ubicacion is None:
        return "ubicación a completar"
    return tools.etiqueta_ubicacion(db.get(m.Location, ubicacion))


def leer_cantidad(valor, permitir_cero: bool) -> Decimal | None:
    if valor is None or (isinstance(valor, str) and not valor.strip()):
        return None
    try:
        cantidad = Decimal(str(valor).replace(",", "."))
    except (InvalidOperation, ValueError):
        raise ErrorCambio("la cantidad no es un número.") from None
    if cantidad < 0 or (cantidad == 0 and not permitir_cero):
        raise ErrorCambio("la cantidad debe ser mayor que cero.")
    if cantidad != cantidad.quantize(Decimal("0.001")):
        raise ErrorCambio("la cantidad admite hasta 3 decimales.")
    return cantidad


def leer_por_nombre(db: Session, modelo, valor, que: str) -> int | None:
    """Categoría o tipo de componente: acepta id o nombre exacto (sin distinguir mayúsculas)."""
    if valor is None or (isinstance(valor, str) and not valor.strip()):
        return None
    if isinstance(valor, int) or (isinstance(valor, str) and valor.isdigit()):
        row = db.get(modelo, int(valor))
        if row is None or not row.active:
            raise ErrorCambio(f"la {que} elegida no existe o está archivada.")
        return row.id
    row = db.scalar(select(modelo).where(func.lower(modelo.name) == str(valor).strip().lower(), modelo.active.is_(True)))
    if row is None:
        disponibles = db.scalars(select(modelo.name).where(modelo.active.is_(True)).order_by(modelo.name)).all()
        raise ErrorCambio(
            f"no existe la {que} '{valor}'. Disponibles: {', '.join(disponibles) or 'ninguna'}. "
            f"Usá una de esas o dejala vacía; CIRA no crea {que}s nuevas."
        )
    return row.id


def referencia_articulo(op: dict):
    """Artículo existente (id) o creado en la misma propuesta ("nuevo:ref")."""
    if op.get("articulo") is not None:
        return op["articulo"]
    if op.get("articulo_id") is not None:
        return op["articulo_id"]
    if texto(op.get("articulo_ref")):
        return f"nuevo:{texto(op['articulo_ref'])}"
    return None


def entrada_legada(item: dict) -> dict:
    """Propuestas guardadas antes de las tarjetas editables (solo movimientos de existencias)."""
    if "entrada" in item:
        return item["entrada"]
    entrada = {"tipo": item["tipo"], "articulo": item["articulo_id"], "cantidad": item["cantidad"]}
    if item["tipo"] == "traslado":
        entrada["origen"] = item["origen_id"] if item["origen_id"] is not None else SIN
        entrada["destino"] = item["destino_id"]
    else:
        entrada["ubicacion"] = item["ubicacion_id"] if item["ubicacion_id"] is not None else SIN
    return entrada


# ============================================================
# PREPARACIÓN
# ============================================================


class Simulacion:
    """Estado del inventario mientras se recorren los cambios en orden, sin escribir en la base."""

    def __init__(self, db: Session):
        self.db = db
        self.saldos: dict[tuple, Decimal] = {}
        self.nuevos: dict[str, dict] = {}       # ref -> datos del artículo nuevo
        self.contadores: dict[str, int] = {}    # prefijo -> próximo número
        self.series: set[tuple[str, str]] = set()
        self.unidades: dict[int, int | None] = {}  # unidad -> ubicación simulada

    def saldo(self, articulo, ubicacion) -> Decimal:
        clave = (articulo, ubicacion)
        if clave not in self.saldos:
            if isinstance(articulo, str):  # artículo nuevo
                self.saldos[clave] = Decimal("0")
            else:
                self.saldos[clave] = self.db.scalar(
                    select(m.StockBalance.quantity).where(
                        m.StockBalance.product_id == articulo,
                        m.StockBalance.location_id.is_(None) if ubicacion == SIN else m.StockBalance.location_id == ubicacion,
                    )
                ) or Decimal("0")
        return self.saldos[clave]

    def proximo_codigo(self, prefijo: str) -> str:
        if prefijo not in self.contadores:
            ultimo = self.db.scalar(select(m.AssetCodeSequence.last_value).where(m.AssetCodeSequence.prefix == prefijo))
            self.contadores[prefijo] = (ultimo or 0) + 1
        numero = self.contadores[prefijo]
        self.contadores[prefijo] += 1
        return f"C-{prefijo}-{numero:02d}"


def articulo_de(sim: Simulacion, referencia, modo: str) -> tuple[str, dict]:
    """Devuelve (nombre, datos) del artículo y verifica su modo de seguimiento."""
    esperado = "por cantidad" if modo == "quantity" else "por unidad"
    if referencia is None:
        raise ErrorCambio("falta indicar el artículo.")
    if isinstance(referencia, str) and referencia.startswith("nuevo:"):
        nuevo = sim.nuevos.get(referencia.removeprefix("nuevo:"))
        if nuevo is None:
            raise ErrorCambio(f"no hay un artículo nuevo '{referencia.removeprefix('nuevo:')}' antes en esta propuesta.")
        if nuevo["seguimiento"] != modo:
            raise ErrorCambio(f"'{nuevo['nombre']}' no se controla {esperado}.")
        return nuevo["nombre"], nuevo
    product = sim.db.get(m.Product, int(referencia))
    if product is None or not product.active:
        raise ErrorCambio(f"no existe un artículo activo con id {referencia}.")
    if product.tracking_mode != modo:
        raise ErrorCambio(f"'{tools.nombre_articulo(product)}' no se controla {esperado}.")
    return tools.nombre_articulo(product), {"prefijo": product.asset_code_prefix, "marca": product.brand}


def preparar_movimiento(sim: Simulacion, op: dict, tipo: str) -> dict:
    db = sim.db
    articulo = referencia_articulo(op)
    nombre, _ = articulo_de(sim, articulo, "quantity")
    cantidad = leer_cantidad(op.get("cantidad"), permitir_cero=tipo == "ajuste")
    entrada = {"tipo": tipo, "articulo": articulo, "cantidad": tools.numero(cantidad)}
    faltan = [] if cantidad is not None else ["cantidad"]
    cant_txt = f"{tools.numero(cantidad)} uds." if cantidad is not None else "? uds."

    if tipo == "traslado":
        origen = leer_ubicacion(db, op.get("origen"), "ubicación de origen", permitir_sin=True)
        destino = leer_ubicacion(db, op.get("destino"), "ubicación de destino", permitir_sin=False)
        entrada.update({"origen": origen, "destino": destino})
        faltan += [c for c, v in (("origen", origen), ("destino", destino)) if v is None]
        if origen is not None and origen == destino:
            raise ErrorCambio("el origen y el destino son la misma ubicación.")
        detalle = f"{etiqueta(db, origen)} → {etiqueta(db, destino)}"
        if cantidad is not None and origen is not None and destino is not None:
            o_antes, d_antes = sim.saldo(articulo, origen), sim.saldo(articulo, destino)
            if cantidad > o_antes:
                raise ErrorCambio(
                    f"en {etiqueta(db, origen)} hay {tools.numero(o_antes)} uds. de '{nombre}'; no alcanza para trasladar {cant_txt}"
                )
            sim.saldos[(articulo, origen)] = o_antes - cantidad
            sim.saldos[(articulo, destino)] = d_antes + cantidad
            detalle = (
                f"{etiqueta(db, origen)}: {tools.numero(o_antes)} → {tools.numero(o_antes - cantidad)} · "
                f"{etiqueta(db, destino)}: {tools.numero(d_antes)} → {tools.numero(d_antes + cantidad)}"
            )
        return {"entrada": entrada, "faltan": faltan, "titulo": f"Trasladar {cant_txt} de {nombre}", "detalle": detalle,
                "etiquetas": {"articulo": nombre}}

    ubicacion = leer_ubicacion(db, op.get("ubicacion"), "ubicación", permitir_sin=tipo != "ingreso")
    entrada["ubicacion"] = ubicacion
    if ubicacion is None:
        faltan.append("ubicación")
    titulo = {
        "ingreso": f"Ingresar {cant_txt} de {nombre}",
        "retiro": f"Retirar {cant_txt} de {nombre}",
        "ajuste": f"Ajustar por conteo: {nombre} = {cant_txt}",
    }[tipo]
    detalle = etiqueta(db, ubicacion)
    if cantidad is not None and ubicacion is not None:
        antes = sim.saldo(articulo, ubicacion)
        despues = antes + cantidad if tipo == "ingreso" else antes - cantidad if tipo == "retiro" else cantidad
        if despues < 0:
            raise ErrorCambio(
                f"en {etiqueta(db, ubicacion)} hay {tools.numero(antes)} uds. de '{nombre}'; no alcanza para retirar {cant_txt}"
            )
        sim.saldos[(articulo, ubicacion)] = despues
        detalle = f"{etiqueta(db, ubicacion)}: {tools.numero(antes)} → {tools.numero(despues)}"
    return {"entrada": entrada, "faltan": faltan, "titulo": titulo, "detalle": detalle, "etiquetas": {"articulo": nombre}}


def definiciones_de(db: Session, tipo_id: int | None) -> list[m.AttributeDefinition]:
    if tipo_id is None:
        return []
    return list(db.scalars(
        select(m.AttributeDefinition)
        .where(m.AttributeDefinition.component_type_id == tipo_id, m.AttributeDefinition.active.is_(True))
        .order_by(m.AttributeDefinition.sort_order, m.AttributeDefinition.id)
    ).all())


def preparar_alta_articulo(sim: Simulacion, user: CurrentUser, op: dict, numero: int) -> dict:
    db = sim.db
    nombre = texto(op.get("nombre"))
    seguimiento = op.get("seguimiento") or "cantidad"
    seguimiento = {"cantidad": "quantity", "unidad": "individual"}.get(seguimiento, seguimiento)
    if seguimiento not in ("quantity", "individual"):
        raise ErrorCambio("el seguimiento debe ser 'cantidad' o 'unidad'.")
    ref = texto(op.get("ref")) or f"A{numero}"
    if ref in sim.nuevos:
        raise ErrorCambio(f"hay dos artículos nuevos con la referencia '{ref}'.")
    categoria = leer_por_nombre(db, m.Category, op.get("categoria"), "categoría")
    tipo_id = leer_por_nombre(db, m.ComponentType, op.get("tipo_componente"), "tipo de componente")
    faltan = [] if nombre else ["nombre"]

    if nombre:
        existente = db.scalar(select(m.Product).where(
            func.lower(m.Product.name) == nombre.lower(), m.Product.active.is_(True),
        ))
        if existente is not None:
            raise ErrorCambio(
                f"ya existe el artículo '{existente.name}' (id {existente.id}). Usá ese artículo en lugar de crear otro."
            )
        if any(n["nombre"].lower() == nombre.lower() for n in sim.nuevos.values()):
            raise ErrorCambio(f"'{nombre}' está dos veces como artículo nuevo.")

    prefijo = None
    if seguimiento == "individual":
        prefijo = (texto(op.get("prefijo")) or "").upper() or None
        if prefijo is None:
            faltan.append("prefijo")
        else:
            if not re.fullmatch(r"[A-Z0-9]{2,10}", prefijo):
                raise ErrorCambio("el prefijo debe tener entre 2 y 10 letras o números, sin espacios.")
            en_uso = db.scalar(select(m.Product).where(m.Product.asset_code_prefix == prefijo, m.Product.active.is_(True)))
            if en_uso is not None or any(n.get("prefijo") == prefijo for n in sim.nuevos.values()):
                quien = f"'{en_uso.name}'" if en_uso is not None else "otro artículo nuevo"
                raise ErrorCambio(f"el prefijo {prefijo} ya lo usa {quien}; elegí otro.")

    # Características: por nombre (CIRA) o por id de definición (tarjeta).
    definiciones = definiciones_de(db, tipo_id)
    por_nombre = {d.name.lower(): d for d in definiciones}
    por_id = {str(d.id): d for d in definiciones}
    caracteristicas: dict[str, str] = {}
    for clave, valor in (op.get("caracteristicas") or {}).items():
        definicion = por_id.get(str(clave)) or por_nombre.get(str(clave).strip().lower())
        if definicion is None:
            validas = ", ".join(d.name for d in definiciones) or "ninguna (el tipo no tiene características)"
            raise ErrorCambio(f"'{clave}' no es una característica del tipo elegido. Válidas: {validas}.")
        if texto(valor):
            caracteristicas[str(definicion.id)] = texto(valor)
    faltan += [f"característica {d.name}" for d in definiciones if d.required and str(d.id) not in caracteristicas]

    valor = op.get("valor")
    moneda = texto(op.get("moneda"))
    if valor is not None and str(valor).strip() != "":
        if user.role != "master":
            raise ErrorCambio("solo una cuenta master puede cargar valores económicos; dejá el valor vacío.")
        try:
            valor = Decimal(str(valor).replace(",", "."))
            moneda = s.normalize_currency(moneda)
        except (InvalidOperation, ValueError) as exc:
            raise ErrorCambio(f"valor o moneda inválidos: {exc}") from None
        if valor < 0:
            raise ErrorCambio("el valor no puede ser negativo.")
    else:
        valor = None

    sim.nuevos[ref] = {"nombre": nombre or "artículo nuevo", "seguimiento": seguimiento, "prefijo": prefijo,
                       "marca": texto(op.get("marca"))}
    entrada = {
        "tipo": "crear_articulo", "ref": ref, "nombre": nombre, "seguimiento": "cantidad" if seguimiento == "quantity" else "unidad",
        "categoria": categoria, "tipo_componente": tipo_id, "marca": texto(op.get("marca")), "modelo": texto(op.get("modelo")),
        "descripcion": texto(op.get("descripcion")), "prefijo": prefijo, "caracteristicas": caracteristicas,
        "valor": tools.numero(valor) if valor is not None else None, "moneda": moneda if valor is not None else None,
    }
    partes = ["Por cantidad" if seguimiento == "quantity" else f"Por unidad · prefijo {prefijo or '?'}"]
    if categoria:
        partes.append(db.get(m.Category, categoria).name)
    if tipo_id:
        partes.append(db.get(m.ComponentType, tipo_id).name)
    if entrada["marca"] or entrada["modelo"]:
        partes.append(" ".join(filter(None, [entrada["marca"], entrada["modelo"]])))
    partes += [f"{por_id[k].name}: {v}{' ' + por_id[k].unit if por_id[k].unit else ''}" for k, v in caracteristicas.items()]
    if valor is not None:
        partes.append(f"Valor {tools.numero(valor)} {moneda}")
    return {
        "entrada": entrada, "faltan": faltan, "titulo": f"Crear artículo: {nombre or '(sin nombre)'}",
        "detalle": " · ".join(partes),
        "caracteristicas": [
            {"id": d.id, "nombre": d.name, "unidad": d.unit, "requerida": d.required} for d in definiciones
        ],
    }


def preparar_alta_unidad(sim: Simulacion, op: dict) -> dict:
    db = sim.db
    articulo = referencia_articulo(op)
    nombre, datos = articulo_de(sim, articulo, "individual")
    serie = texto(op.get("serie"))
    fabricante = texto(op.get("fabricante")) or datos.get("marca")
    estado = ESTADOS_UNIDAD.get(str(op.get("estado") or "sin verificar").strip().lower())
    if estado is None:
        raise ErrorCambio("el estado debe ser operativo, averiado o sin verificar.")
    ubicacion = leer_ubicacion(db, op.get("ubicacion"), "ubicación", permitir_sin=False)
    faltan = []
    if ubicacion is None:
        faltan.append("ubicación")
    if serie and not fabricante:
        faltan.append("fabricante")
    if serie and fabricante:
        clave = (fabricante.lower(), serie.lower())
        repetida = db.scalar(select(m.Asset).where(
            func.lower(m.Asset.manufacturer_brand) == clave[0], func.lower(m.Asset.manufacturer_serial) == clave[1],
        ))
        if repetida is not None:
            raise ErrorCambio(f"la serie {serie} de {fabricante} ya está registrada como {repetida.asset_code}.")
        if clave in sim.series:
            raise ErrorCambio(f"la serie {serie} de {fabricante} está repetida en la propuesta.")
        sim.series.add(clave)
    codigo = sim.proximo_codigo(datos["prefijo"]) if datos.get("prefijo") else "C-?"
    entrada = {
        "tipo": "crear_unidad", "articulo": articulo, "serie": serie, "fabricante": fabricante,
        "ubicacion": ubicacion, "estado": estado, "observaciones": texto(op.get("observaciones")),
    }
    partes = [f"Serie {serie}" + (f" ({fabricante})" if fabricante else "") if serie else "Sin serie",
              etiqueta(db, ubicacion), ESTADO_TEXTO[estado], f"código {codigo}"]
    return {
        "entrada": entrada, "faltan": faltan, "titulo": f"Crear unidad de {nombre}",
        "detalle": " · ".join(partes), "etiquetas": {"articulo": nombre, "codigo": codigo},
    }


def preparar_movimiento_unidad(sim: Simulacion, op: dict) -> dict:
    db = sim.db
    asset = None
    if op.get("unidad") is not None:
        asset = db.get(m.Asset, int(op["unidad"]))
    elif texto(op.get("codigo")):
        asset = db.scalar(select(m.Asset).where(func.lower(m.Asset.asset_code) == texto(op["codigo"]).lower()))
    if asset is None or not asset.active:
        raise ErrorCambio(f"no existe una unidad activa con el código '{op.get('codigo') or op.get('unidad')}'.")
    if asset.lifecycle_status != "in_stock":
        raise ErrorCambio(f"{asset.asset_code} no está en depósito ({tools.SITUACION.get(asset.lifecycle_status)}).")
    if asset_out_in_work(db, asset.id):
        raise ErrorCambio(f"{asset.asset_code} está afuera en un trabajo; primero hay que registrar su devolución.")
    destino = leer_ubicacion(db, op.get("destino"), "ubicación de destino", permitir_sin=False)
    actual = sim.unidades.get(asset.id, asset.location_id)
    if destino is not None and destino == actual:
        raise ErrorCambio(f"{asset.asset_code} ya está en {etiqueta(db, destino)}.")
    if destino is not None:
        sim.unidades[asset.id] = destino
    serie = f" (serie {asset.manufacturer_serial})" if asset.manufacturer_serial else ""
    nombre = f"{tools.nombre_articulo(asset.product)}{serie}"
    origen = tools.etiqueta_ubicacion(db.get(m.Location, actual)) if actual else "Sin ubicación"
    return {
        "entrada": {"tipo": "mover_unidad", "unidad": asset.id, "destino": destino},
        "faltan": [] if destino is not None else ["destino"],
        "titulo": f"Mover {nombre}", "detalle": f"{origen} → {etiqueta(db, destino)} · código {asset.asset_code}",
        "etiquetas": {"unidad": nombre},
    }


def preparar(db: Session, user: CurrentUser, operaciones: list[dict]) -> list[dict]:
    """Valida los cambios en orden y calcula cómo queda el inventario. Lanza ErrorCambio con todos los problemas."""
    if not operaciones:
        raise ErrorCambio("No hay cambios para proponer.")
    if len(operaciones) > MAX_OPERACIONES:
        raise ErrorCambio(f"Una propuesta admite hasta {MAX_OPERACIONES} cambios; dividí el pedido.")
    sim = Simulacion(db)
    errores, items = [], []
    for numero, op in enumerate(operaciones, start=1):
        try:
            if not isinstance(op, dict):
                raise ErrorCambio("formato inválido.")
            tipo = op.get("tipo")
            if tipo in MOVIMIENTOS or tipo == "traslado":
                items.append(preparar_movimiento(sim, op, tipo))
            elif tipo == "crear_articulo":
                items.append(preparar_alta_articulo(sim, user, op, numero))
            elif tipo == "crear_unidad":
                items.append(preparar_alta_unidad(sim, op))
            elif tipo == "mover_unidad":
                items.append(preparar_movimiento_unidad(sim, op))
            else:
                raise ErrorCambio(f"tipo de cambio desconocido '{tipo}'.")
        except (ErrorCambio, tools.ErrorHerramienta) as exc:
            errores.append(f"Cambio {numero}: {exc}")
        except (TypeError, ValueError) as exc:
            errores.append(f"Cambio {numero}: datos inválidos ({exc}).")
    if errores:
        raise ErrorCambio("No se preparó la propuesta. " + " ".join(errores))
    return items


# ============================================================
# VISTA Y PROPUESTA
# ============================================================


def item_vista(item: dict) -> dict:
    if "entrada" in item:
        return {
            "titulo": item["titulo"], "detalle": item["detalle"], "faltan": item.get("faltan", []),
            "entrada": item["entrada"], "etiquetas": item.get("etiquetas", {}),
            "caracteristicas": item.get("caracteristicas", []),
        }
    # Propuestas anteriores a las tarjetas editables.
    cantidad, articulo = item["cantidad"], item["articulo"]
    if item["tipo"] == "traslado":
        titulo = f"Trasladar {cantidad} uds. de {articulo}"
        detalle = (f"{item['origen']}: {item['origen_antes']} → {item['origen_despues']} · "
                   f"{item['destino']}: {item['destino_antes']} → {item['destino_despues']}")
    else:
        titulo = {"ingreso": f"Ingresar {cantidad} uds. de {articulo}", "retiro": f"Retirar {cantidad} uds. de {articulo}",
                  "ajuste": f"Ajustar por conteo: {articulo} = {cantidad} uds."}[item["tipo"]]
        detalle = f"{item['ubicacion']}: {item['antes']} → {item['despues']}"
    return {"titulo": titulo, "detalle": detalle, "faltan": [], "entrada": entrada_legada(item),
            "etiquetas": {"articulo": articulo}, "caracteristicas": []}


def vista(proposal: m.AssistantProposal) -> dict:
    cambios = [item_vista(item) for item in proposal.operations]
    return {
        "id": proposal.id,
        "estado": proposal.status,
        "cambios": cambios,
        "nota": proposal.note,
        "completa": all(not c["faltan"] for c in cambios),
    }


def resumen_para_cira(items: list[dict]) -> list[str]:
    return [
        f"{i['titulo']} ({i['detalle']})" + (f" — falta completar: {', '.join(i['faltan'])}" if i["faltan"] else "")
        for i in items
    ]


def proponer(
    db: Session, user: CurrentUser, conversation: m.AssistantConversation, tool_use_id: str, entrada: dict,
) -> tuple[str, bool, m.AssistantProposal | None]:
    """Ejecuta la herramienta: devuelve (texto para el modelo, es_error, propuesta creada)."""
    try:
        items = preparar(db, user, list((entrada or {}).get("operaciones") or []))
    except tools.ErrorHerramienta as exc:
        return str(exc), True, None
    except (TypeError, AttributeError):
        return "Parámetros inválidos para proponer cambios.", True, None

    nota = ((entrada or {}).get("nota") or "").strip()[:500] or None
    for anterior in db.scalars(select(m.AssistantProposal).where(
        m.AssistantProposal.conversation_id == conversation.id, m.AssistantProposal.status == "pending",
    )).all():
        anterior.status = "replaced"
        anterior.resolved_at = utcnow()
    proposal = m.AssistantProposal(
        conversation_id=conversation.id, user_id=user.id, tool_use_id=tool_use_id,
        operations=items, note=nota, status="pending",
    )
    db.add(proposal)
    db.flush()
    faltan = any(i["faltan"] for i in items)
    resumen = {
        "propuesta": proposal.id,
        "estado": ESTADOS["pending"],
        "cambios": resumen_para_cira(items),
        "nota": (
            "La persona ve estos cambios en una tarjeta que puede editar, con Confirmar y Cancelar. Todavía no se aplicó "
            "nada: no digas que está hecho hasta recibir el aviso de confirmación."
            + (" Hay datos sin completar: pedíselos a la persona o decile que los complete en la tarjeta." if faltan else "")
        ),
    }
    return json.dumps(resumen, ensure_ascii=False), False, proposal


def editar(db: Session, user: CurrentUser, proposal: m.AssistantProposal, operaciones: list[dict], nota: str | None) -> None:
    """Reemplaza los cambios por los que editó la persona en la tarjeta (se validan de nuevo)."""
    proposal.operations = preparar(db, user, operaciones)
    proposal.note = (nota or "").strip()[:500] or None


# ============================================================
# APLICACIÓN
# ============================================================


def aplicar(db: Session, user: CurrentUser, proposal: m.AssistantProposal) -> None:
    """Aplica todos los cambios en la transacción actual. Si algo falla lanza HTTPException
    y quien llama debe deshacer la transacción completa."""
    entradas = [entrada_legada(item) for item in proposal.operations]
    try:
        items = preparar(db, user, entradas)
    except tools.ErrorHerramienta as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    pendientes = [f"{i['titulo']}: {', '.join(i['faltan'])}" for i in items if i["faltan"]]
    if pendientes:
        raise HTTPException(status_code=409, detail="Faltan datos por completar en la tarjeta. " + "; ".join(pendientes))

    nota = f"{proposal.note} ({FIRMA})" if proposal.note else f"Registrado {FIRMA}"
    creados: dict[str, int] = {}

    def producto_id(referencia) -> int:
        return creados[referencia.removeprefix("nuevo:")] if isinstance(referencia, str) else int(referencia)

    def ubicacion_id(valor):
        return None if valor == SIN else valor

    for item in items:
        e = item["entrada"]
        tipo = e["tipo"]
        try:
            if tipo == "crear_articulo":
                payload = s.ProductCreate(
                    name=e["nombre"], description=e["descripcion"], brand=e["marca"], model=e["modelo"],
                    category_id=e["categoria"], component_type_id=e["tipo_componente"],
                    tracking_mode="quantity" if e["seguimiento"] == "cantidad" else "individual",
                    asset_code_prefix=e["prefijo"],
                    unit_value=Decimal(e["valor"]) if e["valor"] is not None else None,
                    value_currency=e["moneda"] or "PYG",
                    attributes=[s.AttributeValueIn(attribute_definition_id=int(k), value=v) for k, v in e["caracteristicas"].items()],
                )
                creados[e["ref"]] = create_product_record(db, payload).id
            elif tipo == "crear_unidad":
                asset = create_asset_record(db, s.AssetCreate(
                    product_id=producto_id(e["articulo"]), manufacturer_serial=e["serie"], manufacturer_brand=e["fabricante"],
                    functional_status=e["estado"], observations=e["observaciones"], location_id=e["ubicacion"],
                ), user.id, note=f"Alta {FIRMA}")
                item["detalle"] = re.sub(r"código \S+$", f"código {asset.asset_code}", item["detalle"])
            elif tipo == "mover_unidad":
                move_asset(db, db.get(m.Asset, e["unidad"]), e["destino"], nota, user.id)
            elif tipo == "traslado":
                product = validate_quantity_product(db.get(m.Product, producto_id(e["articulo"])))
                apply_stock_transfer(db, product, ubicacion_id(e["origen"]), e["destino"], Decimal(e["cantidad"]), nota, user.id)
            else:
                product = validate_quantity_product(db.get(m.Product, producto_id(e["articulo"])))
                apply_stock_movement(db, product, ubicacion_id(e["ubicacion"]), MOVIMIENTOS[tipo], Decimal(e["cantidad"]), nota, user.id)
        except ValidationError as exc:
            raise HTTPException(status_code=400, detail=f"{item['titulo']}: datos inválidos.") from exc
        db.flush()  # el siguiente cambio parte del estado actualizado

    proposal.operations = items
    proposal.status = "applied"
    proposal.resolved_at = utcnow()


def aviso(proposal: m.AssistantProposal, editada: bool = False) -> dict:
    """Mensaje que se agrega al historial para que CIRA sepa qué pasó con la propuesta."""
    cambios = "; ".join(resumen_para_cira([item_vista(i) for i in proposal.operations]))
    if editada:
        texto_aviso = f"{AVISO} La persona editó la propuesta {proposal.id}; ahora contiene: {cambios}."
    elif proposal.status == "applied":
        texto_aviso = f"{AVISO} La persona confirmó la propuesta {proposal.id} y se aplicaron los cambios: {cambios}."
    else:
        texto_aviso = f"{AVISO} La persona canceló la propuesta {proposal.id}; no se aplicó ningún cambio."
    return {"role": "user", "content": [{"type": "text", "text": texto_aviso}]}
