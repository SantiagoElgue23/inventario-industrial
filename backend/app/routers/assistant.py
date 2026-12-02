"""Asistente CIRA (Control Inteligente de Recursos y Activos).

Consulta con herramientas de lectura (``assistant_tools``) que aplican los permisos
de la cuenta que pregunta, y prepara cambios de existencias (``assistant_cambios``)
que solo se aplican cuando la persona los confirma.

Las instrucciones (personalidad, reglas y estilo) están en ``cira_instrucciones.md``.

Configuración (variables de entorno del servidor):
- ``ANTHROPIC_API_KEY``: clave de la API de Claude. Sin ella, CIRA figura como no disponible.
- ``CIRA_MODELO``: modelo a usar (por defecto ``claude-opus-5-5``).
- ``CIRA_ESFUERZO``: ``low`` / ``medium`` / ``high``; menos esfuerzo responde más rápido y cuesta menos.

El historial completo de cada conversación (incluidos los bloques internos del
modelo) se guarda y se reenvía sin cambios: solo se agregan mensajes al final.
"""
from __future__ import annotations

import base64
import binascii
import hashlib
import json
import os
from functools import lru_cache
from pathlib import Path
from typing import Literal

import anthropic
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .. import assistant_cambios as cambios
from .. import assistant_tools as tools
from .. import models as m
from ..auth import CurrentUser, current_user
from ..common import utcnow
from ..database import get_db

router = APIRouter(prefix="/api/asistente", tags=["Asistente"])

NOMBRE = "CIRA"
MODELO_POR_DEFECTO = "claude-opus-5-5"
MAX_PASOS = 8            # llamadas al modelo por mensaje (cada consulta a herramientas suma una)
MAX_MENSAJES_USUARIO = 40
MAX_FOTOS_MENSAJE = 3
MAX_FOTOS_CONVERSACION = 12   # cada foto se reenvía en cada consulta: suma costo
MAX_BYTES_FOTO = 4 * 1024 * 1024
# Primeros bytes de cada formato, para no aceptar cualquier archivo con la extensión cambiada.
FIRMAS = {
    "image/jpeg": (b"\xff\xd8\xff",),
    "image/png": (b"\x89PNG\r\n\x1a\n",),
    "image/webp": (b"RIFF",),
    "image/gif": (b"GIF87a", b"GIF89a"),
}
FALLBACK_BETA = "server-side-fallback-2026-07-01"

INSTRUCCIONES = (Path(__file__).resolve().parents[1] / "cira_instrucciones.md").read_text(encoding="utf-8").strip()
HERRAMIENTAS = [*tools.HERRAMIENTAS, cambios.HERRAMIENTA]


# Cambia cuando cambian las instrucciones o las herramientas. El historial de una conversación
# solo puede reenviarse con la misma versión: si no, la API rechaza los bloques de pensamiento guardados.
VERSION = hashlib.sha256(
    (INSTRUCCIONES + json.dumps(HERRAMIENTAS, sort_keys=True, ensure_ascii=False)).encode()
).hexdigest()[:12]
CONVERSACION_ANTERIOR = (
    "CIRA se actualizó después de empezar esta conversación. Empezá una nueva conversación para seguir."
)


class FotoIn(BaseModel):
    media_type: Literal["image/jpeg", "image/png", "image/webp", "image/gif"]
    data: str = Field(min_length=1, max_length=6_000_000)  # base64


class MensajeIn(BaseModel):
    conversation_id: int | None = None
    text: str = Field(default="", max_length=2000)
    imagenes: list[FotoIn] = Field(default=[], max_length=MAX_FOTOS_MENSAJE)


class CaracteristicaOut(BaseModel):
    id: int
    nombre: str
    unidad: str | None = None
    requerida: bool


class CambioOut(BaseModel):
    titulo: str
    detalle: str
    faltan: list[str] = []
    # Datos editables en la tarjeta (ids en lugar de nombres); se validan de nuevo al guardar.
    entrada: dict
    etiquetas: dict[str, str] = {}
    caracteristicas: list[CaracteristicaOut] = []


class PropuestaOut(BaseModel):
    id: int
    estado: str
    cambios: list[CambioOut]
    nota: str | None = None
    completa: bool = True


class PropuestaEdicion(BaseModel):
    operaciones: list[dict] = Field(min_length=1, max_length=cambios.MAX_OPERACIONES)
    nota: str | None = Field(default=None, max_length=500)


