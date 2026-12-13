"""Финальный проект, этап 6: регрессионный набор перед релизом витрины /shop.

Сдаётся файлом целиком: verify.py запускает его на каждой версии магазина с багом (их 19),
и на каждой хотя бы один тест должен упасть. Файл самодостаточный — как настоящий тестовый проект,
который можно выложить в портфолио: Page Object, клиент API, фикстуры и тесты по требованиям /shop/spec.
"""

import json
import re
import uuid

import pytest
from playwright.sync_api import APIRequestContext, Page, expect

USER, PASSWORD = "student", "playwright123"


# ---------- Page Object ----------

class ShopPage:
    """Общее для всех страниц магазина: шапка с пользователем и счётчиком корзины."""

    def __init__(self, page: Page):
        self.page = page
        self.username = page.get_by_test_id("username")
        self.cart_count = page.get_by_test_id("cart-count")

    def open_cart(self) -> "CartPage":
        self.page.get_by_role("link", name=re.compile(r"^Корзина")).click()
        return CartPage(self.page)


class LoginPage(ShopPage):
    def __init__(self, page: Page):
        super().__init__(page)
        self.login_field = page.get_by_label("Логин")
        self.password = page.get_by_label("Пароль")
        self.submit = page.get_by_role("button", name="Войти")
        self.error = page.get_by_role("alert")

    def open(self) -> "LoginPage":
        self.page.goto("/shop/login")
        return self

    def login(self, username: str = USER, password: str = PASSWORD) -> "CatalogPage":
        self.login_field.fill(username)
        self.password.fill(password)
        self.submit.click()
        self.page.wait_for_url("**/shop")
        return CatalogPage(self.page)


class CatalogPage(ShopPage):
    def __init__(self, page: Page):
        super().__init__(page)
        self.search = page.get_by_label("Поиск")
        self.category = page.get_by_label("Категория")
        self.sort = page.get_by_label("Сортировка")
        self.cards = page.get_by_test_id("product-card")
        self.toast = page.get_by_role("status")

    def open(self) -> "CatalogPage":
        self.page.goto("/shop")
        return self

    def card(self, name: str):
        return self.page.get_by_role("article", name=name, exact=True)

    def prices(self):
        return self.cards.get_by_test_id("product-price")

    def price_of(self, name: str):
        return self.card(name).get_by_test_id("product-price")

    def find(self, text: str) -> "CatalogPage":
        self.search.fill(text)
        return self

    def add_to_cart(self, name: str) -> "CatalogPage":
        self.card(name).get_by_role("button", name="В корзину").click()
        # Дожидаемся ответа сервера, иначе следующий шаг может уйти со страницы раньше запроса
        expect(self.toast).to_have_text(f"«{name}» в корзине")
        return self


class CartPage(ShopPage):
    def __init__(self, page: Page):
        super().__init__(page)
        self.lines = page.get_by_test_id("cart-line")
        self.subtotal = page.get_by_test_id("cart-subtotal")
        self.discount = page.get_by_test_id("cart-discount")
        self.total = page.get_by_test_id("cart-total")
        self.promo = page.get_by_label("Промокод")
        self.promo_error = page.get_by_role("alert")

    def open(self) -> "CartPage":
        self.page.goto("/shop/cart")
        return self

    def line(self, name: str):
        return self.lines.filter(has=self.page.get_by_test_id("line-name").get_by_text(name, exact=True))

    def qty(self, name: str):
        return self.line(name).get_by_test_id("line-qty")

    def line_sum(self, name: str):
        return self.line(name).get_by_test_id("line-sum")

    def increase(self, name: str) -> "CartPage":
        self.line(name).get_by_role("button", name="Увеличить количество").click()
        return self

    def remove(self, name: str) -> "CartPage":
        self.line(name).get_by_role("button", name="Удалить").click()
        return self

    def apply_promo(self, code: str) -> "CartPage":
        self.promo.fill(code)
        self.page.get_by_role("button", name="Применить").click()
        return self

    def checkout(self) -> "CheckoutPage":
        self.page.get_by_role("link", name="Оформить заказ").click()
        return CheckoutPage(self.page)


