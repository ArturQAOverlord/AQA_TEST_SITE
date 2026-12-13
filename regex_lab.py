"""Регекс-тренажёр трека Manual QA: задания на регулярные выражения и проверка паттернов.

Паттерн ученика выполняется модулем re (синтаксис Python — для базовых конструкций он такой же, как
в JavaScript, Postman, IDE и grep -E) в отдельном процессе с ограничением по времени: у re нет
таймаута, а паттерн с катастрофическим бэктрекингом вроде (a+)+$ способен повесить сервер.
Эталонные решения — наши, они выполняются прямо здесь.

Виды заданий:
  match   — валидация: строки из good должны подойти, из bad — нет. «Подошла» значит re.search
            нашёл совпадение (как JS test() или проверка в Postman), поэтому строку целиком
            проверяют только якоря ^ и $;
  find    — найти в тексте все совпадения (сравнивается список целых совпадений по порядку);
  replace — замена re.sub: паттерн и строка замены, сравнивается получившийся текст.

У каждого задания есть скрытая проверка — строки или текст, которых ученик не видит. Она ловит
паттерны, подогнанные под видимые примеры: ^(42|4500)$ вместо ^\\d+$.
"""

import json
import re
import subprocess
import sys
from dataclasses import dataclass

MAX_PATTERN_SIZE = 1_000
TIME_LIMIT = 2.0
MAX_MATCHES = 500


class RegexError(Exception):
    """Ошибка в паттерне ученика — текст показывается на странице."""


@dataclass(frozen=True)
class RegexTask:
    id: str
    title: str
    text: str
    hint: str
    kind: str
    solution: str
    # replace: эталонная строка замены
    replacement: str = ""
    # match: что должно подойти и что не должно — видимое и скрытое
    good: tuple[str, ...] = ()
    bad: tuple[str, ...] = ()
    hidden_good: tuple[str, ...] = ()
    hidden_bad: tuple[str, ...] = ()
    # find и replace: текст задания и скрытый текст
    sample: str = ""
    hidden_sample: str = ""


def match(id, title, text, solution, hint, good, bad, hidden_good=(), hidden_bad=()):
    return RegexTask(id, title, text, hint, "match", solution, good=tuple(good), bad=tuple(bad),
                     hidden_good=tuple(hidden_good), hidden_bad=tuple(hidden_bad))


def find(id, title, text, solution, hint, sample, hidden_sample=""):
    return RegexTask(id, title, text, hint, "find", solution, sample=sample, hidden_sample=hidden_sample)


def replace(id, title, text, solution, replacement, hint, sample, hidden_sample=""):
    return RegexTask(id, title, text, hint, "replace", solution, replacement, sample=sample,
                     hidden_sample=hidden_sample)


# Выполняется в отдельном процессе: на входе JSON {pattern, repl, texts}, на выходе — совпадения
# в каждом тексте (позиции и группы) и, если есть строка замены, результат re.sub
WORKER = r"""
import json, re, sys
job = json.loads(sys.stdin.read())

def fail(e, in_repl):
    print(json.dumps({"ok": False, "msg": e.msg, "pos": e.pos, "in_repl": in_repl}))
    sys.exit()

try:
    rx = re.compile(job["pattern"])
except re.error as e:
    fail(e, False)
out = []
for text in job["texts"]:
    spans = []
    for m in rx.finditer(text):
        spans.append([m.start(), m.end()])
        if len(spans) >= job["limit"]:
            break
    item = {"spans": spans}
    if job["repl"] is not None:
        try:
            item["replaced"] = rx.sub(job["repl"], text)
        except re.error as e:
            fail(e, True)
    out.append(item)
print(json.dumps({"ok": True, "results": out}))
"""

