import pytest
from playwright.sync_api import APIRequestContext, Playwright


@pytest.fixture
def api(playwright: Playwright, base_url: str):
    # HTTP-клиент без браузера: относительные пути считаются от base_url
    context = playwright.request.new_context(base_url=base_url)
    yield context
    context.dispose()


def test_api_query_params(api: APIRequestContext):
    # Документация API и консоль для пробных запросов — справа, в песочнице.
    # TODO: твои запросы и проверки
    response = api.get("/api/shop/products", params={"category": "books"})
    assert response.status == 200
    res = response.json()
    assert res["total"] == 3
    assert len(res["items"]) == 3
    assert all([i["category"]=="books" for i in res["items"]])
    response = api.get("/api/shop/products", params={"q":"мышь"})
    assert response.status == 200
    res = response.json()
    assert res["total"]==1
    assert len(res["items"]) == 1
    
