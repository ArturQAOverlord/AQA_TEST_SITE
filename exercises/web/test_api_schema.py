import pytest
from playwright.sync_api import APIRequestContext, Playwright


@pytest.fixture
def api(playwright: Playwright, base_url: str):
    # HTTP-клиент без браузера: относительные пути считаются от base_url
    context = playwright.request.new_context(base_url=base_url)
    yield context
    context.dispose()


def test_api_schema(api: APIRequestContext):
    # Документация API и консоль для пробных запросов — справа, в песочнице.
    # TODO: твои запросы и проверки
    response = api.get("/api/shop/products?limit=50")
    ids = []
    items = response.json()["items"]
    for i in items:
        assert type(i["id"]) == int, f"id не целое число у {i}"
        assert type(i["price"]) == int, f"price не целое число у {i}"
        assert i["price"] >0, f"price меньше 1 у {i}"
        assert type(i["name"]) == str, f"name не строка у {i}"
        assert len(i["name"]) > 0, f"name пуста у {i}"
        assert type(i["category"]) == str, f"Категория не строка у {i}"
        assert i["category"] in ["books", "electronics", "home"], f"Категория вне списка у {i}"
        assert type(i["in_stock"]) == bool, f"in_stock не булева{i}"
        ids.append(i["id"])
    assert len(set(ids))==len(ids)