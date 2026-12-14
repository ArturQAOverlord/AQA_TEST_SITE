import pytest
from playwright.sync_api import APIRequestContext, Playwright


@pytest.fixture
def api(playwright: Playwright, base_url: str):
    # HTTP-клиент без браузера: относительные пути считаются от base_url
    context = playwright.request.new_context(base_url=base_url)
    yield context
    context.dispose()


def test_api_auth_token(api: APIRequestContext):
    # Документация API и консоль для пробных запросов — справа, в песочнице.
    # TODO: твои запросы и проверки
    response = api.post("/api/shop/auth", data={"username": "student", "password": "playwright123"})
    assert response.status == 200
    res = response.json()
    assert res["token_type"]=="Bearer"
    assert len(res["access_token"])>0 and type(res["access_token"])==str
    token = res["access_token"]
    
    response = api.get("/api/shop/me", headers={"Authorization": f"Bearer {token}"})
    assert response.status == 200
    res = response.json()
    assert res["username"]=="student"
    
    response = api.get("/api/shop/me")
    assert response.status == 401
    
    response = api.get("/api/shop/me", headers={"Authorization": "Bearer not-a-token"})
    assert response.status == 401
    
    response = api.post("/api/shop/auth", data={"username": "student", "password": "playwright1234"})
    assert response.status == 401
    res = response.json()
    assert res.get("access_token", None) is None
    
    response = api.get("/api/shop/products/1")
