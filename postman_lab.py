"""Практикум «Postman, Newman и cURL» трека Manual QA.

Три вида заданий, ничего из введённого не выполняется:
  curl   — команда разбирается (shlex) в запрос: метод, адрес, query-параметры, заголовки, тело; сравнивается
           по смыслу: порядок флагов и параметров, -X POST при -d, регистр имён заголовков, пробелы и порядок
           ключей в JSON не важны, localhost и 127.0.0.1 — одно и то же;
  newman — команда newman run разбирается, как pytest в CI-практикуме: нужные флаги с нужными значениями,
           без лишнего;
  script — скрипт вкладки Tests в Postman (JavaScript) проверяется по правилам: есть pm.test, нужные проверки
           записаны одним из принятых способов. Скрипт не запускается — это разбор текста, поэтому каждая
           проверка принимает основные формы записи из документации Postman.
"""

import json
import re
import shlex
from urllib.parse import parse_qsl, urlsplit

from code_lab import CodeTask

BASE = "http://127.0.0.1:5000"


class ParseError(Exception):
    pass


def _tokens(command: str, program: str) -> list[str]:
    command = re.sub(r"\\\s*\n", " ", command.strip())  # перенос строки через \ — как в документации
    if "\n" in command:
        raise ParseError("Нужна одна команда (длинную можно переносить через \\ в конце строки).")
    try:
        tokens = shlex.split(command)
    except ValueError as e:
        raise ParseError(f"Не получается разобрать строку: {e} (незакрытая кавычка?)")
    if not tokens or tokens[0] != program:
        raise ParseError(f"Команда должна начинаться с {program}.")
    return tokens[1:]


# ---------- cURL ----------

CURL_VALUE = {"-X": "method", "--request": "method", "-H": "header", "--header": "header",
              "-d": "data", "--data": "data", "--data-raw": "data", "--data-binary": "data", "--data-ascii": "data",
              "--json": "json", "-u": "user", "--user": "user", "--url": "url", "-o": "output", "--output": "output",
              "-b": "cookie", "--cookie": "cookie", "--data-urlencode": "urlencode"}
CURL_FLAG = {"-i": "include", "--include": "include", "-I": "head", "--head": "head", "-v": "verbose",
             "--verbose": "verbose", "-s": "silent", "--silent": "silent", "-S": "show-error",
             "--show-error": "show-error", "-L": "location", "--location": "location", "-k": "insecure",
             "--insecure": "insecure", "-G": "get", "--get": "get", "-f": "fail", "--fail": "fail"}


def _norm_url(url: str) -> tuple[str, str, tuple]:
    if "://" not in url:
        url = "http://" + url
    parts = urlsplit(url)
    host = (parts.hostname or "").replace("localhost", "127.0.0.1")
    netloc = f"{host}:{parts.port}" if parts.port else host
    return f"{parts.scheme}://{netloc}", parts.path.rstrip("/") or "/", tuple(sorted(parse_qsl(parts.query)))


