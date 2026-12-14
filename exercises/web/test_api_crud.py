import pytest
from playwright.sync_api import APIRequestContext, Playwright


@pytest.fixture
def api(playwright: Playwright, base_url: str):
    # HTTP-клиент без браузера: относительные пути считаются от base_url
    context = playwright.request.new_context(base_url=base_url)
    yield context
    context.dispose()


def test_api_crud(api: APIRequestContext):
    # Документация API и консоль для пробных запросов — справа, в песочнице.
    # TODO: твои запросы и проверки
    response = api.post("/api/shop/auth", data={"username":"student", "password":"playwright123"})
    token = response.json()["access_token"]    
    
    
    response = api.post(
'/api/shop/products', 
data={"name": "Тестовый товар", 
"price": 1000, 
"category": "home"}, headers={"Authorization":f"Bearer {token}"})
                        
    assert response.status == 201
    res = response.json()
    
    dicto = {"name": "Тестовый товар", "price": 1000, "category": "home"}
    for i in dicto:
        assert res[i]==dicto[i]
    assert len(res)==len(dicto)+2
    idshka = res["id"]
    loka = response.headers["location"]
    
    response = api.get(loka)
    assert response.status == 200
    res = response.json()
    for i in dicto:
        assert dicto[i]==res[i]
        
    response = api.patch(f"/api/shop/products/{idshka}", data={"price": 1500}, headers={"Authorization":f"Bearer {token}"})
    assert response.status == 200
    
    response = api.get(f"/api/shop/products/{idshka}")
    assert response.status == 200
    res = response.json()
    assert res["price"]==1500
    
    responce = api.delete(f"/api/shop/products/{idshka}", headers={"Authorization": f"Bearer {token}"})
    assert responce.status == 204
    
    response = api.get(f"/api/shop/products/{idshka}")
    assert response.status == 404
    
    
    