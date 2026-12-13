"""Стенды раздела «Test Data & DB»: учебное приложение, которое хранит данные в SQLite-файле.

Тест подключается к той же базе напрямую (sqlite3 из стандартной библиотеки) — как к базе тестового
стенда на работе: проверяет, что действие в UI оставило в таблицах, и готовит данные INSERT-ом.
Путь к файлу отдаёт GET /api/db/info (в настоящем проекте строку подключения берут из конфигурации).

База общая для всех тестов, а при verify.py — и для серверов-мутантов, поэтому тесты работают
только со своими данными (уникальный email, свой владелец счетов) и убирают их за собой.
В базе есть «чужие» данные (DEMO_*), чтобы ошибки выборки было видно.

Баги для verify.py — bug("<миссия>", "<мутант>").
"""

import hashlib
import re
import sqlite3
from contextlib import contextmanager
from decimal import Decimal, InvalidOperation
from pathlib import Path

from flask import Flask, jsonify, request

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    email         TEXT NOT NULL UNIQUE,
    name          TEXT NOT NULL,
    password_hash TEXT NOT NULL,
    status        TEXT NOT NULL DEFAULT 'pending',   -- pending | active | blocked
    role          TEXT NOT NULL DEFAULT 'customer',  -- customer | admin
    created_at    TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS orders (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id     INTEGER NOT NULL REFERENCES users(id),
    number      TEXT NOT NULL,
    status      TEXT NOT NULL,                       -- new | paid | cancelled
    total_cents INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS accounts (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    owner         TEXT NOT NULL,
    title         TEXT NOT NULL,
    balance_cents INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS transfers (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    from_id      INTEGER NOT NULL REFERENCES accounts(id),
    to_id        INTEGER NOT NULL REFERENCES accounts(id),
    amount_cents INTEGER NOT NULL,
    created_at   TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
"""

# «Чужие» данные: при неверной выборке они попадают на страницу
DEMO = """
INSERT OR IGNORE INTO users (id, email, name, password_hash, status, role) VALUES
    (1, 'demo-anna@lab.test', 'Анна (демо)', 'sha256$x', 'active', 'customer'),
    (2, 'demo-admin@lab.test', 'Админ (демо)', 'sha256$x', 'active', 'admin');
INSERT OR IGNORE INTO orders (id, user_id, number, status, total_cents) VALUES
    (1, 1, 'D-0001', 'paid', 150000),
    (2, 1, 'D-0002', 'new', 99000);
INSERT OR IGNORE INTO accounts (id, owner, title, balance_cents) VALUES
    (1, 'demo@lab.test', 'Демо-счёт', 500000);
"""

STATUS_LABELS = {"new": "Новый", "paid": "Оплачен", "cancelled": "Отменён"}
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def password_hash(password: str) -> str:
    """Как стенд хранит пароль. Учебная схема: в настоящих системах — bcrypt/argon2 с солью."""
    return "sha256$" + hashlib.sha256(password.encode()).hexdigest()


def money(cents: int) -> str:
    rub, kop = divmod(abs(cents), 100)
    text = f"{rub:,}".replace(",", " ") + f",{kop:02d} ₽"
    return ("−" if cents < 0 else "") + text


def register(app: Flask, mutant_for, path: Path) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)

    def connect() -> sqlite3.Connection:
        conn = sqlite3.connect(path, timeout=15, isolation_level=None)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA busy_timeout = 15000")
        return conn

    @contextmanager
    def db():
        conn = connect()
        try:
            yield conn
        finally:
            conn.close()

    with db() as conn:
        conn.execute("PRAGMA journal_mode = WAL")  # читатели не ждут писателей: тест и сервер работают параллельно
        conn.executescript(SCHEMA + DEMO)
    app.extensions["lab_db_path"] = path

    def bug(slug: str, name: str) -> bool:
        return mutant_for(slug) == name

    def payload() -> dict:
        data = request.get_json(silent=True)
        return data if isinstance(data, dict) else {}

    def fail(status: int, message: str, **extra):
        return jsonify(error=message, **extra), status

    @app.get("/api/db/info")
    def db_info():
        return jsonify(path=str(path.resolve()), tables=["users", "orders", "accounts", "transfers"])

    # ---------- регистрация (db-registration) ----------

    @app.post("/api/db/register")
    def db_register():
        data = payload()
        email = str(data.get("email", "")).strip()
        name = str(data.get("name", "")).strip()
        password = str(data.get("password", ""))
        errors = {}
        if not EMAIL_RE.match(email):
            errors["email"] = "Email в формате name@example.com"
        if len(name) < 2:
            errors["name"] = "Имя — от 2 символов"
        if len(password) < 8:
            errors["password"] = "Пароль — от 8 символов"
        if errors:
            return jsonify(errors=errors), 422
        stored_email = email if bug("db-registration", "email-not-normalized") else email.lower()
        stored_hash = password if bug("db-registration", "password-plain") else password_hash(password)
        status = "active" if bug("db-registration", "status-active") else "pending"
        role = "admin" if bug("db-registration", "role-admin") else "customer"
        with db() as conn:
            if conn.execute("SELECT 1 FROM users WHERE lower(email) = ?", (email.lower(),)).fetchone():
                return fail(409, "Пользователь с таким email уже зарегистрирован")
            cur = conn.execute("INSERT INTO users (email, name, password_hash, status, role) VALUES (?, ?, ?, ?, ?)",
                               (stored_email, name, stored_hash, status, role))
        return jsonify(id=cur.lastrowid), 201

    # ---------- заказы пользователя (db-seed) ----------

    @app.get("/api/db/orders")
    def db_orders():
        try:
            user_id = int(request.args.get("user", ""))
        except ValueError:
            return fail(400, "Нужен параметр user — id пользователя")
        with db() as conn:
            user = conn.execute("SELECT id, name FROM users WHERE id = ?", (user_id,)).fetchone()
            if user is None:
                return fail(404, "Пользователь не найден")
            sql = "SELECT number, status, total_cents FROM orders"
            args: tuple = ()
            if not bug("db-seed", "ignores-user-filter"):
                sql, args = sql + " WHERE user_id = ?", (user_id,)
            rows = conn.execute(sql + " ORDER BY id", args).fetchall()
        labels = dict(STATUS_LABELS)
        if bug("db-seed", "status-label-swap"):
            labels["paid"], labels["new"] = labels["new"], labels["paid"]
        counted = {"paid", "cancelled"} if bug("db-seed", "paid-total-includes-cancelled") else {"paid"}
        paid = sum(r["total_cents"] for r in rows if r["status"] in counted)
        return jsonify(user={"id": user["id"], "name": user["name"]}, paid=money(paid),
                       orders=[{"number": r["number"], "status": labels.get(r["status"], r["status"]),
                                "total": money(r["total_cents"])} for r in rows])

    # ---------- вход по ролям и статусам (data-factory) ----------

    @app.post("/api/db/login")
    def db_login():
        data = payload()
        email = str(data.get("email", "")).strip().lower()
        with db() as conn:
            user = conn.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
        if user is None or user["password_hash"] != password_hash(str(data.get("password", ""))):
            return fail(401, "Неверный email или пароль")
        if user["status"] == "blocked" and not bug("data-factory", "blocked-can-login"):
            return fail(403, "Учётная запись заблокирована")
        if user["status"] == "pending" and not bug("data-factory", "pending-can-login"):
            return fail(403, "Подтвердите email — ссылка в письме")
        admin = user["role"] == "admin" or bug("data-factory", "customer-sees-admin")
        return jsonify(name=user["name"], admin=admin)

    # ---------- переводы между счетами (db-transfer) ----------

    @app.get("/api/db/accounts")
    def db_accounts():
        owner = request.args.get("owner", "")
        with db() as conn:
            rows = conn.execute("SELECT id, title, balance_cents FROM accounts WHERE owner = ? ORDER BY id",
                                (owner,)).fetchall()
        return jsonify(accounts=[{"id": r["id"], "title": r["title"], "balance": money(r["balance_cents"])}
                                 for r in rows])

    def to_cents(raw) -> int | None:
        text = str(raw).strip().replace(" ", "").replace(",", ".")
        if bug("db-transfer", "float-rounding"):
            try:
                return int(float(text) * 100)  # классика: 256.15 * 100 = 25614.999…
            except ValueError:
                return None
        try:
            value = Decimal(text)
        except InvalidOperation:
            return None
        if not value.is_finite() or value != value.quantize(Decimal("0.01")):
            return None
        return int(value * 100)

    @app.post("/api/db/transfer")
    def db_transfer():
        data = payload()
        owner = str(data.get("owner", ""))
        cents = to_cents(data.get("amount", ""))
        if cents is None or cents <= 0:
            return fail(422, "Сумма — положительное число, не больше двух знаков после запятой")
        try:
            from_id, to_id = int(data.get("from_id")), int(data.get("to_id"))
        except (TypeError, ValueError):
            return fail(422, "Выберите счета")
        if from_id == to_id:
            return fail(422, "Счета списания и зачисления должны различаться")
        with db() as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                accounts = {r["id"]: r for r in conn.execute(
                    "SELECT id, balance_cents FROM accounts WHERE owner = ? AND id IN (?, ?)", (owner, from_id, to_id))}
                if len(accounts) != 2:
                    conn.execute("ROLLBACK")
                    return fail(404, "Счёт не найден")
                enough = accounts[from_id]["balance_cents"] >= cents
                if not enough and bug("db-transfer", "partial-on-error"):
                    # списание уже прошло, а зачисление — нет: перевод не атомарный
                    conn.execute("UPDATE accounts SET balance_cents = balance_cents - ? WHERE id = ?", (cents, from_id))
                    conn.execute("COMMIT")
                    return fail(422, "Недостаточно средств")
                if not enough and not bug("db-transfer", "overdraft-allowed"):
                    conn.execute("ROLLBACK")
                    return fail(422, "Недостаточно средств")
                conn.execute("UPDATE accounts SET balance_cents = balance_cents - ? WHERE id = ?", (cents, from_id))
                if not bug("db-transfer", "credit-missing"):
                    conn.execute("UPDATE accounts SET balance_cents = balance_cents + ? WHERE id = ?", (cents, to_id))
                conn.execute("INSERT INTO transfers (from_id, to_id, amount_cents) VALUES (?, ?, ?)",
                             (from_id, to_id, cents))
                conn.execute("COMMIT")
            except Exception:
                conn.execute("ROLLBACK")
                raise
        return jsonify(ok=True, message=f"Переведено {money(cents)}")