def parse_curl(command: str) -> dict:
    args = _tokens(command, "curl")
    flags, values, urls = set(), {}, []
    i = 0
    while i < len(args):
        arg = args[i]
        if not arg.startswith("-"):
            urls.append(arg)
        elif arg in CURL_FLAG:
            flags.add(CURL_FLAG[arg])
        elif arg.split("=", 1)[0] in CURL_VALUE:
            flag, eq, value = arg.partition("=")
            if not eq:
                if i + 1 >= len(args):
                    raise ParseError(f"После {arg} нужно значение.")
                value = args[i + 1]
                i += 1
            values.setdefault(CURL_VALUE[flag], []).append(value)
        elif re.fullmatch(r"-[A-Za-z]{2,}", arg) and all(f"-{c}" in CURL_FLAG for c in arg[1:]):
            flags |= {CURL_FLAG[f"-{c}"] for c in arg[1:]}  # склейка -sS, -iL
        elif re.fullmatch(r"-[XHdu].+", arg):
            values.setdefault(CURL_VALUE[arg[:2]], []).append(arg[2:])  # -XPOST
        else:
            raise ParseError(f"Флаг {arg} в этом практикуме не нужен (или такого у curl нет).")
        i += 1
    urls += values.pop("url", [])
    if len(urls) != 1:
        raise ParseError("Нужен ровно один адрес запроса." if not urls else
                         "Адресов несколько — лишнее слово без флага? Заголовки и тело передаются через -H и -d.")
    headers = {}
    for raw in values.get("header", []):
        name, sep, value = raw.partition(":")
        if not sep:
            raise ParseError(f"Заголовок «{raw}» записан без двоеточия: нужно -H \"Имя: значение\".")
        headers[name.strip().lower()] = value.strip()
    body = None
    if "json" in values:
        body = values["json"][-1]
        headers.setdefault("content-type", "application/json")
        headers.setdefault("accept", "application/json")
    elif "data" in values:
        body = "&".join(values["data"])
    origin, path, query = _norm_url(urls[0])
    if "get" in flags and body is not None:  # -G: данные уходят в строку запроса
        query = tuple(sorted(query + tuple(parse_qsl(body))))
        body = None
    if "urlencode" in values:
        query = tuple(sorted(query + tuple(tuple(v.split("=", 1)) for v in values["urlencode"])))
    if "method" in values:
        method = values["method"][-1].upper()
    elif "head" in flags:
        method = "HEAD"
    elif body is not None:
        method = "POST"
    else:
        method = "GET"
    parsed_body = None
    if body is not None:
        try:
            parsed_body = json.loads(body)
        except json.JSONDecodeError:
            parsed_body = body
    return {"method": method, "origin": origin, "path": path, "query": query, "headers": headers,
            "body": parsed_body, "raw_body": body, "flags": flags, "user": (values.get("user") or [None])[-1]}


def check_curl(task: CodeTask, answer: str) -> dict:
    try:
        got = parse_curl(answer)
    except ParseError as e:
        return {"ok": False, "error": str(e)}
    want = parse_curl(task.solution)
    if (got["origin"], got["path"]) != (want["origin"], want["path"]):
        return {"ok": False, "message": f"Адрес не тот: нужен {want['origin']}{want['path']}, а в команде "
                                        f"{got['origin']}{got['path']}."}
    if got["method"] != want["method"]:
        return {"ok": False, "message": f"Метод запроса получился {got['method']}, а нужен {want['method']}."}
    if got["query"] != want["query"]:
        return {"ok": False, "message": "Query-параметры не те. Не забудь кавычки вокруг адреса: без них shell "
                                        "поймёт & как «запустить в фоне»."}
    for name, value in want["headers"].items():
        if name == "accept":
            continue
        have = got["headers"].get(name)
        if have is None:
            return {"ok": False, "message": f"Не хватает заголовка {name}."}
        if name == "content-type" and have.split(";")[0].strip().lower() != value.lower():
            return {"ok": False, "message": f"Content-Type должен быть {value}."}
        if name != "content-type" and have != value:
            return {"ok": False, "message": f"Значение заголовка {name} не то."}
    if want["body"] is not None and isinstance(want["body"], (dict, list)) and isinstance(got["body"], str):
        return {"ok": False, "message": "Тело не разбирается как JSON — проверь кавычки: снаружи одинарные, "
                                        "внутри двойные."}
    if got["body"] != want["body"]:
        return {"ok": False, "message": "Тело запроса не то." if want["body"] is not None
                else "Тела у этого запроса быть не должно."}
    if got["user"] != want["user"]:
        return {"ok": False, "message": "Логин и пароль для Basic-авторизации не те." if want["user"]
                else "Basic-авторизация (-u) здесь не нужна."}
    for flag in task.data.get("flags", ()):
        alternatives = flag if isinstance(flag, tuple) else (flag,)
        if not got["flags"] & set(alternatives):
            return {"ok": False, "message": task.data["flag_hint"]}
    return {"ok": True, "message": None}