class CheckoutPage(ShopPage):
    FIELDS = {"name": "Имя", "email": "Email", "phone": "Телефон", "address": "Адрес"}

    def __init__(self, page: Page):
        super().__init__(page)
        self.delivery_cost = page.get_by_test_id("delivery-cost")
        self.to_pay = page.get_by_test_id("to-pay")

    def open(self) -> "CheckoutPage":
        self.page.goto("/shop/checkout")
        return self

    def fill(self, **values: str) -> "CheckoutPage":
        for field, value in values.items():
            self.page.get_by_label(self.FIELDS[field], exact=True).fill(value)
        return self

    def choose(self, delivery: str) -> "CheckoutPage":
        self.page.get_by_role("radio", name=delivery).check()
        return self

    def submit(self) -> "OrderPage":
        self.page.get_by_role("button", name="Подтвердить заказ").click()
        return OrderPage(self.page)

    def error_for(self, field: str):
        return self.page.locator(f"#{field}-error")


class OrdersPage(ShopPage):
    def open(self) -> "OrdersPage":
        self.page.goto("/shop/orders")
        return self

    def row(self, number: str):
        return self.page.get_by_role("row").filter(has=self.page.get_by_role("link", name=number, exact=True))


class OrderPage(ShopPage):
    def __init__(self, page: Page):
        super().__init__(page)
        self.title = page.get_by_test_id("order-title")
        self.delivery = page.get_by_test_id("order-delivery")
        self.total = page.get_by_test_id("order-total")


# ---------- API и фикстуры ----------

class ShopApi:
    """Тонкий клиент API витрины. page.request делит cookie с браузером — значит, и копию магазина."""

    def __init__(self, request: APIRequestContext, token: str):
        self.request = request
        self.headers = {"Authorization": f"Bearer {token}"}

    def add_to_cart(self, product_id: int, qty: int = 1) -> dict:
        resp = self.request.post("/api/shop/cart/items", headers=self.headers,
                                 data={"product_id": product_id, "qty": qty})
        expect(resp).to_be_ok()
        return resp.json()

    def cart(self) -> dict:
        return self.request.get("/api/shop/cart", headers=self.headers).json()

    def purchases(self) -> list[dict]:
        resp = self.request.get("/api/shop/purchases", headers=self.headers)
        expect(resp).to_be_ok()
        return resp.json()


@pytest.fixture
def token(page: Page) -> str:
    resp = page.request.post("/api/shop/auth", data={"username": USER, "password": PASSWORD})
    expect(resp).to_be_ok()
    return resp.json()["access_token"]


@pytest.fixture
def logged_in(page: Page, token: str) -> Page:
    """Вход без формы: токен из API кладётся в localStorage до загрузки любой страницы."""
    page.add_init_script(f"localStorage.setItem('shop-token', {json.dumps(token)})")
    return page


@pytest.fixture
def shop_api(page: Page, token: str) -> ShopApi:
    return ShopApi(page.request, token)


@pytest.fixture
def product(page: Page, token: str):
    """Свой товар для теста: уникальное имя, после теста — удаление."""
    headers = {"Authorization": f"Bearer {token}"}
    name = f"Тестовый товар {uuid.uuid4().hex[:8]}"
    resp = page.request.post("/api/shop/products", headers=headers,
                             data={"name": name, "price": 1234, "category": "home"})
    expect(resp).to_be_ok()
    item = resp.json()
    yield item
    page.request.delete(f"/api/shop/products/{item['id']}", headers=headers)


@pytest.fixture
def make_product(page: Page, token: str):
    """Фабрика товаров с нужной ценой; всё созданное удаляется после теста."""
    headers = {"Authorization": f"Bearer {token}"}
    created = []

    def make(price: int) -> dict:
        resp = page.request.post("/api/shop/products", headers=headers, data={
            "name": f"Товар за {price} {uuid.uuid4().hex[:6]}", "price": price, "category": "home"})
        expect(resp).to_be_ok()
        created.append(resp.json()["id"])
        return resp.json()

    yield make
    for product_id in created:
        page.request.delete(f"/api/shop/products/{product_id}", headers=headers)


CUSTOMER = {"name": "Иван Петров", "email": "ivan@example.com", "phone": "+7 999 123-45-67",
            "address": "Москва, ул. Тестовая, д. 1"}


# ---------- smoke: самое важное, гоняется на каждый коммит ----------

@pytest.mark.smoke
def test_login_and_cart_badge(page: Page):
    login = LoginPage(page).open()
    login.login_field.fill(USER)
    login.password.fill("wrong-password")
    login.submit.click()
    expect(login.error).to_have_text("Неверный логин или пароль")

    catalog = login.login()
    expect(catalog.username).to_have_text(USER)
    catalog.add_to_cart("Чистый код").add_to_cart("Наушники")
    expect(catalog.cart_count).to_have_text("2")