# Частые сообщения re — по-русски и с подсказкой, что поправить
MESSAGES = {
    "nothing to repeat": "квантификатору (*, +, ?, {n}) нечего повторять — перед ним нет символа или группы. "
                         "Чтобы найти сам символ * или +, экранируй его: \\* \\+",
    "multiple repeat": "два квантификатора подряд — например, ** или +*. Если нужен символ, экранируй его",
    "missing ), unterminated subpattern": "открыта скобка ( без закрывающей )",
    "unbalanced parenthesis": "лишняя закрывающая скобка ) — или экранируй её: \\)",
    "unterminated character set": "открыта квадратная скобка [ без закрывающей ]",
    "look-behind requires fixed-width pattern": "внутри (?<=…) и (?<!…) в Python нельзя использовать * + и {n,m} — "
                                                "длина должна быть фиксированной",
}


def _explain(msg: str, pos: int | None, in_repl: bool) -> str:
    where = "в строке замены" if in_repl else "в паттерне"
    text = MESSAGES.get(msg)
    if text is None:
        if msg.startswith("bad escape"):
            text = f"неизвестная последовательность {msg.removeprefix('bad escape').split()[0]} — " \
                   "лишний обратный слэш или опечатка"
        elif msg.startswith("invalid group reference") or msg.startswith("unknown group"):
            text = f"ссылка на группу, которой нет ({msg}) — номер в \\1, \\2… не больше числа скобок в паттерне"
        else:
            text = msg
    position = f" (позиция {pos + 1})" if pos is not None and not in_repl else ""
    return f"Ошибка {where}{position}: {text}"


