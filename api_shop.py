"""Учебный API магазина для раздела «API Testing»: /api/shop/...

У каждого клиента своя копия магазина: при первом запросе сервер ставит cookie lab_shop, и товары,
токены и заказы живут в этой копии. Поэтому тесты не мешают друг другу (их можно гонять через
pytest -n), а каждый новый APIRequestContext начинает с чистого каталога из 23 товаров.

Баги для verify.py включает LAB_MUTANT=<миссия>:<мутант>: тест миссии должен их поймать.
Корзина, оформление заказа и покупки (/api/shop/cart, /checkout, /purchases) — бэкенд витрины /shop
для финального проекта: её баги (CAPSTONE_BUGS) включает мутант любой миссии capstone-*.
Пока из редактора идёт прогон API-миссии, запросы теста пишутся в журнал (см. app.py, api_logs).
"""

import re
import secrets
import threading
import time
from collections import OrderedDict

from flask import Flask, g, jsonify, make_response, request

CATEGORIES = ("books", "electronics", "home")
USERNAME, PASSWORD = "student", "playwright123"
MAX_CLIENTS = 500
MAX_LIMIT = 50
MAX_QTY = 10               # не больше 10 штук одного товара в корзине
PROMO_CODE, PROMO_PERCENT = "SALE10", 10
FREE_DELIVERY_FROM, COURIER_PRICE = 5000, 390
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
CONSOLE_HEADER = "X-Lab-Console"  # запросы из консоли на странице песочницы — не из теста

SEED = [
    ("Чистый код", 1490, "books", True),
    ("Python. К вершинам мастерства", 2990, "books", True),
    ("Тестирование ПО", 1190, "books", True),
    ("Механическая клавиатура", 7490, "electronics", True),
    ("Мышь беспроводная", 2190, "electronics", True),
    ("Монитор 27\"", 24990, "electronics", False),
    ("Наушники", 5990, "electronics", True),
    ("Веб-камера", 3490, "electronics", True),
    ("USB-хаб", 1290, "electronics", True),
    ("Внешний SSD 1 ТБ", 8990, "electronics", True),
    ("Колонка", 4490, "electronics", True),
    ("Зарядка 65 Вт", 2490, "electronics", True),
    ("Коврик для мыши", 690, "electronics", True),
    ("Кружка «Зелёный тест»", 590, "home", True),
    ("Лампа настольная", 2790, "home", True),
    ("Плед", 1990, "home", False),
    ("Термос", 1690, "home", True),
    ("Органайзер", 890, "home", True),
    ("Подставка для ноутбука", 1890, "home", True),
    ("Стикеры «It works on my machine»", 290, "home", True),
    ("Рюкзак", 3990, "home", True),
    ("Зонт", 1390, "home", True),
    ("Бутылка для воды", 790, "home", True),
]


def new_store() -> dict:
    products = OrderedDict(
        (i, {"id": i, "name": name, "price": price, "category": category, "in_stock": in_stock})
        for i, (name, price, category, in_stock) in enumerate(SEED, start=1))
    return {"products": products, "next_id": len(SEED) + 1, "tokens": set(), "orders": [], "idempotency": {},
            "cart": OrderedDict(), "promo": None, "purchases": []}


