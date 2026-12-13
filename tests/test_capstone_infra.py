"""Инфраструктура финального проекта: каталог этапов, API корзины и заказов, баги витрины,
статические проверки verify.py и сама витрина /shop в браузере."""

import ast
import html
import re
import textwrap
from pathlib import Path

import pytest
from playwright.sync_api import Page, expect

import verify
from app import create_app, load_solutions
from missions import MISSIONS, SHOP_BUGS, TRACKS_BY_ID

BASE = Path(__file__).resolve().parent.parent
STAGES = [m for m in MISSIONS if m.category == "capstone"]


def client(mutant: str = ""):
    import os
    old = os.environ.get("LAB_MUTANT")
    os.environ["LAB_MUTANT"] = mutant
    try:
        return create_app().test_client()
    finally:
        os.environ["LAB_MUTANT"] = old or ""


def login(c) -> dict:
    token = c.post("/api/shop/auth", json={"username": "student", "password": "playwright123"}).get_json()
    return {"Authorization": f"Bearer {token['access_token']}"}


CUSTOMER = {"name": "Иван", "email": "ivan@example.com", "phone": "+7 (999) 123-45-67",
            "address": "Москва, ул. Тестовая, 1", "delivery": "courier"}


# ---------- каталог этапов ----------

def test_capstone_catalog_is_consistent():
    assert [m.slug for m in STAGES] == list(TRACKS_BY_ID["capstone"].slugs)
    references = load_solutions()
    for m in STAGES:
        assert m.verify_only and m.static_check and m.slug in verify.STATIC_CHECKS, m.slug
        assert m.mutants and all(name in SHOP_BUGS for name, _ in m.mutants), m.slug
        assert (BASE / "templates" / "playgrounds" / f"{m.slug}.html").exists(), m.slug
        assert m.suite == (m is STAGES[-1])
        if not m.suite:
            assert m.func_name in references, f"нет эталона {m.func_name}"
    assert (BASE / "tests" / f"{STAGES[-1].func_name}.py").exists()
    # Финал ловит все баги магазина, этапы 1–5 — каждый свои, без повторов
    staged = [name for m in STAGES[:-1] for name, _ in m.mutants]
    assert len(staged) == len(set(staged))
    assert {name for name, _ in STAGES[-1].mutants} == set(SHOP_BUGS) > set(staged)


# ---------- API корзины и заказов ----------

def test_cart_and_checkout_api():
    c = client()
    assert c.get("/api/shop/cart").status_code == 401
    h = login(c)
    assert c.post("/api/shop/cart/items", json={"product_id": 6}, headers=h).status_code == 422  # нет в наличии
    assert c.post("/api/shop/cart/items", json={"product_id": 999}, headers=h).status_code == 422
    assert c.post("/api/shop/cart/items", json={"product_id": 1, "qty": 11}, headers=h).status_code == 422
    cart = c.post("/api/shop/cart/items", json={"product_id": 1, "qty": 2}, headers=h).get_json()
    assert (cart["count"], cart["subtotal"], cart["delivery"]) == (2, 2980, {"courier": 390, "pickup": 0})
    assert c.post("/api/shop/cart/items", json={"product_id": 1, "qty": 9}, headers=h).status_code == 422
    assert c.patch("/api/shop/cart/items/3", json={"qty": 1}, headers=h).status_code == 404

    assert c.post("/api/shop/cart/promo", json={"code": "SALE20"}, headers=h).get_json() == {
        "errors": {"code": "Промокод не найден"}}
    cart = c.post("/api/shop/cart/promo", json={"code": "  sale10 "}, headers=h).get_json()
    assert (cart["discount"], cart["total"]) == (298, 2682)

    errors = c.post("/api/shop/checkout", json={"delivery": "courier"}, headers=h).get_json()["errors"]
    assert set(errors) == {"name", "email", "phone", "address"}
    resp = c.post("/api/shop/checkout", json=CUSTOMER, headers=h)
    order = resp.get_json()
    assert resp.status_code == 201 and resp.headers["Location"] == "/api/shop/purchases/1"
    assert (order["number"], order["total"], order["delivery_cost"]) == ("A-1001", 2682 + 390, 390)
    assert order["customer"]["phone"] == "+79991234567"
    assert c.get("/api/shop/cart", headers=h).get_json()["count"] == 0
    assert c.get("/api/shop/purchases", headers=h).get_json() == [order]
    assert c.get("/api/shop/purchases/2", headers=h).status_code == 404
    # пустую корзину не оформить; самовывоз — без адреса и бесплатно
    assert c.post("/api/shop/checkout", json=CUSTOMER, headers=h).get_json() == {"errors": {"cart": "Корзина пуста"}}
    c.post("/api/shop/cart/items", json={"product_id": 3}, headers=h)
    pickup = c.post("/api/shop/checkout", json={**CUSTOMER, "delivery": "pickup", "address": ""}, headers=h).get_json()
    assert (pickup["total"], pickup["customer"]["address"]) == (1190, "")


