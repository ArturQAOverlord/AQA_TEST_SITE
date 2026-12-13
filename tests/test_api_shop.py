"""Инфраструктура раздела API Testing: учебный API магазина, журнал запросов теста,
стартовый шаблон без браузера, статические проверки verify.py и страница API-миссии."""

import ast
import json

import pytest
from playwright.sync_api import Page, expect

import app as lab
import verify
from missions import MISSIONS, TRACKS_BY_ID

API_MISSIONS = [m for m in MISSIONS if m.category == "api"]


@pytest.fixture
def flask_app():
    return lab.create_app()


def client_of(flask_app):
    return flask_app.test_client()


def token(client) -> str:
    response = client.post("/api/shop/auth", json={"username": "student", "password": "playwright123"})
    return response.get_json()["access_token"]


# ---------- каталог ----------

def test_api_missions_are_complete():
    assert len(API_MISSIONS) >= 8
    for mission in API_MISSIONS:
        assert mission.mutants and not mission.autocheck and mission.verify_only, mission.slug
        if mission.static_check:
            assert mission.slug in verify.STATIC_CHECKS, mission.slug
    assert set(TRACKS_BY_ID["api"].slugs) >= {m.slug for m in API_MISSIONS}


# ---------- учебный API ----------

def test_each_client_gets_own_shop(flask_app):
    alice, bob = client_of(flask_app), client_of(flask_app)
    headers = {"Authorization": f"Bearer {token(alice)}"}
    created = alice.post("/api/shop/products", json={"name": "Только у Алисы", "price": 10, "category": "home"},
                         headers=headers)
    assert created.status_code == 201
    assert alice.get(created.headers["Location"]).status_code == 200
    assert bob.get(created.headers["Location"]).status_code == 404
    assert bob.get("/api/shop/products").get_json()["total"] == 23
    # Токен одного клиента в чужой копии магазина не действует
    assert bob.get("/api/shop/me", headers=headers).status_code == 401


def test_bad_input_does_not_crash(flask_app):
    client = client_of(flask_app)
    headers = {"Authorization": f"Bearer {token(client)}"}
    assert client.get("/api/shop/products?page=x").status_code == 422
    assert client.get("/api/shop/products?limit=500").status_code == 422
    assert client.post("/api/shop/products", data="не json", headers=headers).status_code == 422
    assert client.post("/api/shop/products", json=[1, 2], headers=headers).status_code == 422
    assert client.post("/api/shop/products", json={"name": "x", "price": True, "category": "home"},
                       headers=headers).get_json()["errors"] == {"price": "Цена — целое число больше 0"}
    assert client.post("/api/shop/orders", json={"product_id": 999, "qty": 0}, headers=headers).status_code == 422
    assert client.post("/api/shop/auth", data="x").status_code == 401


def test_test_requests_are_logged_without_console_and_secrets(flask_app):
    client = client_of(flask_app)
    logs = flask_app.extensions["api_shop_logs"]
    client.get("/api/shop/products/1")  # до прогона — не пишется
    logs["api-get-item"] = []
    secret = token(client)
    client.get("/api/shop/me", headers={"Authorization": f"Bearer {secret}"})
    client.get("/api/shop/products/2", headers={"X-Lab-Console": "1"})
    entries = logs.pop("api-get-item")
    assert [(e["method"], e["path"], e["status"]) for e in entries] == [
        ("POST", "/api/shop/auth", 200), ("GET", "/api/shop/me", 200)]
    assert secret not in json.dumps(entries[1]["request_headers"])
    assert entries[1]["request_headers"]["Authorization"] == f"Bearer …{secret[-4:]}"
    assert json.loads(entries[1]["response_body"]) == {"username": "student", "role": "customer"}


def test_api_mission_page_has_browserless_starter(flask_app):
    body = client_of(flask_app).get("/missions/api-get-item").get_data(as_text=True)
    assert 'data-browser="false"' in body and 'id="slow"' not in body and "📡 Запросы теста" in body
    starter = json.loads(body.split('<script type="application/json" id="starter">')[1].split("</script>")[0])
    assert "playwright.request.new_context(base_url=base_url)" in starter
    assert "def test_api_get_item(api: APIRequestContext):" in starter and "page.goto" not in starter
    compile(starter, "starter.py", "exec")
    # Миссия с интерфейсом остаётся обычной
    ui = client_of(flask_app).get("/missions/api-test-data").get_data(as_text=True)
    assert 'data-browser="true"' in ui and 'id="slow"' in ui


