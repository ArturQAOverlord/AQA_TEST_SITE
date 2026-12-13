"""Эталоны раздела Test Data & DB: тест ходит в SQLite-базу стенда (lab_db.py) напрямую."""

import hashlib
import sqlite3
import uuid

import pytest
from playwright.sync_api import Page, expect


@pytest.fixture
def db(page: Page):
    # Путь к базе стенда отдаёт сам стенд; в настоящем проекте строка подключения приходит из конфигурации
    path = page.request.get("/api/db/info").json()["path"]
    conn = sqlite3.connect(path, timeout=15, isolation_level=None)
    conn.row_factory = sqlite3.Row
    yield conn
    conn.close()


# ---------- db-registration ----------

@pytest.fixture
def new_email(db: sqlite3.Connection):
    """Уникальный email с заглавными буквами; пользователя с ним удаляем после теста, что бы ни случилось."""
    email = f"Test.{uuid.uuid4().hex[:8]}@Lab.Test"
    yield email
    db.execute("DELETE FROM users WHERE lower(email) = ?", (email.lower(),))


def test_db_registration(page: Page, db: sqlite3.Connection, new_email: str):
    page.goto("/play/db-registration")
    page.get_by_label("Email").fill(new_email)
    page.get_by_label("Имя").fill("Тест Регистров")
    page.get_by_label("Пароль").fill("Secret123")
    page.get_by_role("button", name="Зарегистрироваться").click()
    expect(page.get_by_role("status")).to_contain_text("Проверьте почту")

    rows = db.execute("SELECT * FROM users WHERE lower(email) = ?", (new_email.lower(),)).fetchall()
    assert len(rows) == 1
    user = rows[0]
    assert user["email"] == new_email.lower()
    assert user["password_hash"] != "Secret123" and user["password_hash"].startswith("sha256$")
    assert user["status"] == "pending"
    assert user["role"] == "customer"


# ---------- db-seed ----------

@pytest.fixture
def user_with_orders(db: sqlite3.Connection):
    cur = db.execute("INSERT INTO users (email, name, password_hash) VALUES (?, ?, ?)",
                     (f"seed-{uuid.uuid4().hex[:8]}@lab.test", "Тест Сидов", "sha256$x"))
    user_id = cur.lastrowid
    db.executemany("INSERT INTO orders (user_id, number, status, total_cents) VALUES (?, ?, ?, ?)", [
        (user_id, "T-1", "new", 100000),
        (user_id, "T-2", "paid", 250050),
        (user_id, "T-3", "cancelled", 70000),
    ])
    yield user_id
    db.execute("DELETE FROM orders WHERE user_id = ?", (user_id,))
    db.execute("DELETE FROM users WHERE id = ?", (user_id,))


def test_db_seed(page: Page, user_with_orders: int):
    page.goto(f"/play/db-seed?user={user_with_orders}")
    rows = page.get_by_role("row")
    expect(rows).to_have_count(4)  # заголовок + три заказа
    for number, status in (("T-1", "Новый"), ("T-2", "Оплачен"), ("T-3", "Отменён")):
        expect(rows.filter(has_text=number)).to_contain_text(status)
    expect(page.get_by_test_id("paid-total")).to_have_text("2 500,50 ₽")


# ---------- data-factory ----------

PASSWORD = "Secret123"


@pytest.fixture
def make_user(db: sqlite3.Connection):
    """Фабрика пользователей: нужные роль и статус одной строкой, остальное — по умолчанию."""
    created = []

    def make(role: str = "customer", status: str = "active") -> str:
        email = f"user-{uuid.uuid4().hex[:8]}@lab.test"
        db.execute("INSERT INTO users (email, name, password_hash, status, role) VALUES (?, ?, ?, ?, ?)",
                   (email, "Тест Фабрикин", "sha256$" + hashlib.sha256(PASSWORD.encode()).hexdigest(), status, role))
        created.append(email)
        return email

    yield make
    for email in created:
        db.execute("DELETE FROM users WHERE email = ?", (email,))


@pytest.mark.parametrize(("role", "status", "expected"), [
    pytest.param("admin", "active", "admin", id="admin-sees-admin-panel"),
    pytest.param("customer", "active", "customer", id="customer-without-admin-panel"),
    pytest.param("customer", "blocked", "Учётная запись заблокирована", id="blocked"),
    pytest.param("customer", "pending", "Подтвердите email — ссылка в письме", id="pending"),
])
def test_data_factory(page: Page, make_user, role: str, status: str, expected: str):
    email = make_user(role=role, status=status)
    page.goto("/play/data-factory")
    page.get_by_label("Email").fill(email)
    page.get_by_label("Пароль").fill(PASSWORD)
    page.get_by_role("button", name="Войти").click()

    if expected in ("admin", "customer"):
        expect(page.get_by_text("Здравствуйте, Тест Фабрикин!")).to_be_visible()
        admin_link = page.get_by_role("link", name="Админка")
        if expected == "admin":
            expect(admin_link).to_be_visible()
        else:
            expect(admin_link).to_be_hidden()
    else:
        expect(page.get_by_role("alert")).to_have_text(expected)


# ---------- db-transfer ----------

@pytest.fixture
def accounts(db: sqlite3.Connection):
    owner = f"owner-{uuid.uuid4().hex[:8]}@lab.test"
    ids = {title: db.execute("INSERT INTO accounts (owner, title, balance_cents) VALUES (?, ?, ?)",
                             (owner, title, cents)).lastrowid
           for title, cents in (("Основной", 100000), ("Копилка", 0))}
    yield owner, ids
    both = (*ids.values(), *ids.values())
    db.execute("DELETE FROM transfers WHERE from_id IN (?, ?) OR to_id IN (?, ?)", both)
    db.execute("DELETE FROM accounts WHERE owner = ?", (owner,))


def balances(db: sqlite3.Connection, owner: str) -> dict[str, int]:
    rows = db.execute("SELECT title, balance_cents FROM accounts WHERE owner = ?", (owner,))
    return {row["title"]: row["balance_cents"] for row in rows}


def transfer_amounts(db: sqlite3.Connection, ids: dict[str, int]) -> list[int]:
    rows = db.execute("SELECT amount_cents FROM transfers WHERE from_id IN (?, ?) ORDER BY id", tuple(ids.values()))
    return [row["amount_cents"] for row in rows]


def test_db_transfer(page: Page, db: sqlite3.Connection, accounts):
    owner, ids = accounts
    page.goto(f"/play/db-transfer?owner={owner}")
    page.get_by_label("Со счёта").select_option(label="Основной")
    page.get_by_label("На счёт").select_option(label="Копилка")
    page.get_by_label("Сумма, ₽").fill("256,15")
    page.get_by_role("button", name="Перевести").click()
    expect(page.get_by_role("status")).to_have_text("Переведено 256,15 ₽")
    assert balances(db, owner) == {"Основной": 74385, "Копилка": 25615}
    assert transfer_amounts(db, ids) == [25615]

    # Неудачный перевод не должен ничего менять — ни балансы, ни журнал переводов
    before = balances(db, owner)
    page.get_by_label("Сумма, ₽").fill("800")
    page.get_by_role("button", name="Перевести").click()
    expect(page.get_by_role("status")).to_have_text("Недостаточно средств")
    assert balances(db, owner) == before
    assert transfer_amounts(db, ids) == [25615]
