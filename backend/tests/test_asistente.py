"""Pruebas del asistente CIRA con un cliente simulado: no llaman a la API real ni gastan saldo."""
import base64
import copy
import json
import os
from pathlib import Path
import sys

os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import assistant_tools as tools
from app import auth as authmod
from app import models as m
from app.auth import CurrentUser
from app.database import Base, get_db
from app.main import app
from app.routers import assistant


# ============================================================
# CLIENTE SIMULADO
# ============================================================


class Bloque:
    def __init__(self, **data):
        self.__dict__.update(data)
        self._data = data

    def to_dict(self, mode="python"):
        return dict(self._data)


class Uso:
    input_tokens = 100
    output_tokens = 20
    cache_read_input_tokens = 50
    cache_creation_input_tokens = 0


class Respuesta:
    def __init__(self, stop_reason, *bloques):
        self.stop_reason = stop_reason
        self.content = list(bloques)
        self.usage = Uso()


class ClienteFalso:
    """Devuelve las respuestas preparadas en orden y guarda lo que recibió cada llamada."""

    def __init__(self, respuestas):
        self.respuestas = list(respuestas)
        self.llamadas = []
        self.beta = self
        self.messages = self

    def create(self, **kwargs):
        self.llamadas.append(copy.deepcopy(kwargs))
        return self.respuestas.pop(0)


def pide_herramienta(nombre, entrada, id_="toolu_1"):
    return Respuesta("tool_use", Bloque(type="tool_use", id=id_, name=nombre, input=entrada))


def responde(texto):
    return Respuesta("end_turn", Bloque(type="text", text=texto))


# ============================================================
# DATOS
# ============================================================


@pytest.fixture
def env(monkeypatch):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine, expire_on_commit=False)
    with sessions() as db:
        for name in ("master", "admin", "user"):
            db.add(m.AppUser(username=name, role=name, password_hash=authmod.hash_password("SecureTestPassword1234")))
        deposito = m.Location(name="Depósito", location_type="warehouse")
        db.add(deposito)
        db.flush()
        a3 = m.Location(name="Estantería A3", location_type="shelf", parent_id=deposito.id)
        d1 = m.Location(name="Estantería D1", location_type="shelf", parent_id=deposito.id)
        db.add_all([a3, d1])
        mecha = m.Product(name="Mecha 5,5 mm", tracking_mode="quantity", unit_value=1000, value_currency="PYG")
        otra = m.Product(name="Mecha 7 mm", tracking_mode="quantity")
        db.add_all([mecha, otra])
        db.flush()
        db.add(m.StockBalance(product_id=mecha.id, location_id=a3.id, quantity=5, verified=True))
        db.commit()

    def override_db():
        with sessions() as db:
            yield db

    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-prueba")
    app.dependency_overrides[get_db] = override_db
    with TestClient(app) as http:
        yield http, sessions
    app.dependency_overrides.clear()
    engine.dispose()


def login(http, role):
    r = http.post("/api/auth/login", json={"username": role, "password": "SecureTestPassword1234"})
    assert r.status_code == 200, r.text


def usar_cliente(monkeypatch, respuestas) -> ClienteFalso:
    cliente = ClienteFalso(respuestas)
    monkeypatch.setattr(assistant, "crear_cliente", lambda: cliente)
    return cliente


def resultado_herramienta(llamada) -> dict:
    ultimo = llamada["messages"][-1]
    assert ultimo["role"] == "user"
    return json.loads(ultimo["content"][0]["content"])


# ============================================================
# PRUEBAS
# ============================================================


def test_sin_clave_cira_no_esta_disponible(env, monkeypatch):
    http, _ = env
    monkeypatch.delenv("ANTHROPIC_API_KEY")
    login(http, "user")
    assert http.get("/api/asistente/estado").json() == {"nombre": "CIRA", "disponible": False}
    assert http.post("/api/asistente/mensajes", json={"text": "hola"}).status_code == 503


def test_requiere_sesion(env):
    http, _ = env
    assert http.post("/api/asistente/mensajes", json={"text": "hola"}).status_code == 401