# ---------- статические проверки verify.py ----------

def source(code: str, func: str) -> verify.TestSource:
    module = ast.parse(code)
    node = next(n for n in module.body if isinstance(n, ast.FunctionDef) and n.name == func)
    return verify.TestSource(node, [module])


def test_parametrize_check():
    plain = source("def test_api_validation(api):\n    pass\n", "test_api_validation")
    assert "не параметризован" in verify.check_parametrize(plain)[0]
    two = source("import pytest\n@pytest.mark.parametrize('f, v', [('a', 1), ('b', 2)])\n"
                 "def test_api_validation(api, f, v):\n    pass\n", "test_api_validation")
    assert "минимум 3" in verify.check_parametrize(two)[0]


def test_test_data_check():
    no_teardown = """
import pytest
@pytest.fixture
def product(page):
    created = page.request.post("/api/shop/products", data={})
    yield created.json()

def test_api_test_data(page, product):
    pass
"""
    assert "не удаляет" in verify.check_api_test_data(source(no_teardown, "test_api_test_data"))[0]
    delete_before_yield = no_teardown.replace("    yield created.json()",
                                              "    page.request.delete('/x')\n    yield created.json()")
    assert "не удаляет" in verify.check_api_test_data(source(delete_before_yield, "test_api_test_data"))[0]
    no_fixture = "def test_api_test_data(page):\n    pass\n"
    assert "фикстуру" in verify.check_api_test_data(source(no_fixture, "test_api_test_data"))[0]
    good = no_teardown.replace(
        "    yield created.json()", "    yield created.json()\n    page.request.delete('/x')")
    assert verify.check_api_test_data(source(good, "test_api_test_data")) == []


# ---------- в браузере ----------

def test_api_console_in_playground(page: Page):
    page.goto("/play/api-auth-token")
    page.get_by_role("button", name="Получить токен").click()
    page.get_by_role("button", name="Отправить").click()
    expect(page.locator(".api-status")).to_contain_text("200")
    expect(page.get_by_label("Authorization")).not_to_have_value("")
    page.get_by_role("button", name="Кто я").click()
    page.get_by_role("button", name="Отправить").click()
    expect(page.locator(".api-body")).to_contain_text('"username": "student"')
    # Ответ сервера выводится только как текст
    page.get_by_label("Путь").fill("/api/shop/products?q=<img src=x onerror=alert(1)>")
    page.get_by_role("button", name="Отправить").click()
    expect(page.locator(".api-status")).to_contain_text("200")
    assert page.locator(".api-body img").count() == 0


def test_run_shows_request_log(page: Page):
    log = [{"method": "GET", "path": "/api/shop/products/1", "status": 200, "ms": 3, "request_headers": {},
            "request_body": "", "response_headers": {"Content-Type": "application/json"},
            "response_body": '{"id": 1, "name": "<b>Чистый код</b>"}'},
           {"method": "GET", "path": "/api/shop/products/999", "status": 404, "ms": 2, "request_headers": {},
            "request_body": "", "response_headers": {}, "response_body": '{"error": "Товар не найден"}'}]
    # Настоящий запуск pytest здесь не нужен (и перезаписал бы файл в exercises/): подменяем ответ сервера
    page.route("**/api/run/api-get-item", lambda route: route.fulfill(json={
        "exit_code": 0, "output": "1 passed", "duration": 0.5, "path": "exercises/web/test_api_get_item.py",
        "solved": False, "videos": [], "api_log": log}))
    page.goto("/missions/api-get-item")
    page.get_by_role("button", name="▶ Запустить").click()
    expect(page.locator("#run-summary")).to_contain_text("Тест прошёл")
    expect(page.get_by_role("tab", name="📡 Запросы теста")).to_have_attribute("aria-selected", "true")
    calls = page.locator(".api-call")
    expect(calls).to_have_count(2)
    expect(calls.nth(1)).to_have_class("api-call fail")
    calls.first.locator("summary").click()
    expect(calls.first).to_contain_text('"name": "<b>Чистый код</b>"')
    assert calls.first.locator("pre b").count() == 0
