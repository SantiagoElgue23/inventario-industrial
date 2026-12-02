"""Pruebas de permisos con sesión y BD aisladas; no toca PostgreSQL."""
import os
from pathlib import Path
import sys

os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool
from datetime import datetime, timedelta, timezone

from app.database import Base, get_db
from app import auth as authmod
from app import models as m
from app.main import app


@pytest.fixture
def env(monkeypatch):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine, expire_on_commit=False)
    with sessions() as db:
        for name in ("master", "admin", "user"):
            db.add(m.AppUser(username=name, role=name, password_hash=authmod.hash_password("SecureTestPassword1234")))
        product = m.Product(name="Controlador KUKA", tracking_mode="individual", asset_code_prefix="KRC", unit_value=10000, value_currency="USD")
        project = m.Project(name="Planta Norte", status="planning")
        db.add_all([product, project]);db.flush()
        asset = m.Asset(asset_code="C-KRC-01", product_id=product.id, functional_status="functional", estimated_value=8000, value_currency="USD", observations="Unidad real")
        db.add(asset);db.flush()
        db.add(m.ProjectAsset(asset_id=asset.id, project_id=project.id))
        db.commit()
    def override_db():
        with sessions() as db:
            yield db
    app.dependency_overrides[get_db] = override_db
    with TestClient(app) as http:
        yield http, sessions
    app.dependency_overrides.clear()
    engine.dispose()


def as_role(http, role):
    r = http.post('/api/auth/login',json={'username': role,'password':'SecureTestPassword1234'})
    assert r.status_code == 200, r.text


def test_auth_required_and_roles(env):
    http, _ = env
    assert http.get('/api/products').status_code == 401
    as_role(http,'user')
    detail = http.get('/api/products/1').json()
    assert 'unit_value' not in detail
    assert 'estimated_value' not in detail['assets'][0]
    unit = http.get('/api/assets/1').json()
    assert 'estimated_value' not in unit
    assert unit['project_names'] == ['Planta Norte']
    project = http.get('/api/projects/1').json()
    assert 'valuation_by_currency' not in project
    assert http.put('/api/assets/1',json={'estimated_value':1}).status_code==403
    assert http.put('/api/assets/1',json={'functional_status':'damaged'}).status_code==200
    assert http.delete('/api/assets/1').status_code==403
    assert http.post('/api/categories',json={'name':'No permitido'}).status_code==403
    assert http.get('/api/auth/users').status_code==403
    assert http.post('/api/auth/users',json={'username':'intruso','role':'admin','password':'ChangedPassword1234'}).status_code==403

    as_role(http,'admin')
    assert http.get('/api/assets/1').json()['estimated_value'] == '8000.00'
    assert http.get('/api/projects/1').json()['valuation_by_currency']['USD'] == '8000.00'
    assert http.put('/api/assets/1',json={'estimated_value':1}).status_code==403
    assert http.put('/api/assets/1',json={'observations':'Modificado'}).status_code==200
    assert http.post('/api/categories',json={'name':'Permitido'}).status_code==201

    as_role(http,'master')
    assert http.put('/api/assets/1',json={'estimated_value':9000}).status_code==200
    assert http.get('/api/assets/1').json()['estimated_value'] == '9000.00'
    user_id = next(u['id'] for u in http.get('/api/auth/users').json() if u['username'] == 'user')
    assert http.put(f'/api/auth/users/{user_id}/password',json={'password':'NuevaPassword1234'}).status_code==204


