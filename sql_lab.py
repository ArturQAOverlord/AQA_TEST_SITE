"""SQL-тренажёр трека Manual QA: учебная база магазина, задания и проверка запросов.

Каждый запуск идёт на свежей копии базы в памяти (SQLite), поэтому UPDATE и DELETE ничего
не ломают. Задание проверяется сравнением с результатом эталонного запроса: важны значения
и число столбцов, но не их имена (псевдонимы у всех разные), а порядок строк — только если
задание требует сортировку. В заданиях на изменение данных сравнивается состояние таблиц
после запроса.

В данных нарочно есть то, что встречается на настоящих стендах: дубль email, пустая строка
вместо NULL, заказ с несуществующим покупателем и заказ, у которого сумма не сходится с позициями.
"""

import sqlite3
import time
from collections import Counter
from dataclasses import dataclass

# Внешние ключи объявлены, но SQLite по умолчанию их не проверяет — как на многих стендах,
# поэтому «битые» записи в базе возможны
SCHEMA = """
CREATE TABLE users (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    email TEXT NOT NULL,
    city TEXT,
    age INTEGER,
    phone TEXT,
    created_at TEXT NOT NULL
);
CREATE TABLE products (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    category TEXT NOT NULL,
    price INTEGER NOT NULL,
    stock INTEGER NOT NULL
);
CREATE TABLE orders (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id),
    created_at TEXT NOT NULL,
    status TEXT NOT NULL,
    amount INTEGER NOT NULL
);
CREATE TABLE order_items (
    order_id INTEGER NOT NULL REFERENCES orders(id),
    product_id INTEGER NOT NULL REFERENCES products(id),
    quantity INTEGER NOT NULL,
    price INTEGER NOT NULL,
    PRIMARY KEY (order_id, product_id)
);
"""

DATA = {
    "users": (
        ("id", "name", "email", "city", "age", "phone", "created_at"),
        [
            (1, "Анна Смирнова", "anna@gmail.com", "Москва", 28, "+79161234567", "2024-01-15"),
            (2, "Борис Иванов", "boris@mail.ru", "Казань", 35, None, "2024-02-03"),
            (3, "Вера Кузнецова", "vera@gmail.com", "Москва", 42, "+79035550011", "2024-02-20"),
            (4, "Глеб Попов", "gleb@yandex.ru", "Новосибирск", 19, None, "2024-03-11"),
            (5, "Дарья Соколова", "daria@gmail.com", "Санкт-Петербург", 31, "+79217778899", "2024-03-28"),
            (6, "Егор Лебедев", "egor@mail.ru", "Казань", 25, "+79601112233", "2024-04-09"),
            (7, "Жанна Козлова", "zhanna@yandex.ru", "Москва", 37, None, "2024-05-17"),
            (8, "Илья Новиков", "anna@gmail.com", "Екатеринбург", 30, "+79124445566", "2024-06-02"),
            (9, "Ксения Морозова", "ksenia@gmail.com", "Санкт-Петербург", 23, "", "2024-07-21"),
            (10, "Лев Волков", "lev@mail.ru", "Москва", None, "+79998887766", "2024-08-30"),
        ],
    ),
    "products": (
        ("id", "name", "category", "price", "stock"),
        [
            (1, "Ноутбук", "Электроника", 65000, 5),
            (2, "Мышь", "Электроника", 1500, 40),
            (3, "Клавиатура", "Электроника", 3200, 25),
            (4, "Монитор", "Электроника", 18000, 0),
            (5, "Кофеварка", "Дом", 7500, 12),
            (6, "Чайник", "Дом", 2500, 0),
            (7, "Книга «Чистый код»", "Книги", 1200, 30),
            (8, "Книга «Тестирование ПО»", "Книги", 900, 15),
            (9, "Рюкзак", "Аксессуары", 4200, 8),
            (10, "Наушники", "Электроника", 5600, 18),
            (11, "Коврик для мыши", "Аксессуары", 700, 50),
            (12, "Веб-камера", "Электроника", 4900, 3),
        ],
    ),
    "orders": (
        ("id", "user_id", "created_at", "status", "amount"),
        [
            (1, 1, "2024-03-01", "delivered", 66500),
            (2, 1, "2024-04-12", "delivered", 1200),
            (3, 2, "2024-04-15", "cancelled", 7500),
            (4, 3, "2024-05-02", "paid", 21200),
            (5, 3, "2024-05-20", "shipped", 2500),
            (6, 5, "2024-06-11", "delivered", 5600),
            (7, 5, "2024-06-30", "new", 3300),
            (8, 6, "2024-07-04", "paid", 4200),
            (9, 8, "2024-07-19", "delivered", 6000),
            (10, 10, "2024-08-31", "new", 11000),  # позиции дают 10 200 — сумма не сходится
            (11, 42, "2024-09-02", "paid", 1500),  # пользователя 42 нет
            (12, 3, "2024-09-10", "delivered", 65000),
        ],
    ),
    "order_items": (
        ("order_id", "product_id", "quantity", "price"),
        [
            (1, 1, 1, 65000), (1, 2, 1, 1500),
            (2, 7, 1, 1200),
            (3, 5, 1, 7500),
            (4, 4, 1, 18000), (4, 3, 1, 3200),
            (5, 6, 1, 2500),
            (6, 10, 1, 5600),
            (7, 7, 2, 1200), (7, 8, 1, 900),
            (8, 9, 1, 4200),
            (9, 2, 4, 1500),
            (10, 5, 1, 7500), (10, 8, 3, 900),
            (11, 2, 1, 1500),
            (12, 1, 1, 65000),
        ],
    ),
}