def curl(id, title, text, solution, hint, flags=(), flag_hint=""):
    return CodeTask(id, title, text, hint, solution, check_curl, input="line", language="shell",
                    data={"flags": flags, "flag_hint": flag_hint})


# ---------- Newman ----------

NEWMAN = {"-e": ("environment", True), "--environment": ("environment", True),
          "-g": ("globals", True), "--globals": ("globals", True),
          "-d": ("iteration-data", True), "--iteration-data": ("iteration-data", True),
          "-n": ("iteration-count", True), "--iteration-count": ("iteration-count", True),
          "--folder": ("folder", True), "-r": ("reporters", True), "--reporters": ("reporters", True),
          "--reporter-junit-export": ("junit-export", True), "--reporter-html-export": ("html-export", True),
          "--bail": ("bail", False), "--timeout-request": ("timeout-request", True),
          "--delay-request": ("delay-request", True), "--env-var": ("env-var", True),
          "-k": ("insecure", False), "--insecure": ("insecure", False), "--verbose": ("verbose", False),
          "--color": ("color", True), "--silent": ("silent", False)}
NEWMAN_HARMLESS = {"verbose", "color", "silent"}
NEWMAN_MULTI = {"folder", "env-var"}
NEWMAN_NAMES = {"environment": "окружение (-e)", "globals": "глобальные переменные (-g)",
                "iteration-data": "файл данных (-d)", "iteration-count": "число итераций (-n)",
                "folder": "папка коллекции (--folder)", "reporters": "репортеры (-r)",
                "junit-export": "путь отчёта JUnit (--reporter-junit-export)",
                "html-export": "--reporter-html-export", "bail": "остановка на первой ошибке (--bail)",
                "timeout-request": "таймаут запроса (--timeout-request)", "delay-request": "--delay-request",
                "env-var": "переменная окружения (--env-var)", "insecure": "--insecure"}


def parse_newman(command: str) -> tuple[str, dict]:
    args = _tokens(command, "newman")
    if args[:1] != ["run"]:
        raise ParseError("Коллекция запускается подкомандой run: newman run коллекция.json …")
    args = args[1:]
    result: dict = {}
    collection = None
    i = 0
    while i < len(args):
        arg = args[i]
        if not arg.startswith("-"):
            if collection is not None:
                raise ParseError(f"Лишнее слово «{arg}»: коллекция уже указана. Файлы окружения и данных — через -e и -d.")
            collection = arg.replace("\\", "/").removeprefix("./")
            i += 1
            continue
        flag, eq, value = arg.partition("=")
        if flag not in NEWMAN:
            raise ParseError(f"Флага {flag} у newman run нет (или он здесь не нужен).")
        name, takes = NEWMAN[flag]
        if takes and not eq:
            if i + 1 >= len(args):
                raise ParseError(f"После {flag} нужно значение.")
            value = args[i + 1]
            i += 1
        if name == "reporters":
            value = ",".join(sorted(v.strip() for v in value.split(",")))
        elif takes:
            value = value.replace("\\", "/").removeprefix("./")
        if name in NEWMAN_MULTI:
            result.setdefault(name, []).append(value)
        else:
            result[name] = value if takes else True
        i += 1
    if collection is None:
        raise ParseError("Не указан файл коллекции: newman run коллекция.json")
    return collection, result


def check_newman(task: CodeTask, answer: str) -> dict:
    try:
        collection, got = parse_newman(answer)
        want_collection, want = parse_newman(task.solution)
    except ParseError as e:
        return {"ok": False, "error": str(e)}
    if collection != want_collection:
        return {"ok": False, "message": f"Запускать нужно коллекцию {want_collection}."}
    for name, value in want.items():
        if name not in got:
            return {"ok": False, "message": f"Не хватает: {NEWMAN_NAMES[name]}."}
        have = sorted(got[name]) if name in NEWMAN_MULTI else got[name]
        if have != (sorted(value) if name in NEWMAN_MULTI else value):
            return {"ok": False, "message": f"{NEWMAN_NAMES[name].capitalize()}: значение не то."}
    extra = [NEWMAN_NAMES[n] for n in got if n not in want and n not in NEWMAN_HARMLESS]
    if extra:
        return {"ok": False, "message": "Лишнее для этой задачи: " + ", ".join(extra) + "."}
    return {"ok": True, "message": None}