class MensajeVisible(BaseModel):
    role: str
    text: str
    imagenes: list[str] = []
    propuesta: PropuestaOut | None = None


class RespuestaOut(BaseModel):
    conversation_id: int | None
    reply: str
    propuesta: PropuestaOut | None = None


class ConversacionOut(BaseModel):
    id: int
    title: str
    messages: list[MensajeVisible]
    vigente: bool


class ConversacionResumen(BaseModel):
    id: int
    title: str
    updated_at: str


class EstadoOut(BaseModel):
    nombre: str
    disponible: bool


# ============================================================
# CLIENTE Y CONFIGURACIÓN
# ============================================================


def configurado() -> bool:
    return bool(os.getenv("ANTHROPIC_API_KEY", "").strip())


def modelo() -> str:
    return os.getenv("CIRA_MODELO", "").strip() or MODELO_POR_DEFECTO


def esfuerzo() -> str:
    valor = os.getenv("CIRA_ESFUERZO", "").strip().lower()
    return valor if valor in ("low", "medium", "high") else "low"


@lru_cache(maxsize=1)
def crear_cliente() -> anthropic.Anthropic:
    return anthropic.Anthropic(timeout=90.0, max_retries=2)


def llamar_modelo(messages: list[dict]):
    """Una llamada a la API. Si el modelo rechaza la consulta por sus filtros de seguridad,
    la API la reintenta sola con el modelo alternativo recomendado (``fallbacks``)."""
    try:
        return crear_cliente().beta.messages.create(
            model=modelo(),
            max_tokens=16000,
            system=INSTRUCCIONES,
            tools=HERRAMIENTAS,
            messages=messages,
            output_config={"effort": esfuerzo()},
            cache_control={"type": "ephemeral"},
            betas=[FALLBACK_BETA],
            fallbacks="default",
        )
    except anthropic.AuthenticationError as exc:
        raise HTTPException(status_code=503, detail="La clave de la API de CIRA no es válida. Revisá ANTHROPIC_API_KEY en el servidor.") from exc
    except anthropic.PermissionDeniedError as exc:
        raise HTTPException(status_code=503, detail="La clave de la API de CIRA no tiene permiso para usar el modelo.") from exc
    except anthropic.RateLimitError as exc:
        raise HTTPException(status_code=503, detail="CIRA recibió demasiadas consultas o se alcanzó el límite de gasto. Reintentá en un momento.") from exc
    except anthropic.APIConnectionError as exc:
        raise HTTPException(status_code=503, detail="No hay conexión con el servicio de IA. Revisá la conexión a internet del servidor.") from exc
    except anthropic.APIStatusError as exc:
        raise HTTPException(status_code=502, detail=f"El servicio de IA respondió con un error ({exc.status_code}). Reintentá en un momento.") from exc


# ============================================================
# CONVERSACIONES
# ============================================================


def conversacion_propia(db: Session, user: CurrentUser, conversation_id: int, bloquear: bool = False) -> m.AssistantConversation:
    stmt = select(m.AssistantConversation).where(
        m.AssistantConversation.id == conversation_id,
        m.AssistantConversation.user_id == user.id,
    )
    if bloquear:
        stmt = stmt.with_for_update()  # evita que dos pestañas escriban la misma conversación a la vez
    conversation = db.scalar(stmt)
    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversación no encontrada")
    return conversation


def texto_de(content) -> str:
    if isinstance(content, str):
        return content
    return "\n".join(b.get("text", "") for b in content if b.get("type") == "text").strip()


def es_foto(bloque: dict) -> bool:
    return bloque.get("type") == "image" and bloque.get("source", {}).get("type") == "base64"


def fotos_de(messages: list[dict]) -> list[dict]:
    """Fotos enviadas por la persona, en orden: su posición es la que usa la dirección de cada foto."""
    return [
        b for message in messages
        if message["role"] == "user" and isinstance(message["content"], list)
        for b in message["content"] if es_foto(b)
    ]