def test_consulta_con_herramienta_y_conversacion_guardada(env, monkeypatch):
    http, sessions = env
    cliente = usar_cliente(monkeypatch, [
        pide_herramienta("buscar_articulos", {"texto": "mecha 5.5"}),
        responde("- Mecha 5,5 mm: 5 uds. (Depósito / Estantería A3)"),
    ])
    login(http, "admin")
    r = http.post("/api/asistente/mensajes", json={"text": "¿Hay mechas de 5.5?"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert "5 uds." in body["reply"]

    # "5.5" encontró "5,5"; la cuenta admin ve el valor unitario.
    datos = resultado_herramienta(cliente.llamadas[1])
    assert [a["nombre"] for a in datos["articulos"]] == ["Mecha 5,5 mm"]
    assert datos["articulos"][0]["existencia_total"] == "5"
    assert datos["articulos"][0]["valor_unitario"] == "1000 PYG"

    # El historial completo se reenvía sin cambios y solo crece al final.
    assert cliente.llamadas[1]["messages"][:1] == cliente.llamadas[0]["messages"]

    conversacion = http.get(f"/api/asistente/conversaciones/{body['conversation_id']}").json()
    assert [msg["role"] for msg in conversacion["messages"]] == ["user", "assistant"]
    with sessions() as db:
        guardada = db.get(m.AssistantConversation, body["conversation_id"])
        assert guardada.input_tokens == 200 and guardada.output_tokens == 40


def test_cuenta_user_no_recibe_importes(env, monkeypatch):
    http, _ = env
    cliente = usar_cliente(monkeypatch, [
        pide_herramienta("buscar_articulos", {"texto": "mecha"}),
        responde("Hay dos mechas."),
    ])
    login(http, "user")
    assert http.post("/api/asistente/mensajes", json={"text": "mechas"}).status_code == 200
    datos = resultado_herramienta(cliente.llamadas[1])
    assert datos["valores_visibles"] is False
    assert all("valor_unitario" not in a for a in datos["articulos"])


def test_conversacion_ajena_no_se_puede_ver_ni_continuar(env, monkeypatch):
    http, _ = env
    usar_cliente(monkeypatch, [responde("Hola, soy CIRA.")])
    login(http, "admin")
    conversation_id = http.post("/api/asistente/mensajes", json={"text": "hola"}).json()["conversation_id"]

    login(http, "user")
    assert http.get(f"/api/asistente/conversaciones/{conversation_id}").status_code == 404
    assert http.post("/api/asistente/mensajes", json={"conversation_id": conversation_id, "text": "hola"}).status_code == 404
    assert http.get("/api/asistente/conversaciones").json() == []


def test_herramienta_con_error_se_informa_al_modelo(env, monkeypatch):
    http, _ = env
    cliente = usar_cliente(monkeypatch, [
        pide_herramienta("existencias_de_articulo", {"articulo_id": 999}),
        responde("No encontré ese artículo."),
    ])
    login(http, "user")
    assert http.post("/api/asistente/mensajes", json={"text": "artículo 999"}).status_code == 200
    resultado = cliente.llamadas[1]["messages"][-1]["content"][0]
    assert resultado["is_error"] is True


def test_contenido_de_ubicacion_por_nombre_corto(env):
    _, sessions = env
    user = CurrentUser(id=3, username="user", role="user")
    with sessions() as db:
        contenido = tools.contenido_de_ubicacion(db, user, "a3")
        assert contenido["ubicacion"] == "Depósito / Estantería A3"
        assert contenido["articulos"] == [{"articulo": "Mecha 5,5 mm", "cantidad": "5", "ubicacion": "Depósito / Estantería A3"}]
        # El depósito incluye lo que hay en sus estanterías.
        assert tools.contenido_de_ubicacion(db, user, "Depósito")["incluye_sububicaciones"] is True
        with pytest.raises(tools.ErrorHerramienta):
            tools.contenido_de_ubicacion(db, user, "Z9")


def test_rechazo_del_modelo_no_rompe_la_conversacion(env, monkeypatch):
    http, _ = env
    usar_cliente(monkeypatch, [Respuesta("refusal")])
    login(http, "user")
    r = http.post("/api/asistente/mensajes", json={"text": "algo"})
    assert r.status_code == 200
    assert r.json()["conversation_id"] is None
    assert http.get("/api/asistente/conversaciones").json() == []


def test_asociaciones_robot_controlador(env):
    _, sessions = env
    user = CurrentUser(id=3, username="user", role="user")
    with sessions() as db:
        robot_modelo = m.Product(name="KR 270 R2700 ultra", tracking_mode="individual", asset_code_prefix="KR270")
        ctrl_modelo = m.Product(name="KR C4", tracking_mode="individual", asset_code_prefix="KRC4")
        db.add_all([robot_modelo, ctrl_modelo])
        db.flush()
        robot = m.Asset(asset_code="C-KR270-01", product_id=robot_modelo.id, functional_status="functional")
        ctrl = m.Asset(asset_code="C-KRC4-01", product_id=ctrl_modelo.id, functional_status="functional", manufacturer_serial="242351")
        db.add_all([robot, ctrl])
        db.flush()
        db.add(m.AssetRelationship(source_asset_id=robot.id, target_asset_id=ctrl.id, relationship_type="controller"))
        db.commit()

        lista = tools.listar_asociaciones(db, user)["robots_con_componentes"]
        assert lista[0]["robot"] == "KR 270 R2700 ultra (código C-KR270-01)"
        assert lista[0]["componentes"][0]["rol"] == "controlador"
        assert "242351" in lista[0]["componentes"][0]["unidad"]

        # La asociación también figura al buscar la unidad, en ambos sentidos.
        controlador = tools.buscar_unidades(db, user, "242351")["unidades"][0]
        assert controlador["asociaciones"] == ["es controlador de KR 270 R2700 ultra (código C-KR270-01)"]


def test_conversacion_de_version_anterior_no_se_continua(env, monkeypatch):
    http, sessions = env
    usar_cliente(monkeypatch, [responde("Hola.")])
    login(http, "user")
    conversation_id = http.post("/api/asistente/mensajes", json={"text": "hola"}).json()["conversation_id"]
    with sessions() as db:
        db.get(m.AssistantConversation, conversation_id).prompt_version = "anterior"
        db.commit()
    assert http.get(f"/api/asistente/conversaciones/{conversation_id}").json()["vigente"] is False
    r = http.post("/api/asistente/mensajes", json={"conversation_id": conversation_id, "text": "sigo"})
    assert r.status_code == 409


# ============================================================
# CAMBIOS CON CONFIRMACIÓN
# ============================================================


def saldos(sessions) -> dict:
    from sqlalchemy import select
    with sessions() as db:
        rows = db.execute(
            select(m.Product.name, m.Location.name, m.StockBalance.quantity)
            .join(m.Product, m.StockBalance.product_id == m.Product.id)
            .join(m.Location, m.StockBalance.location_id == m.Location.id)
        ).all()
        return {(p, l): float(q) for p, l, q in rows}


def proponer(monkeypatch, http, operaciones, nota=None):
    entrada = {"operaciones": operaciones, **({"nota": nota} if nota else {})}
    cliente = usar_cliente(monkeypatch, [
        pide_herramienta("proponer_cambios", entrada),
        responde("Te dejé los cambios para confirmar."),
    ])
    r = http.post("/api/asistente/mensajes", json={"text": "pasá 3 mechas de A3 a D1"})
    assert r.status_code == 200, r.text
    return r.json(), cliente


def test_traslado_propuesto_se_aplica_solo_al_confirmar(env, monkeypatch):
    http, sessions = env
    login(http, "user")
    body, cliente = proponer(monkeypatch, http, [
        {"tipo": "traslado", "articulo_id": 1, "cantidad": 3, "origen": "A3", "destino": "D1"},
    ], nota="Para el trabajo de soldadura")
    propuesta = body["propuesta"]
    assert propuesta["estado"] == "pending"
    assert [(c["titulo"], c["detalle"], c["faltan"]) for c in propuesta["cambios"]] == [(
        "Trasladar 3 uds. de Mecha 5,5 mm",
        "Depósito / Estantería A3: 5 → 2 · Depósito / Estantería D1: 0 → 3",
        [],
    )]
    # CIRA recibe el resumen y la advertencia de que todavía no se aplicó nada.
    assert "Todavía no se aplicó nada" in resultado_herramienta(cliente.llamadas[1])["nota"]
    assert saldos(sessions) == {("Mecha 5,5 mm", "Estantería A3"): 5.0}

    r = http.post(f"/api/asistente/propuestas/{propuesta['id']}/confirmar")
    assert r.status_code == 200, r.text
    assert r.json()["estado"] == "applied"
    assert saldos(sessions) == {("Mecha 5,5 mm", "Estantería A3"): 2.0, ("Mecha 5,5 mm", "Estantería D1"): 3.0}
    with sessions() as db:
        traslado = db.query(m.StockTransfer).one()
        assert traslado.created_by_id == 3
        assert traslado.note == "Para el trabajo de soldadura (vía CIRA)"
        conversacion = db.get(m.AssistantConversation, body["conversation_id"])
        assert conversacion.messages[-1]["content"][0]["text"].startswith("[Aviso del sistema] La persona confirmó")

    # El aviso no se muestra como mensaje; la tarjeta queda junto a la respuesta de CIRA.
    visibles = http.get(f"/api/asistente/conversaciones/{body['conversation_id']}").json()["messages"]
    assert [v["role"] for v in visibles] == ["user", "assistant"]
    assert visibles[1]["propuesta"]["estado"] == "applied"

    # No se puede aplicar dos veces.
    assert http.post(f"/api/asistente/propuestas/{propuesta['id']}/confirmar").status_code == 409


def test_propuesta_invalida_se_informa_y_no_se_guarda(env, monkeypatch):
    http, sessions = env
    login(http, "user")
    body, cliente = proponer(monkeypatch, http, [
        {"tipo": "retiro", "articulo_id": 1, "cantidad": 8, "ubicacion": "A3"},
        {"tipo": "ingreso", "articulo_id": 2, "cantidad": 1, "ubicacion": "Estantería"},
    ])
    assert body["propuesta"] is None
    error = cliente.llamadas[1]["messages"][-1]["content"][0]
    assert error["is_error"] is True
    assert "no alcanza para retirar 8" in error["content"]
    assert "coincide con varias ubicaciones" in error["content"]
    with sessions() as db:
        assert db.query(m.AssistantProposal).count() == 0


def test_confirmacion_es_todo_o_nada_y_revalida_existencias(env, monkeypatch):
    http, sessions = env
    login(http, "admin")
    body, _ = proponer(monkeypatch, http, [
        {"tipo": "ingreso", "articulo_id": 2, "cantidad": 4, "ubicacion": "D1"},
        {"tipo": "retiro", "articulo_id": 1, "cantidad": 5, "ubicacion": "A3"},
    ])
    # Mientras tanto alguien retiró mechas desde la pantalla de Movimientos.
    with sessions() as db:
        a3 = db.query(m.Location).filter_by(name="Estantería A3").one()
    r = http.post("/api/products/1/movements", json={"location_id": a3.id, "movement_type": "exit", "quantity": 2})
    assert r.status_code == 201, r.text

    r = http.post(f"/api/asistente/propuestas/{body['propuesta']['id']}/confirmar")
    assert r.status_code == 409
    assert r.json()["detail"].startswith("No se aplicó ningún cambio")
    # El ingreso tampoco se aplicó y la propuesta sigue pendiente.
    assert saldos(sessions) == {("Mecha 5,5 mm", "Estantería A3"): 3.0}
    with sessions() as db:
        assert db.query(m.AssistantProposal).one().status == "pending"


def test_propuesta_ajena_cancelada_y_reemplazada(env, monkeypatch):
    http, sessions = env
    login(http, "admin")
    primera, _ = proponer(monkeypatch, http, [{"tipo": "ingreso", "articulo_id": 2, "cantidad": 1, "ubicacion": "D1"}])
    login(http, "user")
    assert http.post(f"/api/asistente/propuestas/{primera['propuesta']['id']}/confirmar").status_code == 404

    login(http, "admin")
    usar_cliente(monkeypatch, [
        pide_herramienta("proponer_cambios", {"operaciones": [{"tipo": "ajuste", "articulo_id": 1, "cantidad": 7, "ubicacion": "A3"}]}),
        responde("Listo para confirmar."),
    ])
    segunda = http.post("/api/asistente/mensajes", json={
        "conversation_id": primera["conversation_id"], "text": "mejor ajustá las mechas a 7",
    }).json()
    assert segunda["propuesta"]["cambios"][0]["titulo"] == "Ajustar por conteo: Mecha 5,5 mm = 7 uds."
    assert http.post(f"/api/asistente/propuestas/{primera['propuesta']['id']}/confirmar").status_code == 409

    r = http.post(f"/api/asistente/propuestas/{segunda['propuesta']['id']}/cancelar")
    assert r.json()["estado"] == "cancelled"
    assert saldos(sessions) == {("Mecha 5,5 mm", "Estantería A3"): 5.0}


def test_existencias_sin_ubicacion_se_pueden_retirar_y_trasladar(env, monkeypatch):
    http, sessions = env
    with sessions() as db:
        db.add(m.StockBalance(product_id=1, location_id=None, quantity=4, verified=True))
        db.commit()
    login(http, "user")
    body, _ = proponer(monkeypatch, http, [
        {"tipo": "retiro", "articulo_id": 1, "cantidad": 3, "ubicacion": "Sin ubicación identificada"},
        {"tipo": "traslado", "articulo_id": 1, "cantidad": 1, "origen": "sin ubicacion", "destino": "D1"},
    ])
    assert body["propuesta"]["cambios"][0]["detalle"] == "Sin ubicación identificada: 4 → 1"
    assert http.post(f"/api/asistente/propuestas/{body['propuesta']['id']}/confirmar").status_code == 200
    with sessions() as db:
        sin = db.query(m.StockBalance).filter(m.StockBalance.location_id.is_(None)).one()
        assert float(sin.quantity) == 0

    # Hacia "sin ubicación" no se ingresa nada.
    body, cliente = proponer(monkeypatch, http, [
        {"tipo": "ingreso", "articulo_id": 1, "cantidad": 1, "ubicacion": "sin ubicación"},
    ])
    assert body["propuesta"] is None
    assert "ubicación real" in cliente.llamadas[1]["messages"][-1]["content"][0]["content"]


# ============================================================
# ALTAS, UNIDADES Y TARJETAS EDITABLES
# ============================================================


def test_alta_de_articulo_con_ingreso_y_dato_completado_en_la_tarjeta(env, monkeypatch):
    http, sessions = env
    with sessions() as db:
        db.add(m.Category(name="Insumos"))
        db.commit()
    login(http, "user")
    # "Agregá 10 manzanas": no existe, CIRA lo da de alta y deja la ubicación para completar.
    body, cliente = proponer(monkeypatch, http, [
        {"tipo": "crear_articulo", "ref": "manzana", "nombre": "Manzana", "seguimiento": "cantidad", "categoria": "insumos"},
        {"tipo": "ingreso", "articulo_ref": "manzana", "cantidad": 10},
    ])
    propuesta = body["propuesta"]
    assert propuesta["completa"] is False
    assert propuesta["cambios"][0]["titulo"] == "Crear artículo: Manzana"
    assert propuesta["cambios"][1]["faltan"] == ["ubicación"]
    assert "falta completar: ubicación" in resultado_herramienta(cliente.llamadas[1])["cambios"][1]

    # No se puede confirmar con datos faltantes.
    r = http.post(f"/api/asistente/propuestas/{propuesta['id']}/confirmar")
    assert r.status_code == 409 and "Faltan datos" in r.json()["detail"]

    # La persona completa la ubicación en la tarjeta.
    with sessions() as db:
        d1 = db.query(m.Location).filter_by(name="Estantería D1").one().id
    operaciones = [c["entrada"] for c in propuesta["cambios"]]
    operaciones[1]["ubicacion"] = d1
    r = http.put(f"/api/asistente/propuestas/{propuesta['id']}", json={"operaciones": operaciones})
    assert r.status_code == 200, r.text
    assert r.json()["completa"] is True
    assert r.json()["cambios"][1]["detalle"] == "Depósito / Estantería D1: 0 → 10"

    assert http.post(f"/api/asistente/propuestas/{propuesta['id']}/confirmar").status_code == 200
    with sessions() as db:
        manzana = db.query(m.Product).filter_by(name="Manzana").one()
        assert manzana.category.name == "Insumos" and manzana.tracking_mode == "quantity"
        assert saldos(sessions)[("Manzana", "Estantería D1")] == 10.0
        textos = [msg["content"][0]["text"] for msg in db.get(m.AssistantConversation, body["conversation_id"]).messages
                  if msg["role"] == "user" and isinstance(msg["content"], list) and msg["content"][0].get("type") == "text"]
        assert any("editó la propuesta" in t for t in textos)


def test_no_se_crea_un_articulo_que_ya_existe(env, monkeypatch):
    http, _ = env
    login(http, "user")
    body, cliente = proponer(monkeypatch, http, [{"tipo": "crear_articulo", "nombre": "mecha 7 mm"}])
    assert body["propuesta"] is None
    assert "ya existe el artículo 'Mecha 7 mm'" in cliente.llamadas[1]["messages"][-1]["content"][0]["content"]


def test_alta_de_modelo_por_unidad_con_sus_unidades_y_traslado(env, monkeypatch):
    http, sessions = env
    login(http, "admin")
    body, _ = proponer(monkeypatch, http, [
        {"tipo": "crear_articulo", "ref": "krc4", "nombre": "Controlador KUKA KR C4", "seguimiento": "unidad",
         "marca": "KUKA", "prefijo": "krc4"},
        {"tipo": "crear_unidad", "articulo_ref": "krc4", "serie": "123", "ubicacion": "A3", "estado": "operativo"},
        {"tipo": "crear_unidad", "articulo_ref": "krc4", "serie": "456", "ubicacion": "A3"},
    ])
    cambios = body["propuesta"]["cambios"]
    assert [c["titulo"] for c in cambios[1:]] == ["Crear unidad de Controlador KUKA KR C4"] * 2
    assert cambios[1]["detalle"] == "Serie 123 (KUKA) · Depósito / Estantería A3 · operativo · código C-KRC4-01"
    assert cambios[2]["detalle"].endswith("código C-KRC4-02")
    assert http.post(f"/api/asistente/propuestas/{body['propuesta']['id']}/confirmar").status_code == 200

    with sessions() as db:
        unidad = db.query(m.Asset).filter_by(asset_code="C-KRC4-01").one()
        assert unidad.manufacturer_brand == "KUKA" and unidad.functional_status == "functional"
        alta = db.query(m.AssetLocationChange).filter_by(asset_id=unidad.id).one()
        assert alta.note == "Alta vía CIRA" and alta.created_by_id == 2

    # Mover una unidad queda en su historial; repetir la misma serie no se permite.
    body, _ = proponer(monkeypatch, http, [{"tipo": "mover_unidad", "codigo": "c-krc4-01", "destino": "D1"}])
    assert body["propuesta"]["cambios"][0]["titulo"] == "Mover Controlador KUKA KR C4 (serie 123)"
    assert body["propuesta"]["cambios"][0]["detalle"] == "Depósito / Estantería A3 → Depósito / Estantería D1 · código C-KRC4-01"
    assert http.post(f"/api/asistente/propuestas/{body['propuesta']['id']}/confirmar").status_code == 200
    detalle = http.get(f"/api/assets/{unidad.id}").json()
    assert detalle["location_name"] == "Estantería D1"
    assert [h["to_location"] for h in detalle["location_history"]] == ["Depósito / Estantería D1", "Depósito / Estantería A3"]

    body, cliente = proponer(monkeypatch, http, [
        {"tipo": "crear_unidad", "articulo_id": unidad.product_id, "serie": "123", "ubicacion": "D1"},
    ])
    assert "ya está registrada como C-KRC4-01" in cliente.llamadas[1]["messages"][-1]["content"][0]["content"]


def test_solo_master_carga_valores_desde_cira(env, monkeypatch):
    http, _ = env
    login(http, "admin")
    body, cliente = proponer(monkeypatch, http, [
        {"tipo": "crear_articulo", "nombre": "Pinza", "valor": 50, "moneda": "USD"},
    ])
    assert body["propuesta"] is None
    assert "solo una cuenta master" in cliente.llamadas[1]["messages"][-1]["content"][0]["content"]


def test_catalogo_y_cambio_de_ubicacion_desde_la_ficha(env):
    http, sessions = env
    with sessions() as db:
        tipo = m.ComponentType(name="Fuentes")
        db.add(tipo); db.flush()
        db.add(m.AttributeDefinition(component_type_id=tipo.id, name="Tensión", unit="V", required=True))
        db.add(m.Product(name="Robot", tracking_mode="individual", asset_code_prefix="RB"))
        db.commit()
        user = CurrentUser(id=3, username="user", role="user")
        datos = tools.catalogo(db, user)
        assert datos["tipos_de_componente"][0]["caracteristicas"] == ["Tensión (V) — obligatoria"]
        assert datos["prefijos_en_uso"] == ["RB → Robot"]

    login(http, "user")
    r = http.post("/api/assets", json={"product_id": 3, "location_id": 2})
    assert r.status_code == 201, r.text
    asset_id = r.json()["id"]
    assert http.put(f"/api/assets/{asset_id}", json={"location_id": 3}).status_code == 200
    historial = http.get(f"/api/assets/{asset_id}").json()["location_history"]
    assert [(h["from_location"], h["to_location"], h["created_by"]) for h in historial] == [
        ("Depósito / Estantería A3", "Depósito / Estantería D1", "user"),
        (None, "Depósito / Estantería A3", "user"),
    ]


# ============================================================
# FOTOS
# ============================================================

JPEG = base64.b64encode(b"\xff\xd8\xff\xe0" + b"0" * 64).decode()
PNG = base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"0" * 64).decode()


def test_foto_llega_al_modelo_y_se_puede_ver(env, monkeypatch):
    http, _ = env
    cliente = usar_cliente(monkeypatch, [responde("Es una mecha de 5,5 mm."), responde("Hay 5 uds.")])
    login(http, "user")
    r = http.post("/api/asistente/mensajes", json={"imagenes": [{"media_type": "image/jpeg", "data": JPEG}]})
    assert r.status_code == 200, r.text
    conversation_id = r.json()["conversation_id"]

    # Solo la foto, sin texto: el bloque de imagen va tal cual al modelo.
    contenido = cliente.llamadas[0]["messages"][0]["content"]
    assert contenido == [{"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": JPEG}}]

    r = http.post("/api/asistente/mensajes", json={
        "conversation_id": conversation_id, "text": "¿Cuántas hay?",
        "imagenes": [{"media_type": "image/png", "data": PNG}],
    })
    assert r.status_code == 200, r.text
    contenido = cliente.llamadas[1]["messages"][-1]["content"]
    assert [b["type"] for b in contenido] == ["image", "text"]

    conversacion = http.get(f"/api/asistente/conversaciones/{conversation_id}").json()
    assert conversacion["title"] == "Foto"
    usuario = [msg for msg in conversacion["messages"] if msg["role"] == "user"]
    assert usuario[0]["text"] == "" and usuario[1]["text"] == "¿Cuántas hay?"
    segunda = usuario[1]["imagenes"]
    assert segunda == [f"/api/asistente/conversaciones/{conversation_id}/imagenes/1"]

    foto = http.get(segunda[0])
    assert foto.status_code == 200
    assert foto.headers["content-type"] == "image/png"
    assert foto.content == base64.b64decode(PNG)
    assert http.get(f"/api/asistente/conversaciones/{conversation_id}/imagenes/2").status_code == 404

    # La foto de otra cuenta no se puede ver.
    login(http, "admin")
    assert http.get(segunda[0]).status_code == 404