MAX_SQL_SIZE = 20_000
MAX_ROWS = 500
MAX_STATEMENTS = 20
TIME_LIMIT = 2.0
# Только справочные PRAGMA: посмотреть столбцы, ключи и индексы
SAFE_PRAGMAS = {"table_info", "table_xinfo", "table_list", "foreign_key_list", "index_list", "index_info"}


class SqlError(Exception):
    """Ошибка в запросе ученика — текст показывается на странице."""


@dataclass(frozen=True)
class SqlTask:
    id: str
    title: str
    text: str
    solution: str
    hint: str
    # Порядок строк важен: задание требует сортировку
    ordered: bool = False
    # Для заданий на изменение данных: запросы, которыми сравнивается состояние базы после запроса
    check: tuple[str, ...] = ()


def task(id, title, text, solution, hint, ordered=False, check=()):
    return SqlTask(id, title, text, solution, hint, ordered, tuple(check))


def _authorize(action, arg1, arg2, db_name, trigger):
    if action in (sqlite3.SQLITE_ATTACH, sqlite3.SQLITE_DETACH):
        return sqlite3.SQLITE_DENY
    if action == sqlite3.SQLITE_PRAGMA and arg1 not in SAFE_PRAGMAS:
        return sqlite3.SQLITE_DENY
    if action == sqlite3.SQLITE_FUNCTION and arg2 == "load_extension":
        return sqlite3.SQLITE_DENY
    return sqlite3.SQLITE_OK


def database() -> sqlite3.Connection:
    """Свежая база магазина в памяти. Транзакциями управляет сам запрос (BEGIN / COMMIT / ROLLBACK)."""
    db = sqlite3.connect(":memory:", isolation_level=None)
    db.executescript(SCHEMA)
    db.execute("BEGIN")
    for table, (columns, rows) in DATA.items():
        db.executemany(f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({', '.join('?' * len(columns))})", rows)
    db.execute("COMMIT")
    db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 1_000_000)
    db.set_authorizer(_authorize)
    return db


def statements(sql: str) -> list[str]:
    """Делит текст на отдельные запросы. Точка с запятой внутри строк и комментариев не считается концом."""
    out, buf = [], ""
    for part in sql.split(";"):
        buf += part + ";"
        if sqlite3.complete_statement(buf):
            out.append(buf)
            buf = ""
    out.append(buf[:-1])  # хвост без «;» (или недописанный запрос — пусть SQLite сам скажет, что не так)
    # Пустые куски и одни комментарии выполнять незачем
    return [s for s in out if _has_code(s)]


