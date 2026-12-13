"""Практикум «Python для автотестов»: функции-помощники, которые пишут в каждом тестовом проекте.

Ученик пишет функцию в редакторе, сервер запускает её в отдельном процессе (python -I, таймаут)
на примерах из задания и на скрытых случаях — они ловят решения, подогнанные под примеры.
Код ученика выполняется так же, как тесты из редактора миссий: только с этого компьютера
(см. runner_forbidden в app.py).

Случай проверки — пара строк (вызов, ожидаемое значение), обе вычисляются через eval в пространстве
имён решения. Ожидание "!raises ИмяИсключения" значит, что вызов должен бросить это исключение.
setup — наш код, выполняется после решения: вспомогательные функции для случаев проверки.
"""

import json
import subprocess
import sys
import tempfile

from code_lab import CodeTask

TIME_LIMIT = 3.0

WORKER = r"""
import contextlib, io, json, sys
# -I отключает PYTHONIOENCODING, а консоль Windows по умолчанию не в UTF-8
for stream in (sys.stdin, sys.stdout, sys.stderr):
    stream.reconfigure(encoding="utf-8")
job = json.loads(sys.stdin.read())

def done(**kw):
    sys.stdout = sys.__stdout__
    print(json.dumps(kw, ensure_ascii=False))
    sys.exit()

def short(value):
    text = repr(value)
    return text if len(text) <= 300 else text[:300] + "…"

ns = {"__name__": "solution"}
sink = io.StringIO()
try:
    with contextlib.redirect_stdout(sink):
        exec(compile(job["code"], "solution.py", "exec"), ns)
except SyntaxError as e:
    done(ok=False, error=f"Синтаксическая ошибка в строке {e.lineno}: {e.msg}")
except BaseException as e:
    done(ok=False, error=f"Код упал ещё до проверок: {type(e).__name__}: {e}")
if job["name"] not in ns:
    done(ok=False, error=f"Не нашёл {job['name']} — имя должно быть таким, как в задании.")
exec(job["setup"], ns)
for i, (call, expected) in enumerate(job["cases"]):
    raises = expected[len("!raises "):] if expected.startswith("!raises ") else None
    try:
        with contextlib.redirect_stdout(sink):
            got = eval(call, ns)
    except BaseException as e:
        if raises and type(e).__name__ == raises:
            continue
        done(ok=False, case=i, call=call, expected=f"исключение {raises}" if raises else short(eval(expected, ns)),
             actual=f"исключение {type(e).__name__}: {e}")
    if raises:
        done(ok=False, case=i, call=call, expected=f"исключение {raises}", actual=short(got))
    want = eval(expected, ns)
    if got != want or type(got) is not type(want) and not (isinstance(got, (int, float)) and isinstance(want, (int, float))):
        done(ok=False, case=i, call=call, expected=short(want), actual=short(got))
done(ok=True)
"""


def execute(code: str, name: str, setup: str, cases: list[tuple[str, str]]) -> dict:
    job = json.dumps({"code": code, "name": name, "setup": setup, "cases": cases})
    try:
        proc = subprocess.run([sys.executable, "-I", "-c", WORKER], input=job, capture_output=True, text=True,
                              encoding="utf-8", timeout=TIME_LIMIT, cwd=tempfile.gettempdir())
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": f"Код работает дольше {TIME_LIMIT:g} с — бесконечный цикл?"}
    lines = (proc.stdout or "").strip().splitlines()
    try:
        return json.loads(lines[-1])
    except (IndexError, json.JSONDecodeError):
        return {"ok": False, "error": "Процесс проверки завершился без результата: " + (proc.stderr or "").strip()[-500:]}


def check_python(task: CodeTask, code: str) -> dict:
    examples, hidden = task.data["examples"], task.data["hidden"]
    result = execute(code, task.data["name"], task.data.get("setup", ""), examples + hidden)
    if result["ok"]:
        return {"ok": True, "message": None}
    if "error" in result:
        return {"ok": False, "error": result["error"]}
    hidden_case = result["case"] >= len(examples)
    message = ("Примеры из задания проходят, но скрытая проверка нашла случай, где ответ другой."
               if hidden_case else "Пример из задания не проходит.")
    return {"ok": False, "message": message, "call": result["call"], "expected": result["expected"],
            "actual": result["actual"]}