def test_master_manages_accounts_but_cannot_grant_master(env):
    http, _ = env
    as_role(http, 'master')
    # Crear una cuenta personal con rol admin.
    created = http.post('/api/auth/users', json={'username': 'ana.perez', 'role': 'admin', 'password': 'AnaPassword12345'})
    assert created.status_code == 201, created.text
    assert created.json()['role'] == 'admin'
    assert http.post('/api/auth/users', json={'username': 'ana.perez', 'role': 'user', 'password': 'AnaPassword12345'}).status_code == 409
    # El rol master no se puede otorgar desde la API, ni al crear ni al editar.
    assert http.post('/api/auth/users', json={'username': 'otro', 'role': 'master', 'password': 'OtroPassword12345'}).status_code == 422
    ana_id = created.json()['id']
    assert http.patch(f'/api/auth/users/{ana_id}', json={'role': 'master'}).status_code == 422
    # Las cuentas master no se administran desde la web.
    master_id = next(u['id'] for u in http.get('/api/auth/users').json() if u['role'] == 'master')
    assert http.patch(f'/api/auth/users/{master_id}', json={'active': False}).status_code == 403
    assert http.put(f'/api/auth/users/{master_id}/password', json={'password': 'Cambiada123456'}).status_code == 403

    # La cuenta nueva inicia sesión con su rol, sin depender del nombre.
    r = http.post('/api/auth/login', json={'username': 'ana.perez', 'password': 'AnaPassword12345'})
    assert r.json() == {'username': 'ana.perez', 'role': 'admin'}
    assert http.post('/api/categories', json={'name': 'Creada por Ana'}).status_code == 201
    assert http.get('/api/auth/users').status_code == 403

    # Desactivarla cierra sus sesiones de inmediato.
    as_role(http, 'master')
    assert http.patch(f'/api/auth/users/{ana_id}', json={'active': False}).json()['active'] is False
    assert http.post('/api/auth/login', json={'username': 'ana.perez', 'password': 'AnaPassword12345'}).status_code == 401


def test_change_own_password(env):
    http, _ = env
    as_role(http, 'user')
    assert http.post('/api/auth/password', json={'current_password': 'incorrecta', 'new_password': 'OtraPassword12345'}).status_code == 400
    assert http.post('/api/auth/password', json={'current_password': 'SecureTestPassword1234', 'new_password': 'OtraPassword12345'}).status_code == 204
    # Las sesiones anteriores quedan cerradas.
    assert http.get('/api/products').status_code == 401
    assert http.post('/api/auth/login', json={'username': 'user', 'password': 'OtraPassword12345'}).status_code == 200


def test_session_inactivity(env):
    http,sessions=env
    as_role(http,'user')
    with sessions() as db:
        row = db.scalar(select(m.AppSession).join(m.AppUser).where(m.AppUser.username=='user'))
        row.expires_at = datetime.now(timezone.utc)-timedelta(minutes=1)
        db.commit()
    assert http.get('/api/products').status_code == 401


def test_optional_pagination(env):
    http, sessions = env
    with sessions() as db:
        db.add_all([m.Product(name=f"Artículo {i:02d}", tracking_mode="quantity") for i in range(5)])
        db.commit()
    as_role(http, 'admin')
    full = http.get('/api/products')
    assert full.status_code == 200 and 'x-total-count' not in full.headers
    page = http.get('/api/products', params={'limit': 2, 'offset': 1})
    assert page.headers['x-total-count'] == str(len(full.json()))
    assert [p['id'] for p in page.json()] == [p['id'] for p in full.json()[1:3]]
    assert http.get('/api/products', params={'limit': 0}).status_code == 422


def test_stock_transfer_registers_user(env):
    http, sessions = env
    with sessions() as db:
        product = m.Product(name="Bornera", tracking_mode="quantity")
        deposito = m.Location(name="Depósito", location_type="warehouse")
        db.add_all([product, deposito]); db.flush()
        a3 = m.Location(name="A3", location_type="shelf", parent_id=deposito.id)
        a4 = m.Location(name="A4", location_type="shelf", parent_id=deposito.id)
        db.add_all([a3, a4]); db.flush()
        # A4 no tiene saldo registrado: cuenta como 0 y no exige conteo previo.
        db.add(m.StockBalance(product_id=product.id, location_id=a3.id, quantity=10, verified=True))
        db.commit()
        ids = product.id, a3.id, a4.id
    as_role(http, 'user')
    r = http.post(f'/api/products/{ids[0]}/transfers', json={'source_location_id': ids[1], 'destination_location_id': ids[2], 'quantity': 4})
    assert r.status_code == 201, r.text
    body = r.json()
    assert body['created_by'] == 'user'
    assert float(body['source_quantity_after']) == 6 and float(body['destination_quantity_after']) == 4
    listed = http.get(f'/api/products/{ids[0]}/transfers').json()
    assert listed[0]['created_by'] == 'user'


