import uuid

import pytest
from playwright.sync_api import APIRequestContext, Page, Playwright, expect


def assert_passed(page: Page):
    expect(page.get_by_test_id("mission-status")).to_have_attribute("data-status", "success")


@pytest.fixture
def api(playwright: Playwright, base_url: str):
    # HTTP-клиент без браузера: относительные пути считаются от base_url
    context = playwright.request.new_context(base_url=base_url)
    yield context
    context.dispose()


def auth_headers(api: APIRequestContext) -> dict:
    response = api.post("/api/shop/auth", data={"username": "student", "password": "playwright123"})
    assert response.status == 200
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def test_api_get_item(api: APIRequestContext):
    response = api.get("/api/shop/products/1")
    assert response.status == 200
    assert response.headers["content-type"].startswith("application/json")
    # Словарь целиком: ловит и неверные значения, и неверные типы ("1490" != 1490)
    assert response.json() == {"id": 1, "name": "Чистый код", "price": 1490, "category": "books", "in_stock": True}

    missing = api.get("/api/shop/products/999")
    assert missing.status == 404
    assert "error" in missing.json()


def test_api_query_params(api: APIRequestContext):
    books = api.get("/api/shop/products", params={"category": "books"})
    assert books.status == 200
    data = books.json()
    assert data["total"] == 3
    assert len(data["items"]) == 3
    assert {p["category"] for p in data["items"]} == {"books"}

    found = api.get("/api/shop/products", params={"q": "мышь"}).json()
    assert [p["name"] for p in found["items"]] == ["Мышь беспроводная"]


def test_api_auth_token(api: APIRequestContext):
    login = api.post("/api/shop/auth", data={"username": "student", "password": "playwright123"})
    assert login.status == 200
    body = login.json()
    assert body["token_type"] == "Bearer"
    assert isinstance(body["access_token"], str) and body["access_token"]

    me = api.get("/api/shop/me", headers={"Authorization": f"Bearer {body['access_token']}"})
    assert me.status == 200
    assert me.json()["username"] == "student"

    assert api.get("/api/shop/me").status == 401
    assert api.get("/api/shop/me", headers={"Authorization": "Bearer not-a-token"}).status == 401

    wrong = api.post("/api/shop/auth", data={"username": "student", "password": "wrong"})
    assert wrong.status == 401
    assert "access_token" not in wrong.json()


def test_api_crud(api: APIRequestContext):
    headers = auth_headers(api)
    new = {"name": "Тестовый товар", "price": 1000, "category": "home"}

    created = api.post("/api/shop/products", data=new, headers=headers)
    assert created.status == 201
    product = created.json()
    url = created.headers["location"]
    assert url == f"/api/shop/products/{product['id']}"

    # Каждое изменение подтверждаем отдельным GET, а не ответом на сам запрос
    assert api.get(url).json() == {**new, "id": product["id"], "in_stock": True}

    updated = api.patch(url, data={"price": 1500}, headers=headers)
    assert updated.status == 200
    assert api.get(url).json()["price"] == 1500

    assert api.delete(url, headers=headers).status == 204
    assert api.get(url).status == 404


VALID_PRODUCT = {"name": "Товар", "price": 1000, "category": "home"}


@pytest.mark.parametrize("field, value", [("name", ""), ("price", -100), ("price", "1000"), ("category", "food")],
                         ids=["empty-name", "negative-price", "price-as-string", "unknown-category"])
def test_api_validation(api: APIRequestContext, field, value):
    response = api.post("/api/shop/products", data={**VALID_PRODUCT, field: value}, headers=auth_headers(api))
    assert response.status == 422
    assert field in response.json()["errors"]


PRODUCT_SCHEMA = {"id": int, "name": str, "price": int, "category": str, "in_stock": bool}


def test_api_schema(api: APIRequestContext):
    response = api.get("/api/shop/products", params={"limit": 50})
    assert response.status == 200
    items = response.json()["items"]
    assert items
    for item in items:
        assert set(item) == set(PRODUCT_SCHEMA), f"поля товара: {item}"
        for field, kind in PRODUCT_SCHEMA.items():
            # type() is, а не isinstance: isinstance(True, int) — истина
            assert type(item[field]) is kind, f"{field} должно быть {kind.__name__}: {item}"
        assert item["price"] > 0, item
        assert item["name"].strip(), item
        assert item["category"] in ("books", "electronics", "home"), item
    ids = [item["id"] for item in items]
    assert len(ids) == len(set(ids)), f"повторяются id: {ids}"


def test_api_pagination(api: APIRequestContext):
    items, page = [], 1
    while True:
        data = api.get("/api/shop/products", params={"page": page, "limit": 5}).json()
        if not data["items"]:
            break
        items += data["items"]
        page += 1
        assert page < 100, "пагинация не заканчивается"
    ids = [item["id"] for item in items]
    assert len(items) == data["total"], f"собрано {len(items)}, а total = {data['total']}"
    assert ids == sorted(set(ids)), f"дубли или нарушен порядок: {ids}"


def test_api_idempotency(api: APIRequestContext):
    auth = auth_headers(api)
    body = {"product_id": 1, "qty": 2}
    key = str(uuid.uuid4())

    first = api.post("/api/shop/orders", data=body, headers={**auth, "Idempotency-Key": key})
    assert first.status == 201
    order = first.json()
    assert order["total"] == 2980

    again = api.post("/api/shop/orders", data=body, headers={**auth, "Idempotency-Key": key})
    assert again.status == 200
    assert again.json()["id"] == order["id"]
    assert len(api.get("/api/shop/orders", headers=auth).json()) == 1

    conflict = api.post("/api/shop/orders", data={**body, "qty": 3}, headers={**auth, "Idempotency-Key": key})
    assert conflict.status == 409

    other = api.post("/api/shop/orders", data=body, headers={**auth, "Idempotency-Key": str(uuid.uuid4())})
    assert other.status == 201
    assert other.json()["id"] != order["id"]
    assert len(api.get("/api/shop/orders", headers=auth).json()) == 2


@pytest.fixture
def product(page: Page):
    # page.request делит cookies с браузером: страница увидит ту же копию магазина
    token = page.request.post("/api/shop/auth", data={"username": "student", "password": "playwright123"})
    headers = {"Authorization": f"Bearer {token.json()['access_token']}"}
    created = page.request.post("/api/shop/products", headers=headers,
                                data={"name": f"Товар для UI {uuid.uuid4().hex[:8]}", "price": 4321, "category": "home"})
    assert created.status == 201
    yield created.json()
    page.request.delete(f"/api/shop/products/{created.json()['id']}", headers=headers)


def test_api_test_data(page: Page, product: dict):
    page.goto("/play/api-test-data")
    page.get_by_label("Поиск товара").fill(product["name"])
    page.get_by_role("button", name="Найти").click()
    card = page.get_by_role("listitem", name=product["name"])
    expect(card).to_be_visible()
    expect(card).to_contain_text("4 321 ₽")
    assert_passed(page)