@pytest.mark.smoke
def test_checkout_order_matches_api(logged_in: Page, shop_api: ShopApi):
    shop_api.add_to_cart(1, qty=2)
    order = CheckoutPage(logged_in).open().fill(**CUSTOMER).choose("Курьер").submit()
    expect(order.title).to_have_text(re.compile(r"^Заказ A-\d+ оформлен$"))
    expect(order.total).to_have_text("3 370 ₽")
    expect(order.cart_count).to_have_text("0")

    saved = shop_api.purchases()
    assert [o["total"] for o in saved] == [3370]
    expect(order.title).to_have_text(f"Заказ {saved[0]['number']} оформлен")
    assert shop_api.cart()["count"] == 0

    orders = OrdersPage(logged_in).open()
    expect(orders.row(saved[0]["number"])).to_contain_text("3 370 ₽")


# ---------- регресс ----------

def test_cart_sums_and_remove(logged_in: Page, shop_api: ShopApi):
    shop_api.add_to_cart(1)  # «Чистый код», 1 490 ₽
    shop_api.add_to_cart(3)  # «Тестирование ПО», 1 190 ₽
    cart = CartPage(logged_in).open()
    cart.increase("Чистый код")
    expect(cart.line_sum("Чистый код")).to_have_text("2 980 ₽")
    expect(cart.subtotal).to_have_text("4 170 ₽")

    cart.remove("Тестирование ПО")
    expect(cart.lines).to_have_count(1)
    expect(cart.line("Чистый код")).to_be_visible()
    expect(cart.total).to_have_text("2 980 ₽")


def test_new_product_found_in_any_case(logged_in: Page, product: dict):
    catalog = CatalogPage(logged_in).open().find(product["name"].upper())
    expect(catalog.cards).to_have_count(1)
    catalog.add_to_cart(product["name"])

    cart = catalog.open_cart()
    expect(cart.qty(product["name"])).to_have_text("1")
    expect(cart.total).to_have_text("1 234 ₽")


def test_sort_by_price_desc(page: Page):
    catalog = CatalogPage(page).open()
    catalog.category.select_option(label="Электроника")
    catalog.sort.select_option(label="Сначала дороже")
    expect(catalog.prices().first).to_have_text("24 990 ₽")
    expect(catalog.prices().last).to_have_text("690 ₽")


@pytest.mark.parametrize(("field", "value", "error"), [
    pytest.param("name", "Я", "Имя — от 2 до 50 символов", id="name-one-letter"),
    pytest.param("email", "ivan@mail", "Email в формате name@example.com", id="email-without-dot"),
    pytest.param("phone", "+7 999 123-45-6", "Телефон в формате +7 999 123-45-67", id="phone-9-digits"),
    pytest.param("address", "", "Адрес доставки — не короче 10 символов", id="courier-without-address"),
])
def test_checkout_rejects_invalid_data(logged_in: Page, shop_api: ShopApi, field: str, value: str, error: str):
    shop_api.add_to_cart(1)
    checkout = CheckoutPage(logged_in).open()
    checkout.fill(**{**CUSTOMER, field: value}).choose("Курьер").submit()
    expect(checkout.error_for(field)).to_have_text(error)
    assert shop_api.purchases() == []


@pytest.mark.parametrize(("price", "promo", "discount", "delivery"), [
    pytest.param(4999, None, "0 ₽", "390 ₽", id="4999-courier-paid"),
    pytest.param(5000, None, "0 ₽", "бесплатно", id="5000-courier-free"),
    pytest.param(5555, " sale10 ", "−555 ₽", "бесплатно", id="promo-any-case-rounds-down"),
    pytest.param(5500, "SALE10", "−550 ₽", "390 ₽", id="threshold-after-discount"),
])
def test_delivery_and_promo_boundaries(logged_in: Page, shop_api: ShopApi, make_product, price: int,
                                       promo: str | None, discount: str, delivery: str):
    shop_api.add_to_cart(make_product(price)["id"])
    cart = CartPage(logged_in).open()
    if promo:
        cart.apply_promo(promo)
    expect(cart.discount).to_have_text(discount)
    expect(cart.checkout().choose("Курьер").delivery_cost).to_have_text(delivery)