def test_locations_without_balance_count_as_zero(env):
    http, sessions = env
    with sessions() as db:
        product = m.Product(name="Fusible", tracking_mode="quantity")
        deposito = m.Location(name="Depósito", location_type="warehouse")
        db.add_all([product, deposito]); db.commit()
        pid, lid = product.id, deposito.id
    as_role(http, 'user')
    assert float(http.get(f'/api/products/{pid}').json()['total_stock']) == 0
    # No se puede retirar de una ubicación vacía...
    r = http.post(f'/api/products/{pid}/movements', json={'location_id': lid, 'movement_type': 'exit', 'quantity': 1})
    assert r.status_code == 400, r.text
    # ...pero sí ingresar directamente, sin conteo inicial.
    r = http.post(f'/api/products/{pid}/movements', json={'location_id': lid, 'movement_type': 'entry', 'quantity': 5})
    assert r.status_code == 201, r.text
    assert float(r.json()['quantity_after']) == 5
    assert float(http.get(f'/api/products/{pid}').json()['total_stock']) == 5


def test_project_asset_value_uses_model_currency(env):
    http, sessions = env
    as_role(http, 'admin')
    row = http.get('/api/projects/1').json()['asset_assignments'][0]
    assert (float(row['unit_value']), row['value_currency'], row['value_from_model']) == (8000, 'USD', False)
    # Sin valor propio, la unidad se valora con el valor y la moneda de su modelo.
    with sessions() as db:
        asset = db.get(m.Asset, 1)
        asset.estimated_value = None
        asset.value_currency = 'PYG'
        db.commit()
    project = http.get('/api/projects/1').json()
    row = project['asset_assignments'][0]
    assert (float(row['unit_value']), row['value_currency'], row['value_from_model']) == (10000, 'USD', True)
    assert {k: float(v) for k, v in project['valuation_by_currency'].items()} == {'USD': 10000}
    as_role(http, 'user')
    row = http.get('/api/projects/1').json()['asset_assignments'][0]
    assert 'unit_value' not in row


def test_export_inventory_excel_hides_values_for_user(env):
    from io import BytesIO
    from openpyxl import load_workbook

    http, sessions = env
    with sessions() as db:
        location = m.Location(name="Galpón", location_type="area")
        product = m.Product(name="Bornera 4 mm", tracking_mode="quantity", unit_value=1500, value_currency="PYG")
        db.add_all([location, product]); db.flush()
        db.add(m.StockBalance(product_id=product.id, location_id=location.id, quantity=5, verified=True))
        db.commit()

    def hojas(role):
        as_role(http, role)
        r = http.get("/api/products/export")
        assert r.status_code == 200, r.text
        assert r.headers["content-disposition"].startswith('attachment; filename="inventario_')
        libro = load_workbook(BytesIO(r.content))
        return {h.title: [list(f) for f in h.iter_rows(values_only=True)] for h in libro.worksheets}

    admin = hojas("admin")
    assert list(admin) == ["Artículos", "Existencias por ubicación", "Unidades"]
    assert "Valor unitario" in admin["Artículos"][0]
    bornera = next(f for f in admin["Artículos"] if f[0] == "Bornera 4 mm")
    assert bornera[6] == 5 and bornera[7] == "Galpón: 5" and bornera[10] == 1500
    assert admin["Existencias por ubicación"][1] == ["Galpón", "Bornera 4 mm", 5]
    assert admin["Unidades"][1][0] == "C-KRC-01" and admin["Unidades"][1][8] == 8000

    user = hojas("user")
    assert "Valor unitario" not in user["Artículos"][0]
    assert "Valor" not in user["Unidades"][0]
    assert all(1500 not in fila and 8000 not in fila for hoja in user.values() for fila in hoja)


