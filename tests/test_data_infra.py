"""Раздел Test Data & DB: каталог миссий, API стендов (lab_db.py) и статические проверки verify.py."""

import ast
import html
import sqlite3
import textwrap
from pathlib import Path

import pytest

import app as lab
import verify
from lab_db import money, password_hash
from missions import MISSIONS, TRACKS_BY_ID

BASE = Path(__file__).resolve().parent.parent
DATA = [m for m in MISSIONS if m.category == "data"]


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(lab, "DATA_DIR", tmp_path)  # своя база, а не lab.sqlite в папке сайта
    return lab.create_app().test_client()


def db_of(client) -> sqlite3.Connection:
    conn = sqlite3.connect(client.application.extensions["lab_db_path"], isolation_level=None)
    conn.row_factory = sqlite3.Row
    return conn


def test_data_catalog_is_consistent():
    assert {m.slug for m in DATA} <= set(TRACKS_BY_ID["data"].slugs)
    references = lab.load_solutions()
    for m in DATA:
        assert m.verify_only and m.mutants, m.slug
        assert m.func_name in references, m.slug
        assert (BASE / "templates" / "playgrounds" / f"{m.slug}.html").exists()
        if m.static_check:
            assert m.slug in verify.STATIC_CHECKS


def test_db_info_and_demo_data(client, tmp_path):
    info = client.get("/api/db/info").get_json()
    assert Path(info["path"]) == (tmp_path / "lab.sqlite").resolve()
    conn = db_of(client)
    assert {r["name"] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")} >= set(info["tables"])
    assert conn.execute("SELECT count(*) FROM orders").fetchone()[0] == 2  # «чужие» заказы для ошибок выборки
    lab.create_app()  # повторный запуск не дублирует демо-данные
    assert conn.execute("SELECT count(*) FROM users").fetchone()[0] == 2


def test_registration_api(client):
    body = {"email": "  Anna.Test@Lab.Test ", "name": "Анна", "password": "Secret123"}
    assert client.post("/api/db/register", json={"email": "x", "name": "A", "password": "1"}).get_json() == {
        "errors": {"email": "Email в формате name@example.com", "name": "Имя — от 2 символов",
                   "password": "Пароль — от 8 символов"}}
    assert client.post("/api/db/register", json=body).status_code == 201
    row = db_of(client).execute("SELECT * FROM users WHERE email = 'anna.test@lab.test'").fetchone()
    assert (row["status"], row["role"], row["password_hash"]) == ("pending", "customer", password_hash("Secret123"))
    assert client.post("/api/db/register", json={**body, "email": "ANNA.test@lab.test"}).status_code == 409


def test_login_api(client):
    conn = db_of(client)
    for email, status in (("ok@lab.test", "active"), ("blocked@lab.test", "blocked"), ("new@lab.test", "pending")):
        conn.execute("INSERT INTO users (email, name, password_hash, status) VALUES (?, 'Тест', ?, ?)",
                     (email, password_hash("Secret123"), status))
    login = lambda email, password="Secret123": client.post("/api/db/login", json={"email": email, "password": password})
    assert login("OK@lab.test").get_json() == {"name": "Тест", "admin": False}
    assert login("ok@lab.test", "wrong").status_code == 401
    assert login("blocked@lab.test").get_json()["error"] == "Учётная запись заблокирована"
    assert login("new@lab.test").get_json()["error"] == "Подтвердите email — ссылка в письме"


def test_orders_api(client):
    assert client.get("/api/db/orders").status_code == 400
    assert client.get("/api/db/orders?user=999999").status_code == 404
    data = client.get("/api/db/orders?user=1").get_json()
    assert data["paid"] == "1 500,00 ₽" and [o["status"] for o in data["orders"]] == ["Оплачен", "Новый"]


def test_transfer_api(client):
    conn = db_of(client)
    a = conn.execute("INSERT INTO accounts (owner, title, balance_cents) VALUES ('me', 'A', 10000)").lastrowid
    b = conn.execute("INSERT INTO accounts (owner, title, balance_cents) VALUES ('me', 'B', 0)").lastrowid
    send = lambda amount, owner="me", to=b: client.post(
        "/api/db/transfer", json={"owner": owner, "from_id": a, "to_id": to, "amount": amount})
    for bad in ("abc", "-1", "0", "1.001", "NaN", "Infinity", ""):
        assert send(bad).status_code == 422, bad
    assert send("1", to=a).get_json()["error"] == "Счета списания и зачисления должны различаться"
    assert send("1", owner="someone").status_code == 404  # чужие счета не трогаем
    assert send("100,01").get_json()["error"] == "Недостаточно средств"
    assert send("1 000,00").status_code == 422
    assert send("0,10").get_json() == {"ok": True, "message": "Переведено 0,10 ₽"}
    balances = [r[0] for r in conn.execute("SELECT balance_cents FROM accounts WHERE owner = 'me' ORDER BY id")]
    assert balances == [9990, 10]
    assert [tuple(r) for r in conn.execute("SELECT amount_cents FROM transfers WHERE from_id = ?", (a,))] == [(10,)]


def test_money_format():
    assert money(0) == "0,00 ₽" and money(25615) == "256,15 ₽" and money(123456789) == "1 234 567,89 ₽"
    assert money(-5029) == "−50,29 ₽"


def source(code: str, func: str) -> verify.TestSource:
    module = ast.parse(textwrap.dedent(code))
    return verify.TestSource(next(n for n in module.body if isinstance(n, ast.FunctionDef) and n.name == func), [module])


def test_static_checks():
    for slug in ("db-seed", "data-factory"):
        mission = next(m for m in DATA if m.slug == slug)
        assert verify.STATIC_CHECKS[slug](verify.find_source(BASE / "tests", mission.func_name)) == []

    no_cleanup = source('''
        @pytest.fixture
        def user(db):
            db.execute("INSERT INTO users (email) VALUES (?)", ("a",))
            yield 1
        def test_db_seed(page, user): ...
    ''', "test_db_seed")
    assert verify.check_db_seed(no_cleanup)

    not_factory = source('''
        @pytest.fixture
        def user(db):
            db.execute("INSERT INTO users (email) VALUES (?)", ("a",))
            yield 1
            db.execute("DELETE FROM users")
        def test_data_factory(page, user): ...
    ''', "test_data_factory")
    assert len(verify.check_data_factory(not_factory)) == 2


def test_db_mission_page_has_db_starter(client):
    page = html.unescape(client.get("/missions/db-seed").get_data(as_text=True))
    assert 'path = page.request.get("/api/db/info").json()["path"]' in page
    assert "def test_db_seed(page: Page, db: sqlite3.Connection):" in page
    assert "Таблицы базы стенда" in page