def leer_foto(foto: FotoIn) -> dict:
    try:
        datos = base64.b64decode(foto.data, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise HTTPException(status_code=400, detail="La foto llegó dañada. Probá adjuntarla de nuevo.") from exc
    if len(datos) > MAX_BYTES_FOTO:
        raise HTTPException(status_code=400, detail="La foto es demasiado grande (máximo 4 MB).")
    if not datos.startswith(FIRMAS[foto.media_type]) or (foto.media_type == "image/webp" and datos[8:12] != b"WEBP"):
        raise HTTPException(status_code=400, detail="El archivo no es una foto válida (JPG, PNG, WebP o GIF).")
    return {"type": "image", "source": {"type": "base64", "media_type": foto.media_type, "data": foto.data}}


def mensajes_visibles(
    messages: list[dict], propuestas: dict[str, dict] | None = None, conversation_id: int | None = None,
) -> list[dict]:
    """Lo que ve la persona: sus preguntas (con sus fotos) y las respuestas finales de CIRA (sin pasos
    internos), con la tarjeta de cambios junto a la respuesta que la presentó."""
    propuestas = propuestas or {}
    visibles: list[dict] = []
    pendiente = None
    numero_foto = 0

    def soltar_pendiente():
        nonlocal pendiente
        if pendiente is not None:
            visibles.append({"role": "assistant", "text": "", "propuesta": pendiente})
            pendiente = None

    for message in messages:
        content = message["content"]
        if message["role"] == "user":
            if isinstance(content, list) and any(b.get("type") == "tool_result" for b in content):
                continue
            texto = texto_de(content)
            cantidad = sum(1 for b in content if es_foto(b)) if isinstance(content, list) else 0
            imagenes = [
                f"/api/asistente/conversaciones/{conversation_id}/imagenes/{numero_foto + i}" for i in range(cantidad)
            ]
            numero_foto += cantidad
            if (texto or imagenes) and not texto.startswith(cambios.AVISO):
                soltar_pendiente()
                visibles.append({"role": "user", "text": texto, "imagenes": imagenes})
        elif message["role"] == "assistant":
            if isinstance(content, list) and any(b.get("type") == "tool_use" for b in content):
                for b in content:
                    if b.get("type") == "tool_use" and b.get("id") in propuestas:
                        pendiente = propuestas[b["id"]]
                continue
            texto = texto_de(content)
            if texto:
                visibles.append({"role": "assistant", "text": texto, "propuesta": pendiente})
                pendiente = None
    soltar_pendiente()
    return visibles


def propuestas_de(db: Session, conversation: m.AssistantConversation) -> dict[str, dict]:
    rows = db.scalars(
        select(m.AssistantProposal).where(m.AssistantProposal.conversation_id == conversation.id)
    ).all()
    return {p.tool_use_id: cambios.vista(p) for p in rows}


def sumar_uso(conversation: m.AssistantConversation, usage) -> None:
    if usage is None:
        return
    conversation.input_tokens += usage.input_tokens or 0
    conversation.output_tokens += usage.output_tokens or 0
    conversation.cache_read_tokens += getattr(usage, "cache_read_input_tokens", None) or 0
    conversation.cache_write_tokens += getattr(usage, "cache_creation_input_tokens", None) or 0


# ============================================================
# ENDPOINTS
# ============================================================


@router.get("/estado", response_model=EstadoOut)
def estado():
    return {"nombre": NOMBRE, "disponible": configurado()}


@router.get("/conversaciones", response_model=list[ConversacionResumen])
def listar_conversaciones(db: Session = Depends(get_db), user: CurrentUser = Depends(current_user)):
    # Solo las columnas necesarias: el historial (con fotos) puede pesar bastante.
    rows = db.execute(
        select(m.AssistantConversation.id, m.AssistantConversation.title, m.AssistantConversation.updated_at)
        .where(m.AssistantConversation.user_id == user.id)
        .order_by(m.AssistantConversation.updated_at.desc(), m.AssistantConversation.id.desc())
        .limit(20)
    ).all()
    return [{"id": r.id, "title": r.title, "updated_at": tools.fecha(r.updated_at)} for r in rows]


@router.get("/conversaciones/{conversation_id}", response_model=ConversacionOut)
def obtener_conversacion(conversation_id: int, db: Session = Depends(get_db), user: CurrentUser = Depends(current_user)):
    conversation = conversacion_propia(db, user, conversation_id)
    return {
        "id": conversation.id,
        "title": conversation.title,
        "messages": mensajes_visibles(conversation.messages, propuestas_de(db, conversation), conversation.id),
        "vigente": conversation.prompt_version == VERSION,
    }


@router.delete("/conversaciones/{conversation_id}", status_code=204, response_class=Response)
def eliminar_conversacion(conversation_id: int, db: Session = Depends(get_db), user: CurrentUser = Depends(current_user)):
    """Borra la conversación con sus fotos y propuestas. Lo que ya se aplicó en el inventario
    no se toca: los movimientos y altas guardan su propia auditoría."""
    conversation = conversacion_propia(db, user, conversation_id, bloquear=True)
    # Explícito (además del ON DELETE CASCADE) para que funcione igual en SQLite.
    for proposal in db.scalars(
        select(m.AssistantProposal).where(m.AssistantProposal.conversation_id == conversation.id)
    ):
        db.delete(proposal)
    db.delete(conversation)
    db.commit()
    return Response(status_code=204)


@router.get("/conversaciones/{conversation_id}/imagenes/{numero}", response_class=Response)
def obtener_foto(conversation_id: int, numero: int, db: Session = Depends(get_db), user: CurrentUser = Depends(current_user)):
    conversation = conversacion_propia(db, user, conversation_id)
    fotos = fotos_de(conversation.messages)
    if not 0 <= numero < len(fotos):
        raise HTTPException(status_code=404, detail="Foto no encontrada")
    source = fotos[numero]["source"]
    # El historial solo crece: la foto de una dirección no cambia nunca.
    return Response(
        content=base64.b64decode(source["data"]), media_type=source["media_type"],
        headers={"Cache-Control": "private, max-age=604800, immutable"},
    )


@router.post("/mensajes", response_model=RespuestaOut)
def enviar_mensaje(
    payload: MensajeIn,
    response: Response,
    db: Session = Depends(get_db),
    user: CurrentUser = Depends(current_user),
):
    if not configurado():
        raise HTTPException(status_code=503, detail="CIRA todavía no está configurado en el servidor (falta ANTHROPIC_API_KEY).")
    texto = payload.text.strip()
    if not texto and not payload.imagenes:
        raise HTTPException(status_code=400, detail="Escribí una consulta.")
    fotos = [leer_foto(foto) for foto in payload.imagenes]

    if payload.conversation_id is None:
        conversation = m.AssistantConversation(
            user_id=user.id, title=texto[:120] or "Foto", messages=[], model=modelo(), prompt_version=VERSION,
            input_tokens=0, output_tokens=0, cache_read_tokens=0, cache_write_tokens=0,
        )
        db.add(conversation)
        db.flush()  # las propuestas necesitan el id de la conversación
    else:
        conversation = conversacion_propia(db, user, payload.conversation_id, bloquear=True)
        if conversation.prompt_version != VERSION:
            raise HTTPException(status_code=409, detail=CONVERSACION_ANTERIOR)
        preguntas = sum(1 for v in mensajes_visibles(conversation.messages) if v["role"] == "user")
        if preguntas >= MAX_MENSAJES_USUARIO:
            raise HTTPException(status_code=409, detail="Esta conversación ya es muy larga. Empezá una nueva conversación.")
        if fotos and len(fotos_de(conversation.messages)) + len(fotos) > MAX_FOTOS_CONVERSACION:
            raise HTTPException(
                status_code=409,
                detail=f"Esta conversación ya tiene muchas fotos (máximo {MAX_FOTOS_CONVERSACION}). Empezá una nueva conversación.",
            )

    messages = list(conversation.messages or [])
    # Las fotos van antes del texto.
    messages.append({"role": "user", "content": [*fotos, *([{"type": "text", "text": texto}] if texto else [])]})

    reply = None
    guardar = True
    creadas: list[m.AssistantProposal] = []
    for _ in range(MAX_PASOS):
        result = llamar_modelo(messages)
        sumar_uso(conversation, result.usage)

        if result.stop_reason == "refusal":
            # No se guarda el turno rechazado: su contenido puede estar vacío o incompleto.
            reply = "No puedo ayudarte con esa consulta. Probá reformularla o consultá en las pantallas del sistema."
            guardar = False
            break

        messages.append({"role": "assistant", "content": [b.to_dict(mode="json") for b in result.content]})
        pedidos = [b for b in result.content if b.type == "tool_use"]
        if result.stop_reason == "tool_use" and pedidos:
            resultados = []
            for pedido in pedidos:
                if pedido.name == cambios.NOMBRE:
                    contenido, es_error, nueva = cambios.proponer(db, user, conversation, pedido.id, pedido.input)
                    if nueva is not None:
                        creadas.append(nueva)
                else:
                    contenido, es_error = tools.ejecutar(db, user, pedido.name, pedido.input)
                resultados.append({
                    "type": "tool_result", "tool_use_id": pedido.id,
                    "content": contenido, **({"is_error": True} if es_error else {}),
                })
            messages.append({"role": "user", "content": resultados})
            continue

        reply = texto_de(messages[-1]["content"])
        if result.stop_reason == "max_tokens":
            reply = (reply + "\n\n(La respuesta quedó cortada. Pedime solo la parte que te falta.)").strip()
        break

    if reply is None:
        reply = "La consulta necesitó demasiados pasos. Probá con una pregunta más concreta."
    elif not reply:
        reply = "No obtuve una respuesta. Probá de nuevo."

    if guardar:
        conversation.messages = messages  # lista nueva: SQLAlchemy detecta el cambio del JSON
    else:
        # El turno rechazado no queda en el historial: tampoco sus propuestas.
        for creada in creadas:
            db.delete(creada)
        creadas = []
    conversation.updated_at = utcnow()
    db.commit()
    if not guardar and payload.conversation_id is None and not conversation.messages:
        # Conversación nueva que solo contenía el turno rechazado: no se lista.
        db.delete(conversation)
        db.commit()
        return {"conversation_id": None, "reply": reply}
    response.headers["Cache-Control"] = "no-store"
    return {
        "conversation_id": conversation.id,
        "reply": reply,
        "propuesta": cambios.vista(creadas[-1]) if creadas else None,
    }


# ============================================================
# PROPUESTAS DE CAMBIOS
# ============================================================

PROPUESTA_RESUELTA = {
    "applied": "Estos cambios ya se aplicaron.",
    "cancelled": "Esta propuesta fue cancelada.",
    "replaced": "CIRA preparó una propuesta más nueva en esta conversación; usá esa.",
}


def propuesta_pendiente(
    db: Session, user: CurrentUser, proposal_id: int,
) -> tuple[m.AssistantProposal, m.AssistantConversation]:
    proposal = db.scalar(select(m.AssistantProposal).where(
        m.AssistantProposal.id == proposal_id, m.AssistantProposal.user_id == user.id,
    ))
    if proposal is None:
        raise HTTPException(status_code=404, detail="Propuesta no encontrada")
    # Mismo orden de bloqueo que al enviar un mensaje (conversación y después propuestas), para no trabarse.
    conversation = conversacion_propia(db, user, proposal.conversation_id, bloquear=True)
    db.refresh(proposal, with_for_update=True)
    if proposal.status != "pending":
        raise HTTPException(
            status_code=409, detail=PROPUESTA_RESUELTA.get(proposal.status, "La propuesta ya no está pendiente."),
        )
    return proposal, conversation


@router.post("/propuestas/{proposal_id}/confirmar", response_model=PropuestaOut)
def confirmar_propuesta(proposal_id: int, db: Session = Depends(get_db), user: CurrentUser = Depends(current_user)):
    """Aplica todos los cambios de la propuesta en una sola transacción: todos o ninguno."""
    proposal, conversation = propuesta_pendiente(db, user, proposal_id)
    try:
        cambios.aplicar(db, user, proposal)
        conversation.messages = [*conversation.messages, cambios.aviso(proposal)]
        db.commit()
    except HTTPException as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail=f"No se aplicó ningún cambio: {exc.detail}") from exc
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="No se aplicó ningún cambio por un conflicto de datos. Reintentá.") from exc
    return cambios.vista(proposal)


