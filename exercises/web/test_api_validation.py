import pytest
from playwright.sync_api import APIRequestContext, Playwright


@pytest.fixture
def api(playwright: Playwright, base_url: str):
    # HTTP-клиент без браузера: относительные пути считаются от base_url
    context = playwright.request.new_context(base_url=base_url)
    yield context
    context.dispose()

@pytest.mark.parametrize("body", 
[{"name": "", "price": 1000, "category": "home"}, 
{"name": "Товар", "price": -100, "category": "home"}, 
{"name": "Товар", "price": 1000, "category": "food"}, 
{"name": "Товар", "price": "1000", "category": "home"}], ids=["Пустой нэйм", "Отрицательный прайс", "Фейк категория", "Строка прайс"])
def test_api_validation(api: APIRequestContext, body):
    # Документация API и консоль для пробных запросов — справа, в песочнице.
    # TODO: твои запросы и проверки
    response = api.post("/api/shop/auth", data={
  "username": "student",
  "password": "playwright123"
})
    token = response.json()["access_token"]
    
    response = api.post("/api/shop/products", headers={"Authorization": f"Bearer {token}"}, data=body)
    assert response.status == 422
    res = response.json()
    if len(body["name"])==0:
        assert res["errors"] == {"name": "Название обязательно, до 100 символов"}
    elif type(body["price"]) == str or body["price"]<=0:
        assert res["errors"] == {"price": "Цена — целое число больше 0"}
    elif body["category"]=="food":
        assert res["errors"] == {"category": "Категория — одна из: books, electronics, home"}