def _has_code(sql: str) -> bool:
    lines = (line.split("--")[0] for line in sql.splitlines())
    return bool("".join(lines).replace(";", "").strip())


def _cell(value):
    return value.hex() if isinstance(value, bytes) else value


def execute(db: sqlite3.Connection, sql: str) -> dict:
    """Выполняет запросы по очереди: результат последнего SELECT и сколько строк изменено."""
    parts = statements(sql)
    if not parts:
        raise SqlError("Пустой запрос — напиши SQL и нажми «Выполнить»")
    if len(parts) > MAX_STATEMENTS:
        raise SqlError(f"Слишком много запросов за раз: {len(parts)}, можно до {MAX_STATEMENTS}")
    deadline = time.monotonic() + TIME_LIMIT
    db.set_progress_handler(lambda: time.monotonic() > deadline, 10_000)
    result, changed = None, 0
    for number, part in enumerate(parts, 1):
        try:
            cur = db.execute(part)
            if cur.description:
                rows = cur.fetchmany(MAX_ROWS + 1)
                result = {"columns": [d[0] for d in cur.description],
                          "rows": [[_cell(v) for v in row] for row in rows[:MAX_ROWS]],
                          "truncated": len(rows) > MAX_ROWS}
            elif cur.rowcount > 0:
                changed += cur.rowcount
        except sqlite3.Error as e:
            raise SqlError(_explain(e, number if len(parts) > 1 else None)) from e
    return {"result": result, "changed": changed}


def _explain(error: sqlite3.Error, number: int | None) -> str:
    text = str(error)
    if text == "interrupted":
        text = f"запрос выполнялся дольше {TIME_LIMIT:g} с и был остановлен"
    elif text.startswith("not authorized") or text == "authorization denied":
        text = "эта команда в тренажёре недоступна"
    elif "syntax error" in text:
        text += " — проверь написание рядом с этим местом"
    elif text.startswith("no such column"):
        text += " — такого столбца нет (схема базы — справа)"
    elif text.startswith("no such table"):
        text += " — такой таблицы нет (схема базы — справа)"
    return f"Ошибка в запросе {number}: {text}" if number else f"Ошибка: {text}"


def run(sql: str) -> dict:
    db = database()
    try:
        return execute(db, sql)
    finally:
        db.close()


def _norm(value):
    # 1200 и 1200.0 — одно и то же значение, а AVG и деление дают дроби с хвостами
    if isinstance(value, (int, float)):
        return round(float(value), 6)
    return value


def _mismatch(expected: dict, actual: dict, ordered: bool) -> str | None:
    """Чем результат отличается от ожидаемого (None — ничем)."""
    want, got = len(expected["columns"]), len(actual["columns"])
    if want != got:
        extra = " Выведи только нужные столбцы, а не *." if got > want else ""
        return f"Столбцов: нужно {want}, у тебя {got}.{extra}"
    exp = [tuple(map(_norm, row)) for row in expected["rows"]]
    act = [tuple(map(_norm, row)) for row in actual["rows"]]
    if len(exp) != len(act):
        return f"Строк: нужно {len(exp)}, у тебя {len(act)}."
    if Counter(exp) != Counter(act):
        as_sets = lambda rows: Counter(tuple(sorted(map(repr, row))) for row in rows)
        if as_sets(exp) == as_sets(act):
            return "Значения верные, но столбцы стоят в другом порядке — выведи их так, как перечислено в задании."
        return "Число строк совпало, но значения в них другие."
    if ordered and exp != act:
        return "Строки те же, но порядок другой — проверь ORDER BY."
    return None


