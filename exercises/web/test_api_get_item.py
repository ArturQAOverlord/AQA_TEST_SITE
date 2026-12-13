import pytest
from playwright.sync_api import APIRequestContext, Playwright


@pytest.fixture
def api(playwright: Playwright, base_url: str):
    # HTTP-клиент без браузера: относительные пути считаются от base_url
    context = playwright.request.new_context(base_url=base_url)
    yield context
    context.dispose()


def test_api_get_item(api: APIRequestContext):
    # Документация API и консоль для пробных запросов — справа, в песочнице.
    # TODO: твои запросы и проверки
    response = api.get("/api/shop/products/1")
    assert response.status == 200
    assert response.headers["content-type"].startswith("application/json")
    res = response.json()
    assert res == {"id": 1, "name": "Чистый код", "price": 1490, "category": "books", "in_stock": True}
    response = api.get("/api/shop/products/999")
    assert response.status == 404
    res = response.json()
    assert res == {'error': 'Товар не найден'}