def test_inventory_value_by_currency_and_category(env):
    http, sessions = env
    with sessions() as db:
        category = m.Category(name="Eléctricos")
        location = m.Location(name="Galpón", location_type="area")
        db.add_all([category, location]); db.flush()
        bornera = m.Product(name="Bornera 4 mm", tracking_mode="quantity", unit_value=1500, value_currency="PYG", category_id=category.id)
        sin_valor = m.Product(name="Tornillo", tracking_mode="quantity")
        db.add_all([bornera, sin_valor]); db.flush()
        db.add_all([
            m.StockBalance(product_id=bornera.id, location_id=location.id, quantity=5, verified=True),
            m.StockBalance(product_id=sin_valor.id, location_id=location.id, quantity=3, verified=True),
        ])
        db.commit()

    as_role(http, "user")
    assert http.get("/api/inventory/value").status_code == 403

    as_role(http, "admin")
    r = http.get("/api/inventory/value")
    assert r.status_code == 200, r.text
    body = r.json()
    monedas = {item["moneda"]: item for item in body["monedas"]}
    assert float(monedas["USD"]["total_value"]) == 8000  # unidad con valor propio
    assert float(monedas["USD"]["unidades_value"]) == 8000
    assert float(monedas["PYG"]["total_value"]) == 7500  # 5 uds. × 1500
    assert monedas["PYG"]["categorias"] == [{"nombre": "Eléctricos", "total_value": "7500.00", "porcentaje": 100.0, "elementos": 1}]
    assert body["sin_valor"] == {"articulos": 1, "unidades": 0}


def foto_base64(ancho, alto, modo="RGB", formato="PNG"):
    import base64
    from io import BytesIO
    from PIL import Image

    salida = BytesIO()
    Image.new(modo, (ancho, alto), (200, 30, 30, 128) if modo == "RGBA" else (200, 30, 30)).save(salida, formato)
    return base64.b64encode(salida.getvalue()).decode()


def test_foto_del_articulo_se_normaliza_y_la_heredan_las_unidades(env):
    from io import BytesIO
    from PIL import Image

    http, sessions = env
    as_role(http, "user")  # cualquier cuenta que edita artículos puede cargar su foto
    assert http.get("/api/products/1").json()["image_url"] is None
    assert http.get("/api/products/1/imagen").status_code == 404

    r = http.put("/api/products/1/imagen", json={"data": foto_base64(1200, 900, "RGBA")})
    assert r.status_code == 200, r.text
    producto = r.json()
    assert producto["image_url"].startswith("/api/products/1/imagen?v=")
    assert producto["thumbnail_url"].startswith("/api/products/1/imagen/miniatura?v=")
    assert producto["assets"][0]["product_image_url"] == producto["image_url"]
    assert http.get("/api/assets/1").json()["product_image_url"] == producto["image_url"]

    # Rectangular y con transparencia: queda cuadrada, 800 px y WebP; miniatura de 160 px.
    foto = http.get(producto["image_url"])
    assert foto.status_code == 200 and foto.headers["content-type"] == "image/webp"
    assert Image.open(BytesIO(foto.content)).size == (800, 800)
    assert Image.open(BytesIO(http.get(producto["thumbnail_url"]).content)).size == (160, 160)
    with sessions() as db:
        assert db.get(m.ProductImage, 1).created_by_id == db.scalar(select(m.AppUser.id).where(m.AppUser.username == "user"))

    # Reemplazarla cambia la dirección (para que el navegador no muestre la anterior).
    r = http.put("/api/products/1/imagen", json={"data": foto_base64(500, 500, formato="JPEG")})
    assert r.status_code == 200 and r.json()["image_url"] != producto["image_url"]

    assert http.delete("/api/products/1/imagen").json()["image_url"] is None
    assert http.get("/api/products/1/imagen").status_code == 404
    assert http.delete("/api/products/1/imagen").status_code == 404


def test_foto_del_articulo_rechaza_archivos_invalidos(env):
    import base64

    http, sessions = env
    as_role(http, "admin")
    assert http.put("/api/products/1/imagen", json={"data": foto_base64(300, 300)}).status_code == 400  # poca resolución
    assert http.put("/api/products/1/imagen", json={"data": base64.b64encode(b"no es una foto").decode()}).status_code == 400
    assert http.put("/api/products/1/imagen", json={"data": "%%%"}).status_code == 400
    assert http.put("/api/products/999/imagen", json={"data": foto_base64(500, 500)}).status_code == 404
    with sessions() as db:
        db.get(m.Product, 1).active = False
        db.commit()
    assert http.put("/api/products/1/imagen", json={"data": foto_base64(500, 500)}).status_code == 409