def newman(id, title, text, solution, hint):
    return CodeTask(id, title, text, hint, solution, check_newman, input="line", language="shell")


# ---------- скрипты Tests ----------

def normalize_js(source: str) -> str:
    """Комментарии прочь, кавычки к одному виду, пробелы только там, где они разделяют слова."""
    source = re.sub(r"/\*.*?\*/", " ", source, flags=re.S)
    source = re.sub(r"(?m)^\s*//.*$|(?<=[;{}),])\s*//.*$", " ", source)
    source = source.replace("'", '"').replace("`", '"')
    source = re.sub(r"\s+", " ", source)
    source = re.sub(r"\s*([()\[\]{}.,;:=<>+!&|?-])\s*", r"\1", source)
    return source.replace(";", "")


def json_refs(code: str) -> str:
    """Чем в скрипте обращаются к телу ответа: pm.response.json() или переменной с ним."""
    names = re.findall(r"(?:const|let|var) (\w+)=pm\.response\.json\(\)", code)
    return "(?:" + "|".join([r"pm\.response\.json\(\)", *map(re.escape, names)]) + ")"


EQ = r"\.to\.(?:eql|equal|eq|be\.equal|deep\.equal)"


def rule_status(code, ref):
    return [r"pm\.response\.to\.have\.status\(200\)", rf"pm\.expect\(pm\.response\.code\){EQ}\(200\)",
            r"pm\.response\.to\.be\.ok\b"]


def rule_time(code, ref):
    return [r"pm\.expect\(pm\.response\.responseTime\)\.to\.be\.(?:below|lessThan|lt|under)\(500\)"]


def rule_token(code, ref):
    return [rf"pm\.environment\.set\(\"token\",{ref}\.access_token\)",
            rf"pm\.environment\.set\(\"token\",{ref}\[\"access_token\"\]\)"]


def rule_name(code, ref):
    return [rf"pm\.expect\({ref}\.name\){EQ}\(\"Чистый код\"\)"]


def rule_price_number(code, ref):
    return [rf"pm\.expect\({ref}\.price\)\.to\.be\.an?\(\"number\"\)",
            rf"pm\.expect\(typeof {ref}\.price\){EQ}\(\"number\"\)"]


def rule_in_stock(code, ref):
    return [rf"pm\.expect\({ref}\.in_stock\)\.to\.be\.true\b", rf"pm\.expect\({ref}\.in_stock\){EQ}\(true\)"]


RULE_NAMES = {rule_status: "проверка статуса 200", rule_time: "проверка времени ответа меньше 500 мс",
              rule_token: "сохранение access_token в переменную окружения token",
              rule_name: "проверка name = «Чистый код»", rule_price_number: "проверка, что price — число",
              rule_in_stock: "проверка, что in_stock — true"}

PM_TEST = r"pm\.test\(\"[^\"]*\",(?:function\(\)|\(\)=>)\{"


def check_script(task: CodeTask, answer: str) -> dict:
    code = normalize_js(answer)
    tests = len(re.findall(PM_TEST, code))
    if not tests:
        return {"ok": False, "message": "Проверки должны быть внутри pm.test(\"название\", function () { … }) — "
                                        "иначе Postman не покажет их в результатах."}
    if tests < task.data["tests"]:
        return {"ok": False, "message": f"Нужно минимум {task.data['tests']} pm.test — по одному на проверку: "
                                        "так в отчёте видно, какая именно упала."}
    first_test = re.search(PM_TEST, code).start()
    if re.search(r"pm\.expect\(|pm\.response\.to\.", code[:first_test]):
        return {"ok": False, "message": "Есть проверка вне pm.test — перенеси её внутрь теста."}
    ref = json_refs(code)
    for rule in task.data["rules"]:
        if not any(re.search(p, code) for p in rule(code, ref)):
            return {"ok": False, "message": f"Не нашёл: {RULE_NAMES[rule]}. Запиши её так, как в подсказке или "
                                            "документации Postman (pm.expect … / pm.response.to …)."}
    return {"ok": True, "message": None}