def check(item: SqlTask, sql: str) -> dict:
    """Проверка задания. actual — что получилось у ученика, expected — эталон (только при ошибке)."""
    reference, mine = database(), database()
    try:
        try:
            mine_out = execute(mine, sql)
        except SqlError as e:
            return {"ok": False, "error": str(e)}
        expected_out = execute(reference, item.solution)
        if not item.check:
            actual, expected = mine_out["result"], expected_out["result"]
            if actual is None:
                return {"ok": False, "message": "Запрос ничего не вывел — здесь нужен SELECT.",
                        "expected": expected}
            problem = _mismatch(expected, actual, item.ordered)
            return {"ok": not problem, "message": problem, "actual": actual, "expected": expected if problem else None}
        # Изменение данных: сравниваем таблицы после запроса
        if mine.in_transaction:
            return {"ok": False, "message": "Транзакция не завершена: после BEGIN нужен COMMIT, "
                                            "иначе при отключении от базы изменения пропадут."}
        for query in item.check:
            expected, actual = execute(reference, query)["result"], execute(mine, query)["result"]
            problem = _mismatch(expected, actual, ordered=False)
            if problem:
                table = query.split("FROM")[1].split()[0]
                return {"ok": False, "message": f"Таблица {table} после запроса не такая, как нужно. {problem}",
                        "actual": actual, "expected": expected, "table": table}
        return {"ok": True, "message": None, "actual": execute(mine, item.check[0])["result"],
                "table": item.check[0].split("FROM")[1].split()[0]}
    finally:
        reference.close()
        mine.close()


def schema() -> list[dict]:
    """Таблицы для панели «База»: столбцы с типами и ключами и исходные данные."""
    db = database()
    try:
        tables = []
        for name, (columns, rows) in DATA.items():
            info = db.execute(f"PRAGMA table_info({name})").fetchall()
            keys = {row[3]: (row[2], row[4]) for row in db.execute(f"PRAGMA foreign_key_list({name})")}
            tables.append({
                "name": name,
                "columns": [{"name": col[1], "type": col[2], "pk": bool(col[5]), "notnull": bool(col[3]),
                             "ref": f"{keys[col[1]][0]}.{keys[col[1]][1]}" if col[1] in keys else None}
                            for col in info],
                "rows": [list(row) for row in rows],
            })
        return tables
    finally:
        db.close()