def test_shop_bugs_only_for_capstone_mutants():
    def found(mutant):
        c = client(mutant)
        return c.get("/api/shop/products?q=чистый").get_json()["total"]

    assert found("") == 1
    assert found("capstone-fixtures:search-case") == 0
    assert found("capstone-regression:search-case") == 0
    assert found("api-crud:search-case") == 1  # мутант другой миссии магазин не трогает
    page = client("capstone-pages:badge-stale").get("/shop").get_data(as_text=True)
    assert 'window.SHOP_BUG = "badge-stale"' in page
    assert "SHOP_BUG" not in client("api-crud:create-200").get("/shop").get_data(as_text=True)


# ---------- статические проверки ----------

def source(code: str, func: str | None = None) -> verify.TestSource:
    module = ast.parse(textwrap.dedent(code))
    node = next((n for n in module.body if isinstance(n, ast.FunctionDef) and n.name == func), None)
    return verify.TestSource(node, [module])


def test_static_checks_accept_references():
    for m in STAGES[:-1]:
        src = verify.find_source(BASE / "tests", m.func_name)
        assert verify.STATIC_CHECKS[m.slug](src) == [], m.slug
    suite = verify.suite_source(BASE / "tests" / "test_capstone_regression.py")
    assert verify.check_capstone_regression(suite) == []


def test_static_checks_reject_shortcuts():
    pages = source('''
        class LoginPage: ...
        class CartPage: ...
        def test_capstone_pages(page):
            page.get_by_role("button").click()
    ''', "test_capstone_pages")
    problems = verify.check_capstone_pages(pages)
    assert len(problems) == 2 and "get_by_role" in problems[1]

    fixtures = source('''
        @pytest.fixture
        def product(page):
            item = page.request.post("/api/shop/products").json()
            yield item
        def test_capstone_fixtures(page, product):
            page.goto("/shop/login")
    ''', "test_capstone_fixtures")
    assert len(verify.check_capstone_fixtures(fixtures)) == 3  # нет входа через API, нет уборки, форма входа

    no_ids = source('''
        @pytest.mark.parametrize("value", ["a", "b", "c", "d"])
        def test_capstone_validation(page, value): ...
    ''', "test_capstone_validation")
    assert verify.check_capstone_validation(no_ids) == ["дай случаям понятные имена: ids=[...] или pytest.param(..., id=...)"]
    assert verify.check_capstone_checkout(source("def test_capstone_checkout(page): ...", "test_capstone_checkout"))

    suite = source('''
        def test_one(page):
            page.wait_for_timeout(500)
        def test_two(page): ...
    ''')
    problems = verify.check_capstone_regression(suite)
    assert any("минимум 5" in p for p in problems) and any("smoke" in p for p in problems)
    assert any("wait_for_timeout" in p for p in problems)


# ---------- страница этапа ----------

def test_capstone_mission_pages():
    c = client()
    page = html.unescape(c.get("/missions/capstone-pages").get_data(as_text=True))
    assert 'id="preview" src="/shop"' in page and 'page.goto("/shop")' in page
    suite = html.unescape(c.get("/missions/capstone-regression").get_data(as_text=True))
    assert "exercises/web/test_capstone_regression.py" in suite
    assert "def test_smoke_login(page: Page):" in suite
    assert "test_delivery_and_promo_boundaries" in suite  # эталон — весь файл набора
    assert "Финальный проект" in c.get("/").get_data(as_text=True)


# ---------- витрина в браузере ----------

def test_shop_pages_in_browser(page: Page):
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))

    # гость: каталог виден, корзина требует входа и после него возвращает обратно
    page.goto("/shop")
    expect(page.get_by_test_id("product-card")).to_have_count(23)
    expect(page.get_by_role("article", name='Монитор 27"').get_by_role("button")).to_be_disabled()
    page.goto("/shop/cart")
    expect(page).to_have_url(re.compile(r"/shop/login\?next=%2Fshop%2Fcart$"))
    page.get_by_label("Логин").fill("student")
    page.get_by_label("Пароль").fill("playwright123")
    page.get_by_role("button", name="Войти").click()
    expect(page).to_have_url(re.compile(r"/shop/cart$"))
    expect(page.get_by_text("Корзина пуста")).to_be_visible()

    page.goto("/shop")
    page.get_by_label("Категория").select_option(label="Книги")
    expect(page.get_by_test_id("product-card")).to_have_count(3)
    page.get_by_label("Поиск").fill("нет такого")
    expect(page.get_by_text("Ничего не найдено")).to_be_visible()

    page.goto("/shop/orders")
    expect(page.get_by_text("Заказов пока нет")).to_be_visible()
    page.get_by_role("button", name="Выйти").click()
    expect(page.get_by_role("link", name="Войти")).to_be_visible()
    page.goto("/shop/spec")
    expect(page.get_by_role("heading", name="Требования к магазину")).to_be_visible()
    assert errors == []