def script(id, title, text, solution, hint, rules, tests=1, material=""):
    return CodeTask(id, title, text, hint, solution, check_script, starter="", material=material,
                    language="javascript", data={"rules": rules, "tests": tests})


PRODUCT = """\
GET /api/shop/products/1  →  200 OK
Content-Type: application/json

{"id": 1, "name": "Чистый код", "price": 1490, "category": "books", "in_stock": true}"""

AUTH = """\
POST /api/shop/auth  →  200 OK
Content-Type: application/json

{"access_token": "c2f1e8a9-…", "token_type": "Bearer", "expires_in": 3600}"""

TASKS = (
    curl("curl-include", "Статус и заголовки",
         f"<p>Запроси товар <code>{BASE}/api/shop/products/1</code> так, чтобы в выводе были не только тело, "
         "но и <b>статус и заголовки ответа</b>.</p>",
         f"curl -i {BASE}/api/shop/products/1",
         "По умолчанию curl печатает только тело. Заголовки ответа добавляет флаг <code>-i</code> "
         "(<code>-v</code> покажет ещё и запрос — тоже подойдёт).",
         flags=(("include", "verbose"),), flag_hint="В выводе должны быть статус и заголовки — нужен флаг -i (или -v)."),
    curl("curl-query", "Фильтр в строке запроса",
         f"<p>Запроси список товаров <code>{BASE}/api/shop/products</code> с параметрами "
         "<code>category=books</code> и <code>limit=5</code>.</p>",
         f'curl "{BASE}/api/shop/products?category=books&limit=5"',
         "Параметры идут после <code>?</code> через <code>&amp;</code>. Адрес возьми в кавычки: иначе shell "
         "поймёт <code>&amp;</code> по-своему."),
    curl("curl-post-json", "Логин: POST с JSON",
         f"<p>Получи токен: <code>POST {BASE}/api/shop/auth</code> с JSON-телом — логин "
         "<code>student</code>, пароль <code>playwright123</code>.</p>",
         f"curl -X POST {BASE}/api/shop/auth -H \"Content-Type: application/json\" "
         "-d '{\"username\": \"student\", \"password\": \"playwright123\"}'",
         "Тело — <code>-d '…'</code>, тип тела — заголовок <code>-H \"Content-Type: application/json\"</code>. "
         "В новых версиях curl то же делает <code>--json '…'</code>. JSON — в одинарных кавычках, "
         "чтобы двойные внутри дошли до сервера."),
    curl("curl-bearer", "Запрос с токеном",
         f"<p>Запроси профиль <code>{BASE}/api/shop/me</code> с токеном <code>abc123</code> в заголовке "
         "авторизации (схема Bearer).</p>",
         f'curl {BASE}/api/shop/me -H "Authorization: Bearer abc123"',
         "Заголовок: <code>-H \"Authorization: Bearer &lt;токен&gt;\"</code>."),
    curl("curl-delete", "Удаление",
         f"<p>Удали товар 5: <code>{BASE}/api/shop/products/5</code>, с тем же токеном <code>abc123</code>.</p>",
         f'curl -X DELETE {BASE}/api/shop/products/5 -H "Authorization: Bearer abc123"',
         "Метод, отличный от GET и POST, задаётся явно: <code>-X DELETE</code>."),
    newman("newman-env", "Коллекция на стенде",
           "<p>Запусти из консоли коллекцию <code>shop.postman_collection.json</code> с окружением "
           "<code>staging.postman_environment.json</code>.</p>",
           "newman run shop.postman_collection.json -e staging.postman_environment.json",
           "Коллекция — аргумент <code>newman run</code>, окружение — флаг <code>-e</code> "
           "(<code>--environment</code>)."),
    newman("newman-junit", "Отчёт для CI",
           "<p>Та же коллекция с тем же окружением, но CI нужен отчёт JUnit: оставь вывод в консоль и добавь "
           "отчёт в файл <code>results/newman.xml</code>.</p>",
           "newman run shop.postman_collection.json -e staging.postman_environment.json -r cli,junit "
           "--reporter-junit-export results/newman.xml",
           "Репортеры перечисляются через запятую: <code>-r cli,junit</code>; путь отчёта — "
           "<code>--reporter-junit-export</code>."),
    newman("newman-data", "Прогон на данных",
           "<p>Прогони коллекцию <code>login.postman_collection.json</code> по разу на каждую строку файла "
           "<code>users.csv</code> (data-driven: разные логины и пароли).</p>",
           "newman run login.postman_collection.json -d users.csv",
           "Файл данных — <code>-d</code> (<code>--iteration-data</code>): одна строка — одна итерация, "
           "колонки доступны как переменные <code>{{username}}</code>."),
    newman("newman-folder", "Только авторизация, до первой ошибки",
           "<p>Из <code>shop.postman_collection.json</code> с окружением <code>staging.postman_environment.json</code> "
           "запусти только папку <code>Auth</code> и останови прогон на первом упавшем тесте.</p>",
           "newman run shop.postman_collection.json -e staging.postman_environment.json --folder Auth --bail",
           "Папка — <code>--folder</code>, остановка на первой ошибке — <code>--bail</code>."),
    script("pm-status-time", "Статус и время ответа",
           "<p>Напиши скрипт вкладки <b>Tests</b> для запроса товара: два теста — статус ответа 200 и время "
           "ответа меньше 500 мс.</p>",
           'pm.test("Статус 200", function () {\n    pm.response.to.have.status(200);\n});\n\n'
           'pm.test("Ответ быстрее 500 мс", function () {\n'
           "    pm.expect(pm.response.responseTime).to.be.below(500);\n});",
           "<code>pm.test(\"название\", function () { … })</code>; внутри — <code>pm.response.to.have.status(200)</code> "
           "и <code>pm.expect(pm.response.responseTime).to.be.below(500)</code>.",
           rules=(rule_status, rule_time), tests=2, material=PRODUCT),
    script("pm-token", "Токен в переменную",
           "<p>Скрипт Tests для логина: проверь статус 200 и сохрани <code>access_token</code> из ответа в "
           "переменную <b>окружения</b> <code>token</code> — её подставят следующие запросы как "
           "<code>{{token}}</code>.</p>",
           "const body = pm.response.json();\n\n"
           'pm.test("Логин успешен", function () {\n    pm.response.to.have.status(200);\n});\n\n'
           'pm.environment.set("token", body.access_token);',
           "Тело ответа — <code>pm.response.json()</code>, переменная окружения — "
           "<code>pm.environment.set(\"token\", значение)</code>.",
           rules=(rule_status, rule_token), material=AUTH),
    script("pm-body", "Проверки тела ответа",
           "<p>Проверь тело ответа товара: <code>name</code> равен «Чистый код», <code>price</code> — число, "
           "<code>in_stock</code> — <code>true</code>.</p>",
           "const product = pm.response.json();\n\n"
           'pm.test("Название", function () {\n    pm.expect(product.name).to.eql("Чистый код");\n});\n\n'
           'pm.test("Цена — число", function () {\n    pm.expect(product.price).to.be.a("number");\n});\n\n'
           'pm.test("В наличии", function () {\n    pm.expect(product.in_stock).to.be.true;\n});',
           "Сравнение значения — <code>.to.eql(…)</code>, тип — <code>.to.be.a(\"number\")</code>, "
           "логическое — <code>.to.be.true</code>. Тело один раз положи в переменную: "
           "<code>const product = pm.response.json()</code>.",
           rules=(rule_name, rule_price_number, rule_in_stock), tests=1, material=PRODUCT),
)