BASIC = (
    task("select-all", "Все пользователи",
         "Выведи все строки и все столбцы таблицы <code>users</code>.",
         "SELECT * FROM users;",
         "<code>*</code> после SELECT означает «все столбцы»."),
    task("columns", "Только нужные столбцы",
         "Выведи имя и email всех пользователей — столбцы <code>name</code> и <code>email</code>, в этом порядке.",
         "SELECT name, email FROM users;",
         "Столбцы перечисляются через запятую: <code>SELECT a, b FROM …</code>"),
    task("where-city", "Фильтр по городу",
         "Все пользователи из Москвы (все столбцы).",
         "SELECT * FROM users WHERE city = 'Москва';",
         "Условие на строки — в WHERE. Строковые значения пишутся в одинарных кавычках: <code>'Москва'</code>."),
    task("where-age", "Старше 30",
         "Пользователи старше 30 лет: <code>name</code> и <code>age</code>. Ровно 30 — уже не «старше».",
         "SELECT name, age FROM users WHERE age > 30;",
         "«Старше 30» — строгое сравнение <code>&gt;</code>. У кого возраст NULL, в выборку не попадёт: сравнение с NULL не истинно."),
    task("like", "Почта на gmail",
         "Пользователи с почтой на <code>gmail.com</code>: <code>name</code> и <code>email</code>.",
         "SELECT name, email FROM users WHERE email LIKE '%@gmail.com';",
         "Шаблон — через LIKE: <code>%</code> — любые символы, <code>_</code> — ровно один."),
    task("is-null", "Телефон не указан",
         "Пользователи, у которых в <code>phone</code> записан NULL: <code>id</code> и <code>name</code>.",
         "SELECT id, name FROM users WHERE phone IS NULL;",
         "<code>phone = NULL</code> не сработает никогда: сравнение с NULL даёт «неизвестно». Нужен <code>IS NULL</code>."),
    task("in-between", "Несколько условий",
         "Заказы в статусе <code>paid</code> или <code>shipped</code> на сумму от 2 000 до 10 000 включительно: "
         "<code>id</code>, <code>status</code>, <code>amount</code>.",
         "SELECT id, status, amount FROM orders WHERE status IN ('paid', 'shipped') AND amount BETWEEN 2000 AND 10000;",
         "Список значений — <code>IN ('a', 'b')</code>, диапазон с границами — <code>BETWEEN 2000 AND 10000</code>, "
         "условия соединяются через AND."),
    task("order-limit", "Три самых дорогих товара",
         "Три самых дорогих товара: <code>name</code> и <code>price</code>, от дорогого к дешёвому.",
         "SELECT name, price FROM products ORDER BY price DESC LIMIT 3;",
         "ORDER BY по умолчанию сортирует по возрастанию — для убывания нужен DESC. Ограничить число строк — LIMIT.",
         ordered=True),
    task("count", "Сколько заказов",
         "Сколько всего заказов в таблице <code>orders</code>? Нужно одно число.",
         "SELECT COUNT(*) FROM orders;",
         "<code>COUNT(*)</code> считает строки."),
    task("sum", "Сумма заказов пользователя",
         "Общая сумма (<code>amount</code>) всех заказов пользователя с <code>id</code> 1. Одно число.",
         "SELECT SUM(amount) FROM orders WHERE user_id = 1;",
         "SUM складывает значения столбца у строк, прошедших WHERE."),
    task("distinct", "Города без повторов",
         "Список городов, где живут пользователи, — каждый город по одному разу.",
         "SELECT DISTINCT city FROM users;",
         "Повторы убирает <code>SELECT DISTINCT</code>."),
    task("group-by", "Заказы по статусам",
         "Сколько заказов в каждом статусе: <code>status</code> и количество.",
         "SELECT status, COUNT(*) FROM orders GROUP BY status;",
         "GROUP BY собирает строки с одинаковым значением в группу, а COUNT(*) считает строки в каждой."),
    task("having", "Дубли email",
         "Найди email, которые встречаются у нескольких пользователей: <code>email</code> и сколько раз он встречается.",
         "SELECT email, COUNT(*) FROM users GROUP BY email HAVING COUNT(*) > 1;",
         "Условие на агрегат пишется в HAVING — WHERE срабатывает раньше группировки и про COUNT ещё не знает."),
    task("inner-join", "Заказы с именами покупателей",
         "Для каждого заказа: номер (<code>orders.id</code>), имя покупателя и сумма заказа. "
         "Заказы, покупателя которых нет в <code>users</code>, не нужны.",
         "SELECT o.id, u.name, o.amount FROM orders o JOIN users u ON u.id = o.user_id;",
         "INNER JOIN оставляет только строки, у которых нашлась пара: <code>FROM orders o JOIN users u ON u.id = o.user_id</code>."),
    task("left-join", "Пользователи без заказов",
         "Пользователи, у которых нет ни одного заказа: <code>id</code> и <code>name</code>.",
         "SELECT u.id, u.name FROM users u LEFT JOIN orders o ON o.user_id = u.id WHERE o.id IS NULL;",
         "LEFT JOIN оставит всех пользователей, а у тех, кому пары не нашлось, столбцы заказа будут NULL."),
    task("update", "Книги подорожали",
         "Увеличь цену всех товаров категории <code>Книги</code> на 100. Остальные товары не трогай.",
         "UPDATE products SET price = price + 100 WHERE category = 'Книги';",
         "Сначала выполни SELECT с тем же WHERE и убедись, что затронешь только книги. Без WHERE UPDATE изменит всю таблицу.",
         check=["SELECT * FROM products ORDER BY id"]),
    task("delete", "Убрать зависшие заказы",
         "Удали заказы в статусе <code>new</code>, созданные раньше 1 июля 2024 года. Остальные заказы должны остаться.",
         "DELETE FROM orders WHERE status = 'new' AND created_at < '2024-07-01';",
         "Даты хранятся строками вида <code>2024-06-30</code> — их можно сравнивать как строки: "
         "<code>created_at &lt; '2024-07-01'</code>.",
         check=["SELECT * FROM orders ORDER BY id"]),
)