def execute(pattern: str, texts: list[str], repl: str | None = None) -> list[dict]:
    """Выполняет паттерн ученика над текстами в отдельном процессе."""
    if not pattern:
        raise RegexError("Пустой паттерн — напиши регулярное выражение")
    if len(pattern) > MAX_PATTERN_SIZE or (repl and len(repl) > MAX_PATTERN_SIZE):
        raise RegexError(f"Слишком длинный паттерн — можно до {MAX_PATTERN_SIZE} символов")
    job = json.dumps({"pattern": pattern, "repl": repl, "texts": texts, "limit": MAX_MATCHES})
    try:
        proc = subprocess.run([sys.executable, "-I", "-S", "-c", WORKER], input=job, capture_output=True,
                              text=True, encoding="utf-8", timeout=TIME_LIMIT,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except subprocess.TimeoutExpired:
        raise RegexError(f"Паттерн выполнялся дольше {TIME_LIMIT:g} с и был остановлен. Похоже на катастрофический "
                         "бэктрекинг: вложенные квантификаторы вроде (a+)+ или (.*)* перебирают варианты "
                         "экспоненциально долго") from None
    if proc.returncode or not proc.stdout:
        raise RegexError("Паттерн не удалось выполнить — попробуй упростить его")
    out = json.loads(proc.stdout)
    if not out["ok"]:
        raise RegexError(_explain(out["msg"], out["pos"], out["in_repl"]))
    return out["results"]


def reference(task: RegexTask, texts: list[str]) -> list[dict]:
    rx = re.compile(task.solution)
    return [{"spans": [[m.start(), m.end()] for m in rx.finditer(t)],
             **({"replaced": rx.sub(task.replacement, t)} if task.kind == "replace" else {})} for t in texts]


def visible_texts(task: RegexTask) -> list[str]:
    return [*task.good, *task.bad] if task.kind == "match" else [task.sample]


def run(task: RegexTask, pattern: str, repl: str | None = None) -> list[dict]:
    """Совпадения на видимых данных задания — для подсветки, пока ученик пишет паттерн."""
    return execute(pattern, visible_texts(task), repl if task.kind == "replace" else None)


def _found(text: str, result: dict) -> list[str]:
    return [text[a:b] for a, b in result["spans"]]


def check(task: RegexTask, pattern: str, repl: str | None = None) -> dict:
    """Проверка задания: сначала на видимых данных, затем на скрытых."""
    if task.kind == "replace" and repl is None:
        repl = ""
    if task.kind == "match":
        return _check_match(task, pattern)
    try:
        texts = [task.sample, task.hidden_sample] if task.hidden_sample else [task.sample]
        mine = execute(pattern, texts, repl if task.kind == "replace" else None)
    except RegexError as e:
        return {"ok": False, "error": str(e)}
    want = reference(task, texts)
    for i, (text, got, exp) in enumerate(zip(texts, mine, want)):
        hidden = i > 0
        problem = _find_mismatch(text, got, exp) if task.kind == "find" else _replace_mismatch(got, exp)
        if problem:
            prefix = "На тексте задания всё верно, но скрытая проверка на другом тексте не прошла. " if hidden else ""
            verdict = {"ok": False, "message": prefix + problem}
            if task.kind == "find":
                verdict.update(actual=_found(text, got), expected=_found(text, exp))
            else:
                verdict.update(actual=got["replaced"], expected=exp["replaced"])
            if hidden:
                verdict["text"] = text
            return verdict
    return {"ok": True, "message": None}


def _find_mismatch(text: str, got: dict, exp: dict) -> str | None:
    actual, expected = _found(text, got), _found(text, exp)
    if actual == expected:
        return None
    if "" in actual and "" not in expected:
        return "Паттерн находит пустые совпадения — квантификаторы * и ? разрешают ноль символов, здесь, " \
               "скорее всего, нужен +."
    if len(actual) != len(expected):
        return f"Совпадений: нужно {len(expected)}, у тебя {len(actual)}."
    longer = sum(len(a) > len(e) for a, e in zip(actual, expected))
    if longer == len(actual):
        return "Совпадений столько, сколько нужно, но они длиннее — паттерн захватывает лишнее " \
               "(жадный квантификатор? нет границы слова?)."
    return "Совпадений столько, сколько нужно, но они другие."


def _replace_mismatch(got: dict, exp: dict) -> str | None:
    if got["replaced"] == exp["replaced"]:
        return None
    if len(got["spans"]) != len(exp["spans"]):
        return f"Паттерн нашёл {len(got['spans'])} мест(а) для замены, а нужно {len(exp['spans'])}."
    return "Места для замены найдены верно, но текст после замены другой — проверь строку замены и группы \\1, \\2…"


def _check_match(task: RegexTask, pattern: str) -> dict:
    cases = [(s, True, False) for s in task.good] + [(s, False, False) for s in task.bad] + \
            [(s, True, True) for s in task.hidden_good] + [(s, False, True) for s in task.hidden_bad]
    try:
        results = execute(pattern, [s for s, _, _ in cases])
    except RegexError as e:
        return {"ok": False, "error": str(e)}
    wrong = [(s, should, hidden, r) for (s, should, hidden), r in zip(cases, results) if bool(r["spans"]) != should]
    if not wrong:
        return {"ok": True, "message": None}
    visible = [w for w in wrong if not w[2]]
    s, should, hidden, r = (visible or wrong)[0]
    shown = f"«{s}»" if s else "пустая строка"
    if should:
        problem = f"Строка {shown} должна подойти, а паттерн её не принял."
    else:
        a, b = r["spans"][0]
        part = f" — совпала только часть «{s[a:b]}». Чтобы проверять строку целиком, нужны якоря ^ и $" \
            if (a, b) != (0, len(s)) else ""
        problem = f"Строка {shown} не должна подходить, а паттерн её принял{part}."
    if hidden:
        problem = "На строках задания всё верно, но скрытая проверка нашла ошибку. " + problem
    extra = f" Всего ошибок: {len(wrong)}." if len(wrong) > 1 else ""
    return {"ok": False, "message": problem + extra}


# ---------- задания ----------

LOG = """2024-05-14 10:02:11 INFO  user=anna login ok
2024-05-14 10:02:15 ERROR db timeout after 3000 ms
2024-05-14 10:03:40 WARN  retry after ERROR in payment
2024-05-14 10:04:02 ERROR payment declined order=1042
2024-05-14 10:05:17 INFO  order=1043 created"""

TASKS = (
    find("literal", "Найти слово в логе",
         "Найди в логе все вхождения слова <code>ERROR</code>. Начнём с простого: обычные буквы в паттерне "
         "ищут сами себя.",
         r"ERROR",
         "Паттерн из букв без спецсимволов ищет ровно этот текст, с учётом регистра.",
         LOG, "ERROR: disk full\nerror lowercase is not ERROR-level? ERROR"),
    find("digits", "Все числа",
         "Найди все числа в тексте — каждое число целиком, а не по одной цифре.",
         r"\d+",
         "<code>\\d</code> — одна цифра, <code>+</code> — «один или больше раз подряд».",
         "Заказ 15 на 3 товара за 4500 ₽, доставка 2 дня",
         "Код 404, повтор через 30 сек, попытка 1 из 3"),
    find("postcode", "Почтовые индексы",
         "Найди почтовые индексы — ровно шесть цифр подряд. Номер телефона и номер заказа индексами не считаются, "
         "даже если в них есть шесть цифр подряд.",
         r"\b\d{6}\b",
         "Ровно n повторов — <code>{6}</code>. Чтобы не вырезать шесть цифр из числа подлиннее, по краям нужна "
         "граница слова <code>\\b</code>.",
         "Москва, 101000, ул. Мира 5; заказ 12345678; Казань 420111; тел. 89161234567",
         "Индекс 190000 и 630099, а 1234567 и 12345 — нет"),
    match("only-digits", "Только цифры",
          "Поле «Количество» принимает только цифры. Напиши паттерн, которому подходят строки из одних цифр "
          "(хотя бы одной). Строка считается подходящей, если паттерн нашёл в ней совпадение — как "
          "<code>test()</code> в JavaScript или проверки в Postman.",
          r"^\d+$",
          "<code>\\d+</code> найдётся и внутри «12a». Чтобы проверить строку целиком, привяжи паттерн к началу "
          "<code>^</code> и концу <code>$</code>.",
          ["5", "42", "4500"], ["12a", "a12", "", "1 000", "-3"],
          ["0", "007", "99999999"], ["1.5", " 7", "x"]),
    match("methods", "HTTP-методы",
          "Валидатор принимает только методы <code>GET</code>, <code>POST</code>, <code>PUT</code>, "
          "<code>PATCH</code> и <code>DELETE</code> — заглавными буквами.",
          r"^(GET|POST|PUT|PATCH|DELETE)$",
          "Выбор из вариантов — <code>|</code>. Без скобок <code>^GET|POST$</code> значит «GET в начале ИЛИ POST в "
          "конце», поэтому варианты группируют: <code>^(…|…)$</code>.",
          ["GET", "POST", "DELETE"], ["get", "GETS", "XPOST", "POST GET", "HEAD"],
          ["PUT", "PATCH"], ["PUTS", "OPTIONS", "PATCHED"]),
    match("date", "Дата ДД.ММ.ГГГГ",
          "Поле даты принимает формат <code>ДД.ММ.ГГГГ</code>: две цифры, точка, две цифры, точка, четыре цифры. "
          "Существует ли такая дата, проверять не нужно.",
          r"^\d{2}\.\d{2}\.\d{4}$",
          "Точка в регулярке — любой символ, поэтому настоящую точку экранируют: <code>\\.</code>",
          ["15.01.2024", "31.12.1999"], ["1.01.2024", "15-01-2024", "15.01.24", "15x01x2024", "15.01.20245"],
          ["01.01.2000"], ["15/01/2024", "15.1.2024", "15.01.2024г"]),
    match("phone", "Телефон",
          "Телефон в форме регистрации — 11 цифр без пробелов и скобок, начинается с <code>+7</code> или "
          "<code>8</code>: <code>+79161234567</code> или <code>89161234567</code>.",
          r"^(\+7|8)\d{10}$",
          "<code>+</code> — квантификатор, сам символ «плюс» пишется как <code>\\+</code>. После кода страны — "
          "ровно 10 цифр: <code>\\d{10}</code>.",
          ["+79161234567", "89161234567"],
          ["79161234567", "+7916123456", "+791612345678", "+7(916)1234567", "+7 916 123 45 67"],
          ["+70000000000", "80000000000"], ["99161234567", "+89161234567", "8916123456"]),
    match("email", "Email",
          "Упрощённая проверка email: до <code>@</code> — буквы, цифры, точка, <code>_</code>, <code>+</code> или "
          "<code>-</code>; после — домен из частей через точку, хотя бы одна точка обязательна.",
          r"^[\w.+-]+@[\w-]+(\.[\w-]+)+$",
          "Набор допустимых символов — в квадратных скобках: <code>[\\w.+-]</code> (внутри [] точка и плюс — "
          "обычные символы). Часть «.домен» повторяется: <code>(\\.[\\w-]+)+</code>.",
          ["anna@gmail.com", "ivan.petrov+qa@mail.ru", "test_1@sub.example.org"],
          ["user@mail", "@mail.ru", "user mail@mail.ru", "user@@mail.ru", "user@mail..ru"],
          ["a@b.co", "qa-team@my-company.com"], ["user@.ru", "user@mail.", "user@", "user@mail ru"]),
    find("quoted", "Значения в кавычках",
         "Найди все значения в двойных кавычках — каждое вместе с кавычками: <code>\"Ann\"</code>, "
         "<code>\"Moscow\"</code>…",
         r'"[^"]*"',
         "<code>\".*\"</code> жадный: захватит всё от первой кавычки до последней. Внутри кавычек — «любой символ, "
         "кроме кавычки»: <code>[^\"]*</code>.",
         'name="Ann" city="Moscow" role="QA"',
         'title="" tag="smoke" id="7"'),
    find("tags", "HTML-теги",
         "Найди все HTML-теги — открывающие и закрывающие: <code>&lt;b&gt;</code>, <code>&lt;/b&gt;</code>…",
         r"<[^>]+>",
         "Тот же приём, что с кавычками: <code>&lt;[^&gt;]+&gt;</code>. Или ленивый квантификатор "
         "<code>&lt;.+?&gt;</code> — он берёт как можно меньше символов.",
         "<b>Важно</b>: заказ <i>срочный</i>",
         '<p class="note">Текст <a href="/x">ссылка</a></p>'),
    find("word", "Слово целиком",
         "Найди слово <code>баг</code>, но только как отдельное слово — не внутри «баги», «багрепорт» или «обаг».",
         r"\bбаг\b",
         "<code>\\b</code> — граница слова: между буквой или цифрой и не-буквой. В Python она работает и с "
         "кириллицей.",
         "Нашёл баг. Баги в багрепорте: баг, обаг, баг!",
         "баг-трекер, (баг) и багбаунти"),
    find("ignore-case", "Без учёта регистра",
         "Найди слово <code>error</code> в любом регистре — <code>ERROR</code>, <code>Error</code>, <code>error</code>, "
         "но не внутри «errors» или «terror».",
         r"(?i)\berror\b",
         "Флаг «без учёта регистра» ставится в начале паттерна: <code>(?i)</code>. В JavaScript и Postman — "
         "<code>/error/i</code>.",
         "ERROR db; Error: timeout; errors=0; terror; error",
         "eRRoR и ERRORS, а ещё Error!"),
    find("lookahead", "Суммы в рублях",
         "Найди суммы в рублях — только числа, за которыми идёт <code> ₽</code>, без самого знака. "
         "Проценты и номера не нужны.",
         r"\d+(?= ₽)",
         "Опережающая проверка <code>(?=…)</code> требует, чтобы дальше шёл этот текст, но не включает его в "
         "совпадение.",
         "Товар 1500 ₽, доставка 300 ₽, заказ №42, скидка 10%",
         "Итого 4800 ₽ (было 5000 ₽), бонусов 120"),
    find("lines", "Строки с ошибками",
         "Найди в логе все строки, где уровень — <code>ERROR</code>, каждую строку целиком. Строка с WARN, в "
         "тексте которой встречается ERROR, не нужна.",
         r"(?m)^.{20}ERROR.*$",
         "Уровень стоит после даты и времени (20 символов). С флагом <code>(?m)</code> якоря <code>^</code> и "
         "<code>$</code> означают начало и конец каждой строки, а не всего текста. <code>.</code> переход строки "
         "не захватывает. Подойдёт и <code>(?m)^\\S+ \\S+ ERROR.*$</code>.",
         LOG,
         "2024-05-15 09:00:00 ERROR first\n2024-05-15 09:00:01 INFO  ERROR mentioned\n2024-05-15 09:00:02 ERROR last"),
    find("status-5xx", "Ошибки сервера в access-логе",
         "Найди в access-логе коды ответа 5xx — сами трёхзначные коды. Время ответа (<code>512ms</code>) и числа "
         "вроде 1500 не в счёт.",
         r"\b5\d\d\b",
         "Код — отдельное слово: <code>\\b5\\d\\d\\b</code>. В «512ms» после цифр идут буквы — границы слова там нет.",
         "GET /api/users 200 12ms\nPOST /api/orders 500 512ms\nGET /api/orders/15 404 8ms\n"
         "PUT /api/cart 503 1500ms\nGET /health 200 5ms",
         "GET /a 502 5ms\nGET /b 200 550ms\nPOST /c 504 15000ms"),
    match("password", "Сложный пароль",
          "Пароль: не короче 8 символов, без пробелов, хотя бы одна цифра и хотя бы одна заглавная латинская буква.",
          r"^(?=.*\d)(?=.*[A-Z])\S{8,}$",
          "Несколько независимых условий — несколько опережающих проверок в начале: <code>^(?=.*\\d)(?=.*[A-Z])</code>, "
          "а потом сама строка: <code>\\S{8,}$</code> (8 и больше не-пробельных символов).",
          ["Qwerty12", "P@ssw0rdLong", "A1bcdefg"],
          ["qwerty12", "QWERTYUI", "Qwerty1", "Qwerty 12", "Qwertyui"],
          ["12345678A", "Zz9!Zz9!Zz9!"], ["abcdefg1", "ABCDEFGH", "A1 bcdefg", "Aa1"]),
    replace("date-format", "Перевернуть дату",
            "Замени все даты вида <code>2024-01-15</code> на <code>15.01.2024</code>. Паттерн — в верхнее поле, "
            "строку замены — в нижнее.",
            r"(\d{4})-(\d{2})-(\d{2})", r"\3.\2.\1",
            "Скобки запоминают части совпадения — группы 1, 2, 3. В строке замены на них ссылаются "
            "<code>\\1</code>, <code>\\2</code>, <code>\\3</code> (в JavaScript и IDE — <code>$1</code>).",
            "Создан 2024-01-15, оплачен 2024-01-17",
            "Период 2023-12-31 — 2024-02-29"),
    replace("mask-card", "Замаскировать карту",
            "В логе нельзя хранить номер карты целиком. Замени каждый номер вида <code>4111 1111 1111 1234</code> на "
            "<code>**** **** **** 1234</code> — последние четыре цифры остаются.",
            r"\d{4} \d{4} \d{4} (\d{4})", r"**** **** **** \1",
            "Последние четыре цифры — в группу и обратно через <code>\\1</code>. В строке замены звёздочки — "
            "обычные символы, экранировать их не нужно.",
            "card=4111 1111 1111 1234 ok; card=5500 0000 0000 0004 declined",
            "оплата картой 2200 1234 5678 9010"),
    replace("hide-token", "Скрыть токен",
            "Перед тем как приложить лог к баг-репорту, скрой значения токенов: <code>token=abc123</code> → "
            "<code>token=***</code>. Значение заканчивается на <code>&amp;</code>, пробеле или в конце строки; "
            "остальные параметры не трогай.",
            r"(token=)[^&\s]+", r"\1***",
            "Запомни <code>token=</code> в группу и верни его через <code>\\1</code>, а значение — «всё, кроме &amp; и "
            "пробелов»: <code>[^&amp;\\s]+</code>.",
            "GET /api/me?token=abc123&lang=ru 200\nPOST /api/pay?token=x9.Y-z amount=500",
            "GET /a?lang=en&token=QWE_rty&page=2"),
)