def is_int(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def register(app: Flask, mutant_for, api_logs: dict, capstone_mutant=lambda: None) -> None:
    """Подключает /api/shop/... к приложению. mutant_for(slug) — имя мутанта для миссии или None,
    capstone_mutant() — имя бага витрины, если сейчас проверяется миссия финального проекта."""
    stores: OrderedDict[str, dict] = OrderedDict()
    lock = threading.Lock()
    app.extensions["api_shop_logs"] = api_logs  # для тестов журнала

    def bug(slug: str, name: str) -> bool:
        return mutant_for(slug) == name

    def cbug(name: str) -> bool:
        return capstone_mutant() == name

    def store() -> dict:
        client = request.cookies.get("lab_shop", "")
        with lock:
            if client not in stores:
                client = secrets.token_hex(8)
                stores[client] = new_store()
                g.shop_new_client = client
                while len(stores) > MAX_CLIENTS:
                    stores.popitem(last=False)
            stores.move_to_end(client)
            return stores[client]

    def error(status: int, message: str, **extra):
        return make_response(jsonify(error=message, **extra), status)

    def authorized(s: dict) -> bool:
        header = request.headers.get("Authorization", "")
        if not header:
            return bug("api-auth-token", "no-auth")
        scheme, _, token = header.partition(" ")
        if scheme != "Bearer" or not token:
            return False
        return token in s["tokens"] or bug("api-auth-token", "any-token")

    def unauthorized():
        resp = error(401, "unauthorized")
        resp.headers["WWW-Authenticate"] = "Bearer"
        return resp

    def validate(data, partial: bool = False):
        """Ошибки по полям товара: {поле: сообщение}. partial — для PATCH: проверяются только переданные поля."""
        if not isinstance(data, dict):
            return {"body": "Тело запроса — JSON-объект"}
        errors = {}
        name_key = "title" if bug("api-validation", "wrong-field") else "name"
        if not partial or "name" in data:
            name = data.get("name")
            if not isinstance(name, str) or not name.strip() or len(name) > 100:
                errors[name_key] = "Название обязательно, до 100 символов"
        if not partial or "price" in data:
            price = data.get("price")
            min_price = -10**9 if bug("api-validation", "negative-price") else 1
            if not is_int(price) or price < min_price:
                errors["price"] = "Цена — целое число больше 0"
        if not partial or "category" in data:
            if data.get("category") not in CATEGORIES:
                errors["category"] = f"Категория — одна из: {', '.join(CATEGORIES)}"
        if "in_stock" in data and not isinstance(data["in_stock"], bool):
            errors["in_stock"] = "in_stock — true или false"
        return errors

    def invalid(errors):
        return make_response(jsonify(errors=errors), 400 if bug("api-validation", "status-400") else 422)

    @app.before_request
    def shop_timer():
        if request.path.startswith("/api/shop/"):
            g.shop_started = time.perf_counter()

    @app.after_request
    def shop_cookie_and_log(resp):
        client = g.pop("shop_new_client", None)
        if client:
            resp.set_cookie("lab_shop", client, httponly=True, samesite="Lax")
        if request.path.startswith("/api/shop/") and api_logs and not request.headers.get(CONSOLE_HEADER):
            entry = log_entry(resp)
            for entries in list(api_logs.values()):
                if len(entries) < 200:
                    entries.append(entry)
        return resp

    def log_entry(resp) -> dict:
        auth = request.headers.get("Authorization", "")
        if auth.startswith("Bearer ") and len(auth) > 14:
            auth = f"Bearer …{auth[-4:]}"  # токен целиком в журнал не пишем
        headers = {k: v for k, v in (("Authorization", auth),
                                     ("Idempotency-Key", request.headers.get("Idempotency-Key", ""))) if v}
        body = request.get_data(as_text=True)[:2000]
        answer = resp.get_data(as_text=True)[:2000] if not resp.direct_passthrough else ""
        location = resp.headers.get("Location")
        return {"method": request.method, "path": request.full_path.rstrip("?"), "status": resp.status_code,
                "ms": round((time.perf_counter() - g.get("shop_started", time.perf_counter())) * 1000),
                "request_headers": headers, "request_body": body,
                "response_headers": {"Content-Type": resp.content_type, **({"Location": location} if location else {})},
                "response_body": answer}

    # ---------- авторизация ----------

    @app.post("/api/shop/auth")
    def shop_auth():
        s = store()
        data = request.get_json(silent=True) or {}
        password_ok = data.get("password") == PASSWORD or bug("api-auth-token", "bad-password-ok")
        if data.get("username") != USERNAME or not password_ok:
            return error(401, "Неверный логин или пароль")
        token = secrets.token_hex(16)
        s["tokens"].add(token)
        return jsonify(access_token=token, token_type="Bearer", expires_in=3600)

    @app.get("/api/shop/me")
    def shop_me():
        s = store()
        if not authorized(s):
            return unauthorized()
        if not request.headers.get("Authorization"):
            return jsonify(username="guest", role="guest")  # мутант no-auth
        return jsonify(username=USERNAME, role="customer")

    # ---------- товары ----------

    @app.get("/api/shop/products")
    def shop_products():
        s = store()
        try:
            page = int(request.args.get("page", 1))
            limit = int(request.args.get("limit", 10))
        except ValueError:
            return invalid({"page": "page и limit — целые числа"})
        if page < 1 or not 1 <= limit <= MAX_LIMIT:
            return invalid({"limit": f"page ≥ 1, limit от 1 до {MAX_LIMIT}"})
        items = list(s["products"].values())
        category = request.args.get("category")
        if category and not bug("api-query-params", "filter-ignored"):
            items = [p for p in items if p["category"] == category]
        q = request.args.get("q", "").strip()
        if q:
            if bug("api-query-params", "search-case") or cbug("search-case"):
                items = [p for p in items if q in p["name"]]
            else:
                items = [p for p in items if q.lower() in p["name"].lower()]
        if category and bug("api-query-params", "filter-loses-one"):
            items = items[:-1]
        total = len(items)
        start = (page - 1) * limit
        if page > 1 and bug("api-pagination", "overlap"):
            start -= 1
        chunk = items[start:start + limit]
        if bug("api-pagination", "last-page-lost") and len(chunk) < limit:
            chunk = []
        if bug("api-pagination", "total-wrong"):
            total += 2
        chunk = [dict(p) for p in chunk]
        if chunk and bug("api-schema", "null-price"):
            chunk[-1]["price"] = None
        if chunk and bug("api-schema", "id-string"):
            chunk[len(chunk) // 2]["id"] = str(chunk[len(chunk) // 2]["id"])
        if chunk and bug("api-schema", "missing-field"):
            chunk[0].pop("in_stock")
        if len(chunk) > 1 and bug("api-schema", "duplicate-id"):
            chunk[1]["id"] = chunk[0]["id"]
        return jsonify(items=chunk, total=total, page=page, limit=limit)

    @app.get("/api/shop/products/<int:product_id>")
    def shop_product(product_id):
        s = store()
        product = s["products"].get(product_id)
        if product is None:
            if bug("api-get-item", "unknown-200"):
                return jsonify(None)
            return error(404, "Товар не найден")
        body = dict(product)
        if bug("api-get-item", "price-string"):
            body["price"] = str(body["price"])
        resp = make_response(jsonify(body), 201 if bug("api-get-item", "status-201") else 200)
        if bug("api-get-item", "text-content-type"):
            resp.headers["Content-Type"] = "text/html; charset=utf-8"
        return resp

    @app.post("/api/shop/products")
    def shop_product_create():
        s = store()
        if not authorized(s):
            return unauthorized()
        data = request.get_json(silent=True)
        if errors := validate(data):
            return invalid(errors)
        product = {"id": s["next_id"], "name": data["name"].strip(), "price": data["price"],
                   "category": data["category"], "in_stock": data.get("in_stock", True)}
        s["next_id"] += 1
        s["products"][product["id"]] = product
        resp = make_response(jsonify(product), 200 if bug("api-crud", "create-200") else 201)
        if not bug("api-crud", "no-location"):
            resp.headers["Location"] = f"/api/shop/products/{product['id']}"
        return resp

    @app.patch("/api/shop/products/<int:product_id>")
    def shop_product_update(product_id):
        s = store()
        if not authorized(s):
            return unauthorized()
        product = s["products"].get(product_id)
        if product is None:
            return error(404, "Товар не найден")
        data = request.get_json(silent=True)
        if errors := validate(data, partial=True):
            return invalid(errors)
        fields = {k: v for k, v in data.items() if k in ("name", "price", "category", "in_stock")}
        if "name" in fields:
            fields["name"] = fields["name"].strip()
        updated = {**product, **fields}
        if not bug("api-crud", "patch-not-saved"):
            s["products"][product_id] = updated
        return jsonify(updated)

    @app.delete("/api/shop/products/<int:product_id>")
    def shop_product_delete(product_id):
        s = store()
        if not authorized(s):
            return unauthorized()
        if product_id not in s["products"]:
            return error(404, "Товар не найден")
        if not bug("api-crud", "delete-not-deleted"):
            del s["products"][product_id]
        return "", 204

    # ---------- заказы ----------

    @app.get("/api/shop/orders")
    def shop_orders():
        s = store()
        if not authorized(s):
            return unauthorized()
        return jsonify(s["orders"])

    @app.post("/api/shop/orders")
    def shop_order_create():
        s = store()
        if not authorized(s):
            return unauthorized()
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            return invalid({"body": "Тело запроса — JSON-объект"})
        errors = {}
        if not is_int(data.get("product_id")) or data["product_id"] not in s["products"]:
            errors["product_id"] = "Нет такого товара"
        if not is_int(data.get("qty")) or data["qty"] < 1:
            errors["qty"] = "Количество — целое число от 1"
        if errors:
            return invalid(errors)
        key = request.headers.get("Idempotency-Key", "")
        body = {"product_id": data["product_id"], "qty": data["qty"]}
        if key and not bug("api-idempotency", "duplicate"):
            seen = s["idempotency"].get(key)
            if seen is not None:
                if seen["body"] != body and not bug("api-idempotency", "conflict-ignored"):
                    return error(409, "Ключ идемпотентности уже использован с другим телом запроса")
                return make_response(jsonify(seen["order"]), 201 if bug("api-idempotency", "repeat-201") else 200)
        product = s["products"][data["product_id"]]
        order = {"id": len(s["orders"]) + 1, **body, "total": product["price"] * body["qty"], "status": "created"}
        s["orders"].append(order)
        if key:
            s["idempotency"][key] = {"body": body, "order": order}
        return make_response(jsonify(order), 201)

    # ---------- корзина и оформление заказа (витрина /shop, финальный проект) ----------

    def cart_lines(s: dict) -> list[dict]:
        lines = []
        for product_id, qty in s["cart"].items():
            product = s["products"].get(product_id)
            if product is not None:
                lines.append({"product_id": product_id, "name": product["name"], "price": product["price"],
                              "qty": qty, "sum": product["price"] * qty})
        return lines

    def courier_cost(subtotal: int, discounted: int) -> int:
        """Курьер бесплатно, если сумма ПОСЛЕ скидки от FREE_DELIVERY_FROM, иначе COURIER_PRICE."""
        base = subtotal if cbug("free-delivery-before-discount") else discounted
        free = base > FREE_DELIVERY_FROM if cbug("free-delivery-boundary") else base >= FREE_DELIVERY_FROM
        return 0 if free else COURIER_PRICE

    def cart_view(s: dict) -> dict:
        lines = cart_lines(s)
        subtotal = sum(line["price"] if cbug("total-ignores-qty") else line["sum"] for line in lines)
        discount = 0
        if s["promo"]:
            share = subtotal * PROMO_PERCENT
            discount = -(-share // 100) if cbug("discount-rounding") else share // 100  # вниз до рубля
        total = subtotal - discount
        return {"items": lines, "count": sum(line["qty"] for line in lines), "subtotal": subtotal,
                "promo": s["promo"], "discount": discount, "total": total,
                "delivery": {"courier": courier_cost(subtotal, total), "pickup": 0}}

    def qty_error(qty):
        if not is_int(qty) or not 1 <= qty <= MAX_QTY:
            return {"qty": f"Количество — от 1 до {MAX_QTY}"}
        return None

    @app.get("/api/shop/cart")
    def shop_cart():
        s = store()
        if not authorized(s):
            return unauthorized()
        return jsonify(cart_view(s))

    @app.post("/api/shop/cart/items")
    def shop_cart_add():
        s = store()
        if not authorized(s):
            return unauthorized()
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            return invalid({"body": "Тело запроса — JSON-объект"})
        product = s["products"].get(data.get("product_id")) if is_int(data.get("product_id")) else None
        if product is None:
            return invalid({"product_id": "Нет такого товара"})
        if not product["in_stock"]:
            return invalid({"product_id": "Товара нет в наличии"})
        qty = data.get("qty", 1)
        if errors := qty_error(qty):
            return invalid(errors)
        new_qty = s["cart"].get(product["id"], 0) + qty + (1 if cbug("add-wrong-qty") else 0)
        if new_qty > MAX_QTY:
            return invalid({"qty": f"Не больше {MAX_QTY} штук одного товара"})
        s["cart"][product["id"]] = new_qty
        return jsonify(cart_view(s))

    @app.patch("/api/shop/cart/items/<int:product_id>")
    def shop_cart_update(product_id):
        s = store()
        if not authorized(s):
            return unauthorized()
        if product_id not in s["cart"]:
            return error(404, "Этого товара нет в корзине")
        qty = (request.get_json(silent=True) or {}).get("qty")
        if errors := qty_error(qty):
            return invalid(errors)
        s["cart"][product_id] = qty
        return jsonify(cart_view(s))

    @app.delete("/api/shop/cart/items/<int:product_id>")
    def shop_cart_remove(product_id):
        s = store()
        if not authorized(s):
            return unauthorized()
        if product_id not in s["cart"]:
            return error(404, "Этого товара нет в корзине")
        if cbug("remove-wrong-line"):
            product_id = next(iter(s["cart"]))
        del s["cart"][product_id]
        return jsonify(cart_view(s))

    @app.post("/api/shop/cart/promo")
    def shop_cart_promo():
        s = store()
        if not authorized(s):
            return unauthorized()
        code = str((request.get_json(silent=True) or {}).get("code", "")).strip()
        if (code if cbug("promo-case") else code.upper()) != PROMO_CODE:
            return invalid({"code": "Промокод не найден"})
        s["promo"] = PROMO_CODE
        return jsonify(cart_view(s))

    @app.delete("/api/shop/cart/promo")
    def shop_cart_promo_remove():
        s = store()
        if not authorized(s):
            return unauthorized()
        s["promo"] = None
        return jsonify(cart_view(s))

    def checkout_errors(data: dict) -> dict:
        errors = {}
        name = data.get("name")
        min_name = 1 if cbug("name-one-letter") else 2
        if not isinstance(name, str) or not min_name <= len(name.strip()) <= 50:
            errors["name"] = "Имя — от 2 до 50 символов"
        email = data.get("email")
        email_ok = (re.fullmatch(r"[^@\s]+@[^@\s]+", email.strip()) if cbug("email-no-domain-dot")
                    else EMAIL_RE.match(email.strip())) if isinstance(email, str) else None
        if not email_ok:
            errors["email"] = "Email в формате name@example.com"
        phone = re.sub(r"[\s()-]", "", data.get("phone")) if isinstance(data.get("phone"), str) else ""
        if not re.fullmatch(r"\+7\d{9,10}" if cbug("phone-short") else r"\+7\d{10}", phone):
            errors["phone"] = "Телефон в формате +7 999 123-45-67"
        if data.get("delivery") not in ("courier", "pickup"):
            errors["delivery"] = "Выберите способ доставки"
        address = data.get("address") if isinstance(data.get("address"), str) else ""
        if data.get("delivery") == "courier" and len(address.strip()) < 10 and not cbug("address-not-required"):
            errors["address"] = "Адрес доставки — не короче 10 символов"
        return errors

    @app.post("/api/shop/checkout")
    def shop_checkout():
        s = store()
        if not authorized(s):
            return unauthorized()
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            return invalid({"body": "Тело запроса — JSON-объект"})
        if errors := checkout_errors(data):
            return invalid(errors)
        cart = cart_view(s)
        if not cart["items"]:
            return invalid({"cart": "Корзина пуста"})
        delivery_cost = cart["delivery"][data["delivery"]]
        purchase_id = len(s["purchases"]) + 1
        purchase = {
            "id": purchase_id, "number": f"A-{1000 + purchase_id}", "status": "created",
            "items": cart["items"], "subtotal": cart["subtotal"], "promo": cart["promo"], "discount": cart["discount"],
            "delivery": data["delivery"], "delivery_cost": delivery_cost,
            "total": cart["total"] + (0 if cbug("order-without-delivery") else delivery_cost),
            "customer": {"name": data["name"].strip(), "email": data["email"].strip(),
                         "phone": re.sub(r"[\s()-]", "", data["phone"]),
                         "address": (data.get("address") or "").strip() if data["delivery"] == "courier" else ""},
        }
        s["purchases"].append(purchase)
        if not cbug("cart-not-cleared"):
            s["cart"].clear()
            s["promo"] = None
        resp = make_response(jsonify(purchase), 201)
        resp.headers["Location"] = f"/api/shop/purchases/{purchase_id}"
        return resp

    @app.get("/api/shop/purchases")
    def shop_purchases():
        s = store()
        if not authorized(s):
            return unauthorized()
        return jsonify(s["purchases"])

    @app.get("/api/shop/purchases/<int:purchase_id>")
    def shop_purchase(purchase_id):
        s = store()
        if not authorized(s):
            return unauthorized()
        if not 1 <= purchase_id <= len(s["purchases"]):
            return error(404, "Заказ не найден")
        return jsonify(s["purchases"][purchase_id - 1])