ADVANCED = (
    task("count-per-user", "Заказы у каждого",
         "Для каждого пользователя: <code>name</code> и количество его заказов. Пользователи без заказов тоже нужны — с нулём.",
         "SELECT u.name, COUNT(o.id) FROM users u LEFT JOIN orders o ON o.user_id = u.id GROUP BY u.id;",
         "LEFT JOIN + GROUP BY. <code>COUNT(*)</code> посчитает строку с NULL как заказ — считай <code>COUNT(o.id)</code>."),
    task("spent", "Лучшие покупатели",
         "Сколько каждый покупатель потратил на доставленные заказы (<code>status = 'delivered'</code>): "
         "<code>name</code> и сумма. Только те, у кого сумма больше 5 000, от большей суммы к меньшей.",
         "SELECT u.name, SUM(o.amount) AS total FROM orders o JOIN users u ON u.id = o.user_id "
         "WHERE o.status = 'delivered' GROUP BY u.id HAVING total > 5000 ORDER BY total DESC;",
         "WHERE отбирает заказы до группировки, HAVING — группы после, ORDER BY … DESC сортирует итог.",
         ordered=True),
    task("above-avg", "Дороже среднего",
         "Заказы, сумма которых больше средней суммы заказа: <code>id</code> и <code>amount</code>.",
         "SELECT id, amount FROM orders WHERE amount > (SELECT AVG(amount) FROM orders);",
         "Агрегат прямо в WHERE писать нельзя — среднее считается подзапросом: <code>(SELECT AVG(amount) FROM orders)</code>."),
    task("second-price", "Второй по цене",
         "Второй по дороговизне товар: <code>name</code> и <code>price</code>.",
         "SELECT name, price FROM products ORDER BY price DESC LIMIT 1 OFFSET 1;",
         "Отсортируй по убыванию цены и пропусти первую строку: <code>LIMIT 1 OFFSET 1</code>."),
    task("never-ordered", "Товары без продаж",
         "Товары, которые ни разу не заказывали: <code>id</code> и <code>name</code>.",
         "SELECT p.id, p.name FROM products p WHERE NOT EXISTS (SELECT 1 FROM order_items i WHERE i.product_id = p.id);",
         "<code>NOT EXISTS (SELECT 1 FROM order_items i WHERE i.product_id = p.id)</code> — или LEFT JOIN с проверкой на NULL."),
    task("best-sellers", "Самые продаваемые",
         "Топ-3 товара по количеству проданных штук (<code>quantity</code>) в заказах, кроме отменённых: "
         "<code>name</code> и количество, по убыванию.",
         "SELECT p.name, SUM(i.quantity) AS sold FROM order_items i JOIN orders o ON o.id = i.order_id "
         "JOIN products p ON p.id = i.product_id WHERE o.status <> 'cancelled' GROUP BY p.id ORDER BY sold DESC LIMIT 3;",
         "Соедини три таблицы: позиции → заказы (для статуса) → товары (для названия). Дальше GROUP BY, SUM, ORDER BY, LIMIT.",
         ordered=True),
    task("orphans", "Заказы без покупателя",
         "Найди «битые» заказы: <code>user_id</code> ссылается на пользователя, которого нет в <code>users</code>. "
         "Выведи <code>id</code> и <code>user_id</code> заказа.",
         "SELECT o.id, o.user_id FROM orders o LEFT JOIN users u ON u.id = o.user_id WHERE u.id IS NULL;",
         "Такие записи появляются, когда внешний ключ не проверяется. Ищутся так же, как пользователи без заказов: "
         "LEFT JOIN и <code>u.id IS NULL</code>."),
    task("amount-mismatch", "Сумма не сходится",
         "Найди заказы, у которых <code>amount</code> не равен сумме позиций (<code>quantity × price</code> из "
         "<code>order_items</code>): <code>id</code>, <code>amount</code> и сумма позиций.",
         "SELECT o.id, o.amount, SUM(i.quantity * i.price) FROM orders o JOIN order_items i ON i.order_id = o.id "
         "GROUP BY o.id HAVING o.amount <> SUM(i.quantity * i.price);",
         "Посчитай <code>SUM(i.quantity * i.price)</code> по каждому заказу и сравни с amount в HAVING."),
    task("empty-phone", "Пустой телефон",
         "Пользователи с незаполненным телефоном — и с NULL, и с пустой строкой: <code>id</code> и <code>name</code>.",
         "SELECT id, name FROM users WHERE phone IS NULL OR phone = '';",
         "NULL и пустая строка <code>''</code> — разные значения, нужны оба условия. Короче: <code>COALESCE(phone, '') = ''</code>."),
    task("by-month", "Заказы по месяцам",
         "Количество заказов по месяцам: месяц в виде <code>2024-03</code> и количество, по возрастанию месяца.",
         "SELECT strftime('%Y-%m', created_at) AS month, COUNT(*) FROM orders GROUP BY month ORDER BY month;",
         "Месяц из даты: <code>strftime('%Y-%m', created_at)</code> или <code>substr(created_at, 1, 7)</code>. "
         "По нему и группируй.",
         ordered=True),
    task("category-revenue", "Выручка по категориям",
         "Выручка по категориям: <code>category</code> и сумма <code>quantity × price</code> по позициям заказов в статусах "
         "<code>paid</code>, <code>shipped</code> и <code>delivered</code>. От большей выручки к меньшей.",
         "SELECT p.category, SUM(i.quantity * i.price) AS revenue FROM order_items i "
         "JOIN orders o ON o.id = i.order_id JOIN products p ON p.id = i.product_id "
         "WHERE o.status IN ('paid', 'shipped', 'delivered') GROUP BY p.category ORDER BY revenue DESC;",
         "Позиции → заказы (статус) → товары (категория), затем GROUP BY category и сортировка по сумме.",
         ordered=True),
    task("price-class", "Ценовая категория",
         "Для каждого товара: <code>name</code> и метка <code>дорогой</code>, если цена от 10 000, иначе <code>доступный</code>.",
         "SELECT name, CASE WHEN price >= 10000 THEN 'дорогой' ELSE 'доступный' END FROM products;",
         "Условное значение — <code>CASE WHEN условие THEN 'да' ELSE 'нет' END</code>."),
    task("delete-cascade", "Удалить вместе с позициями",
         "Удали отменённые заказы (<code>status = 'cancelled'</code>) вместе с их позициями в <code>order_items</code>. "
         "Внешние ключи здесь не проверяются — позиции сами не удалятся и останутся «висящими».",
         "DELETE FROM order_items WHERE order_id IN (SELECT id FROM orders WHERE status = 'cancelled');\n"
         "DELETE FROM orders WHERE status = 'cancelled';",
         "Два запроса через «;». Сначала позиции — по подзапросу <code>order_id IN (SELECT id FROM orders WHERE …)</code>, "
         "потом сами заказы: если удалить заказы первыми, уже не узнать, чьи позиции убирать.",
         check=["SELECT * FROM orders ORDER BY id", "SELECT * FROM order_items ORDER BY order_id, product_id"]),
    task("new-order", "Оформить заказ",
         "Оформи заказ № 13: пользователь 4 покупает 2 мыши (товар 2) по текущей цене. Добавь строку в <code>orders</code> "
         "(статус <code>new</code>, дата <code>2024-10-01</code>, <code>amount</code> — стоимость заказа), позицию в "
         "<code>order_items</code> и уменьши остаток мыши (<code>stock</code>) на 2. Лучше в транзакции: BEGIN … COMMIT.",
         "BEGIN;\n"
         "INSERT INTO orders (id, user_id, created_at, status, amount) VALUES (13, 4, '2024-10-01', 'new', 3000);\n"
         "INSERT INTO order_items (order_id, product_id, quantity, price) VALUES (13, 2, 2, 1500);\n"
         "UPDATE products SET stock = stock - 2 WHERE id = 2;\n"
         "COMMIT;",
         "<code>INSERT INTO orders (id, user_id, …) VALUES (13, 4, …)</code>, такой же INSERT в order_items и "
         "<code>UPDATE products SET stock = stock - 2 WHERE id = 2</code>. Мышь стоит 1 500, значит amount = 3 000.",
         check=["SELECT * FROM orders ORDER BY id", "SELECT * FROM order_items ORDER BY order_id, product_id",
                "SELECT * FROM products ORDER BY id"]),
)

TASKS = {"sql": BASIC, "sql-advanced": ADVANCED}