def test_foto_invalida_o_demasiadas_se_rechazan(env, monkeypatch):
    http, _ = env
    usar_cliente(monkeypatch, [])
    login(http, "user")
    # Dice ser JPEG pero no lo es.
    r = http.post("/api/asistente/mensajes", json={"imagenes": [{"media_type": "image/jpeg", "data": PNG}]})
    assert r.status_code == 400
    # base64 dañado.
    r = http.post("/api/asistente/mensajes", json={"imagenes": [{"media_type": "image/jpeg", "data": "no es base64!"}]})
    assert r.status_code == 400
    # Más de 3 por mensaje y formatos no admitidos los rechaza la validación.
    foto = {"media_type": "image/jpeg", "data": JPEG}
    assert http.post("/api/asistente/mensajes", json={"imagenes": [foto] * 4}).status_code == 422
    assert http.post("/api/asistente/mensajes", json={"imagenes": [{"media_type": "image/bmp", "data": JPEG}]}).status_code == 422
    # Sin texto ni fotos.
    assert http.post("/api/asistente/mensajes", json={"text": "  "}).status_code == 400


def test_limite_de_fotos_por_conversacion(env, monkeypatch):
    http, _ = env
    monkeypatch.setattr(assistant, "MAX_FOTOS_CONVERSACION", 2)
    usar_cliente(monkeypatch, [responde("Listo."), responde("Listo.")])
    login(http, "user")
    foto = {"media_type": "image/jpeg", "data": JPEG}
    conversation_id = http.post("/api/asistente/mensajes", json={"imagenes": [foto, foto]}).json()["conversation_id"]
    r = http.post("/api/asistente/mensajes", json={"conversation_id": conversation_id, "imagenes": [foto]})
    assert r.status_code == 409
    # Sin fotos se puede seguir conversando.
    assert http.post("/api/asistente/mensajes", json={"conversation_id": conversation_id, "text": "gracias"}).status_code == 200