@router.put("/propuestas/{proposal_id}", response_model=PropuestaOut)
def editar_propuesta(
    proposal_id: int, payload: PropuestaEdicion, db: Session = Depends(get_db), user: CurrentUser = Depends(current_user),
):
    """Guarda lo que la persona completó o corrigió en la tarjeta, validándolo como si lo hubiera propuesto CIRA."""
    proposal, conversation = propuesta_pendiente(db, user, proposal_id)
    try:
        cambios.editar(db, user, proposal, payload.operaciones, payload.nota)
    except tools.ErrorHerramienta as exc:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(exc).removeprefix("No se preparó la propuesta. ")) from exc
    conversation.messages = [*conversation.messages, cambios.aviso(proposal, editada=True)]
    db.commit()
    return cambios.vista(proposal)


@router.post("/propuestas/{proposal_id}/cancelar", response_model=PropuestaOut)
def cancelar_propuesta(proposal_id: int, db: Session = Depends(get_db), user: CurrentUser = Depends(current_user)):
    proposal, conversation = propuesta_pendiente(db, user, proposal_id)
    proposal.status = "cancelled"
    proposal.resolved_at = utcnow()
    conversation.messages = [*conversation.messages, cambios.aviso(proposal)]
    db.commit()
    return cambios.vista(proposal)