def task(id, title, text, name, starter, solution, hint, examples, hidden, setup=""):
    """Пример в тексте задания строится из examples — ученик видит ровно то, что проверяется первым."""
    shown = "".join(f"<li><code>{call}</code> → <code>{expected.replace('!raises ', 'исключение ')}</code></li>"
                    for call, expected in examples)
    return CodeTask(id, title, f"{text}<p>Примеры:</p><ul class=\"code-examples\">{shown}</ul>", hint, solution,
                    check_python, starter=starter, data={"name": name, "examples": list(examples),
                                                         "hidden": list(hidden), "setup": setup})


# ---------- задания ----------

FLAKY_SETUP = '''
def flaky(fails, result="ok"):
    """Функция, которая первые fails вызовов падает с ConnectionError, а потом возвращает result."""
    state = {"calls": 0}
    def call():
        state["calls"] += 1
        if state["calls"] <= fails:
            raise ConnectionError(f"попытка {state['calls']}")
        return result
    call.state = state
    return call

def calls_made(fails, attempts):
    f = flaky(fails)
    try:
        retry(f, attempts=attempts)
    except ConnectionError:
        pass
    return f.state["calls"]
'''

TASKS = (
    task("parse-price", "Цена из текста страницы",
         "<p>На странице цена выглядит как <code>1 490 ₽</code>, а в API — число <code>1490</code>. Чтобы сравнить "
         "их, напиши <code>parse_price(text)</code>: вернуть цену целым числом.</p>",
         "parse_price",
         "def parse_price(text: str) -> int:\n    ...\n",
         'def parse_price(text: str) -> int:\n    return int("".join(ch for ch in text if ch.isdigit()))\n',
         "Оставь из строки только цифры: <code>ch.isdigit()</code> в генераторе и <code>\"\".join(...)</code>, "
         "потом <code>int()</code>. Пробел между разрядами бывает неразрывным — фильтр по цифрам с ним справится.",
         [('parse_price("1 490 ₽")', "1490"), ('parse_price("590 ₽")', "590")],
         [('parse_price("1\\u00a0234\\u00a0567 ₽")', "1234567"), ('parse_price("0 ₽")', "0"),
          ('parse_price("24 990 ₽")', "24990")]),
    task("normalize-phone", "Телефон к одному формату",
         "<p>Пользователь вводит телефон как угодно, а сервер хранит <code>+7XXXXXXXXXX</code>. Напиши "
         "<code>normalize_phone(raw)</code>: убрать всё, кроме цифр, первая <code>8</code> или <code>7</code> "
         "превращается в <code>+7</code>.</p>",
         "normalize_phone",
         "def normalize_phone(raw: str) -> str:\n    ...\n",
         'def normalize_phone(raw: str) -> str:\n    digits = "".join(ch for ch in raw if ch.isdigit())\n'
         '    return "+7" + digits[1:]\n',
         "Сначала собери только цифры. Номер из 11 цифр начинается с 7 или 8 — отрежь первую цифру срезом "
         "<code>digits[1:]</code> и приклей <code>\"+7\"</code>.",
         [('normalize_phone("+7 (999) 123-45-67")', '"+79991234567"'), ('normalize_phone("8 999 123 45 67")', '"+79991234567"')],
         [('normalize_phone("79991234567")', '"+79991234567"'), ('normalize_phone("+7-912-000-00-01")', '"+79120000001"')]),
    task("pick", "Только нужные поля ответа",
         "<p>Ответ API содержит много полей, а тест сравнивает несколько. Напиши <code>pick(data, keys)</code>: "
         "словарь только с ключами из <code>keys</code>; ключа нет в <code>data</code> — его нет и в результате.</p>",
         "pick",
         "def pick(data: dict, keys: list) -> dict:\n    ...\n",
         "def pick(data: dict, keys: list) -> dict:\n    return {key: data[key] for key in keys if key in data}\n",
         "Генератор словаря: <code>{key: data[key] for key in keys if key in data}</code>.",
         [('pick({"id": 1, "name": "Мышь", "price": 990}, ["id", "price"])', '{"id": 1, "price": 990}')],
         [('pick({"id": 1}, ["id", "name"])', '{"id": 1}'), ('pick({}, ["id"])', "{}"),
          ('pick({"a": None, "b": 2}, ["a"])', '{"a": None}')]),
    task("index-by-id", "Список в словарь по id",
         "<p>Чтобы быстро найти товар из ответа API по id, список удобно превратить в словарь. Напиши "
         "<code>index_by_id(items)</code>: <code>{id: элемент}</code>.</p>",
         "index_by_id",
         "def index_by_id(items: list[dict]) -> dict:\n    ...\n",
         'def index_by_id(items: list[dict]) -> dict:\n    return {item["id"]: item for item in items}\n',
         "<code>{item[\"id\"]: item for item in items}</code>.",
         [('index_by_id([{"id": 3, "name": "A"}, {"id": 7, "name": "B"}])',
           '{3: {"id": 3, "name": "A"}, 7: {"id": 7, "name": "B"}}')],
         [("index_by_id([])", "{}"), ('index_by_id([{"id": "x"}])', '{"x": {"id": "x"}}')]),
    task("duplicates", "Повторы в списке",
         "<p>Проверка «id в выдаче не повторяются» начинается с поиска повторов. Напиши "
         "<code>duplicates(values)</code>: отсортированный список значений, которые встречаются больше одного раза "
         "(каждое — один раз).</p>",
         "duplicates",
         "def duplicates(values: list) -> list:\n    ...\n",
         "from collections import Counter\n\n\ndef duplicates(values: list) -> list:\n"
         "    return sorted(value for value, count in Counter(values).items() if count > 1)\n",
         "<code>collections.Counter(values)</code> считает, сколько раз встретилось каждое значение. "
         "Оставь те, у которых счётчик больше 1, и отсортируй.",
         [("duplicates([1, 2, 2, 3, 3, 3])", "[2, 3]"), ("duplicates([5, 6])", "[]")],
         [('duplicates(["b", "a", "b", "a", "c"])', '["a", "b"]'), ("duplicates([])", "[]"),
          ("duplicates([4, 4, 4, 4])", "[4]")]),
    task("missing-fields", "Обязательные поля",
         "<p>Простейшая проверка схемы: какие обязательные поля отсутствуют в ответе или равны <code>None</code>. "
         "Напиши <code>missing_fields(obj, required)</code> — список таких полей в порядке <code>required</code>.</p>",
         "missing_fields",
         "def missing_fields(obj: dict, required: list[str]) -> list[str]:\n    ...\n",
         "def missing_fields(obj: dict, required: list[str]) -> list[str]:\n"
         "    return [name for name in required if obj.get(name) is None]\n",
         "<code>obj.get(name)</code> вернёт <code>None</code> и для отсутствующего ключа, и для ключа со значением "
         "None. Только сравнивай через <code>is None</code>: 0 и пустая строка — это значения.",
         [('missing_fields({"id": 1, "name": None}, ["id", "name", "price"])', '["name", "price"]')],
         [('missing_fields({"id": 0, "name": ""}, ["id", "name"])', "[]"), ("missing_fields({}, [])", "[]"),
          ('missing_fields({"price": 10}, ["price", "id"])', '["id"]')]),
    task("diff", "Чем ответ отличается от ожидания",
         "<p>Когда сравнение двух словарей падает, полезно увидеть только различия. Напиши "
         "<code>diff(expected, actual)</code>: <code>{ключ: (ожидалось, получено)}</code> для ключей, где значения "
         "разные. Ключа нет в одном из словарей — вместо значения <code>None</code>.</p>",
         "diff",
         "def diff(expected: dict, actual: dict) -> dict:\n    ...\n",
         "def diff(expected: dict, actual: dict) -> dict:\n    keys = expected.keys() | actual.keys()\n"
         "    return {key: (expected.get(key), actual.get(key)) for key in keys\n"
         "            if expected.get(key) != actual.get(key)}\n",
         "Объединение ключей — <code>expected.keys() | actual.keys()</code>; для каждого сравни "
         "<code>.get(key)</code> обоих словарей.",
         [('diff({"price": 100, "name": "A"}, {"price": 90, "name": "A"})', '{"price": (100, 90)}')],
         [('diff({"a": 1}, {"b": 2})', '{"a": (1, None), "b": (None, 2)}'), ('diff({"a": 1}, {"a": 1})', "{}"),
          ('diff({}, {})', "{}")]),
    task("is-sorted", "Отсортировано ли",
         "<p>Тест сортировки каталога сравнивает цены на странице с отсортированными. Напиши "
         "<code>is_sorted(values, desc=False)</code>: <code>True</code>, если список упорядочен по возрастанию "
         "(или по убыванию при <code>desc=True</code>). Равные соседи порядок не нарушают.</p>",
         "is_sorted",
         "def is_sorted(values: list, desc: bool = False) -> bool:\n    ...\n",
         "def is_sorted(values: list, desc: bool = False) -> bool:\n"
         "    return values == sorted(values, reverse=desc)\n",
         "Самый короткий вариант — сравнить список с <code>sorted(values, reverse=desc)</code>.",
         [("is_sorted([1, 2, 2, 5])", "True"), ("is_sorted([3, 1, 2])", "False"), ("is_sorted([9, 5, 5], desc=True)", "True")],
         [("is_sorted([])", "True"), ("is_sorted([1])", "True"), ("is_sorted([1, 2], desc=True)", "False"),
          ("is_sorted([2, 1])", "False")]),
    task("pages-count", "Сколько страниц",
         "<p>Тест пагинации должен знать, сколько страниц ждать. Напиши <code>pages_count(total, limit)</code>: "
         "число страниц по <code>limit</code> элементов. При <code>limit &lt; 1</code> — "
         "<code>ValueError</code>.</p>",
         "pages_count",
         "def pages_count(total: int, limit: int) -> int:\n    ...\n",
         "def pages_count(total: int, limit: int) -> int:\n    if limit < 1:\n"
         '        raise ValueError("limit должен быть больше 0")\n    return (total + limit - 1) // limit\n',
         "Деление с округлением вверх без float: <code>(total + limit - 1) // limit</code> "
         "(или <code>math.ceil</code>). Исключение — <code>raise ValueError(...)</code>.",
         [("pages_count(23, 10)", "3"), ("pages_count(20, 10)", "2"), ("pages_count(10, 0)", "!raises ValueError")],
         [("pages_count(0, 10)", "0"), ("pages_count(1, 50)", "1"), ("pages_count(5, -1)", "!raises ValueError"),
          ("pages_count(101, 50)", "3")]),
    task("flatten", "Вложенный JSON в плоский",
         "<p>Плоский словарь удобно сравнивать и печатать в отчёте. Напиши <code>flatten(data)</code>: вложенные "
         "словари превращаются в ключи через точку; списки и остальные значения остаются как есть.</p>",
         "flatten",
         "def flatten(data: dict) -> dict:\n    ...\n",
         'def flatten(data: dict, prefix: str = "") -> dict:\n    flat = {}\n    for key, value in data.items():\n'
         '        name = f"{prefix}{key}"\n        if isinstance(value, dict) and value:\n'
         '            flat.update(flatten(value, name + "."))\n        else:\n            flat[name] = value\n'
         "    return flat\n",
         "Рекурсия: для значения-словаря вызови <code>flatten</code> ещё раз с префиксом <code>\"ключ.\"</code>, "
         "остальное клади как есть. Префикс удобно передавать вторым параметром со значением по умолчанию.",
         [('flatten({"id": 1, "user": {"name": "Анна", "address": {"city": "Москва"}}})',
           '{"id": 1, "user.name": "Анна", "user.address.city": "Москва"}')],
         [('flatten({"tags": ["a", "b"], "meta": {"ok": True}})', '{"tags": ["a", "b"], "meta.ok": True}'),
          ("flatten({})", "{}"), ('flatten({"a": {"b": {"c": {"d": 0}}}})', '{"a.b.c.d": 0}')]),
    task("count-levels", "Сводка по логу",
         "<p>После прогона хочется знать, сколько в логе ошибок. Строка лога: "
         "<code>2024-05-14 10:02:15 ERROR db timeout</code> — уровень третьим словом. Напиши "
         "<code>count_levels(lines)</code>: словарь «уровень → сколько раз».</p>",
         "count_levels",
         "def count_levels(lines: list[str]) -> dict:\n    ...\n",
         "from collections import Counter\n\n\ndef count_levels(lines: list[str]) -> dict:\n"
         "    return dict(Counter(line.split()[2] for line in lines if line.strip()))\n",
         "<code>line.split()</code> режет строку по пробелам, уровень — элемент с индексом 2. Посчитать — "
         "<code>Counter</code>, а результат превратить в обычный <code>dict</code>. Пустые строки пропусти.",
         [('count_levels(["2024-05-14 10:02:11 INFO login ok", "2024-05-14 10:02:15 ERROR db timeout", '
           '"2024-05-14 10:03:40 INFO order created"])', '{"INFO": 2, "ERROR": 1}')],
         [("count_levels([])", "{}"), ('count_levels(["2024-05-14 10:00:00 WARN  slow", "", '
                                       '"2024-05-14 10:00:01 WARN retry"])', '{"WARN": 2}')]),
    task("user-dataclass", "Тестовые данные классом",
         "<p>Тестовые данные удобно описывать dataclass: значения по умолчанию, нужное переопределяется в тесте. "
         "Опиши <code>User</code>: поля <code>email</code>, <code>role</code> (по умолчанию <code>\"customer\"</code>), "
         "<code>active</code> (по умолчанию <code>True</code>) и метод <code>payload()</code> — словарь для API "
         "из <code>email</code> и <code>role</code>.</p>",
         "User",
         "from dataclasses import dataclass\n\n\n@dataclass\nclass User:\n    ...\n",
         'from dataclasses import dataclass\n\n\n@dataclass\nclass User:\n    email: str\n    role: str = "customer"\n'
         '    active: bool = True\n\n    def payload(self) -> dict:\n        return {"email": self.email, "role": self.role}\n',
         "Поля dataclass объявляются аннотациями: <code>role: str = \"customer\"</code>. Сравнение и "
         "<code>__init__</code> dataclass сделает сам, метод — обычный <code>def payload(self)</code>.",
         [('User("a@test.ru").payload()', '{"email": "a@test.ru", "role": "customer"}'),
          ('User("b@test.ru", role="admin").role', '"admin"')],
         [('User("a@test.ru").active', "True"), ('User("a@test.ru", active=False).active', "False"),
          ('User("a@test.ru") == User("a@test.ru")', "True"), ('User("x@y.z", "admin").payload()["role"]', '"admin"')]),
    task("retry", "Повтор нестабильного шага",
         "<p>Подготовка данных через API иногда падает на сетевой ошибке. Напиши <code>retry(func, attempts=3)</code>: "
         "вызывать <code>func()</code>, пока не получится, но не больше <code>attempts</code> раз; вернуть результат "
         "первого успешного вызова, а если все попытки упали — пробросить последнее исключение.</p>"
         "<p>В проверках есть <code>flaky(n)</code> — функция, которая первые <code>n</code> вызовов падает с "
         "<code>ConnectionError</code>.</p>",
         "retry",
         "def retry(func, attempts: int = 3):\n    ...\n",
         "def retry(func, attempts: int = 3):\n    for attempt in range(1, attempts + 1):\n        try:\n"
         "            return func()\n        except Exception:\n            if attempt == attempts:\n"
         "                raise\n",
         "Цикл <code>for attempt in range(attempts)</code> с <code>try: return func()</code>. В <code>except</code> "
         "на последней попытке — голый <code>raise</code>: он пробрасывает текущее исключение. В тестах ретраи — "
         "для подготовки данных, а не чтобы прятать баги в проверках.",
         [("retry(flaky(2))", '"ok"'), ("retry(flaky(3))", "!raises ConnectionError")],
         [("retry(flaky(0), attempts=1)", '"ok"'), ("calls_made(10, 3)", "3"), ("calls_made(4, 5)", "5"),
          ("calls_made(0, 3)", "1"), ("retry(flaky(1, result=42), attempts=2)", "42")],
         setup=FLAKY_SETUP),
    task("unique-name", "Уникальные данные",
         "<p>Чтобы параллельные тесты не мешали друг другу, данные получают уникальные имена. Напиши "
         "<code>unique_name(prefix)</code>: строка <code>префикс-xxxxxxxx</code>, где x — 8 случайных "
         "шестнадцатеричных символов; каждый вызов — новое имя.</p>",
         "unique_name",
         "def unique_name(prefix: str) -> str:\n    ...\n",
         'import uuid\n\n\ndef unique_name(prefix: str) -> str:\n    return f"{prefix}-{uuid.uuid4().hex[:8]}"\n',
         "<code>uuid.uuid4().hex</code> — 32 шестнадцатеричных символа, возьми первые 8 срезом.",
         [('bool(re.fullmatch(r"autotest-[0-9a-f]{8}", unique_name("autotest")))', "True")],
         [('unique_name("x") != unique_name("x")', "True"), ('len({unique_name("u") for _ in range(50)})', "50"),
          ('bool(re.fullmatch(r"order-[0-9a-f]{8}", unique_name("order")))', "True")],
         setup="import re\n"),
)