def test_eliminar_conversacion_no_toca_lo_aplicado(env, monkeypatch):
    http, sessions = env
    usar_cliente(monkeypatch, [
        pide_herramienta("proponer_cambios", {"operaciones": [
            {"tipo": "ingreso", "articulo_id": 1, "cantidad": 2, "ubicacion": "A3"},
        ]}),
        responde("Te dejé el ingreso para confirmar."),
    ])
    login(http, "admin")
    body = http.post("/api/asistente/mensajes", json={"text": "entraron 2 mechas de 5.5 a la A3"}).json()
    conversation_id = body["conversation_id"]
    assert http.post(f"/api/asistente/propuestas/{body['propuesta']['id']}/confirmar").status_code == 200

    # Otra cuenta no puede borrarla.
    login(http, "user")
    assert http.delete(f"/api/asistente/conversaciones/{conversation_id}").status_code == 404

    login(http, "admin")
    assert http.delete(f"/api/asistente/conversaciones/{conversation_id}").status_code == 204
    assert http.get(f"/api/asistente/conversaciones/{conversation_id}").status_code == 404
    assert http.get("/api/asistente/conversaciones").json() == []
    with sessions() as db:
        assert db.scalars(select(m.AssistantProposal)).all() == []
        # El ingreso confirmado sigue registrado.
        assert db.scalar(select(m.StockBalance.quantity).where(m.StockBalance.product_id == 1)) == 7
        assert db.scalars(select(m.StockMovement)).first() is not None
