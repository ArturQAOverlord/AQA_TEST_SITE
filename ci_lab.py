"""Практикум «CI/CD для автотестов»: команды запуска, workflow GitHub Actions и разбор логов CI.

Виды заданий:
  command  — собрать команду pytest или playwright. Команда разбирается как shell-строка (shlex) и
             сравнивается по смыслу, а не посимвольно: порядок флагов, --opt=value и --opt value,
             -n4 и -n 4 равнозначны; безобидные флаги вывода (-v, -q, -s, -ra, --tb=…) разрешены;
  workflow — дописать .github/workflows/*.yml. Файл разбирается подмножеством YAML (ниже, без
             сторонних библиотек: отступы, словари, списки, строки, | и >, [a, b]) и проверяется
             по структуре: шаги, их порядок, условия, матрица, секреты;
  answer   — прочитать лог упавшего CI и ответить коротким текстом.

Ничего из введённого не выполняется: команды и YAML только разбираются.
"""

import re
import shlex

from code_lab import CodeTask

# ---------- команды ----------

# флаг -> (имя параметра, принимает ли значение)
PYTEST_FLAGS = {
    "-m": ("marker", True), "-k": ("keyword", True),
    "-n": ("workers", True), "--numprocesses": ("workers", True),
    "--junitxml": ("junitxml", True), "--junit-xml": ("junitxml", True),
    "-x": ("exitfirst", False), "--exitfirst": ("exitfirst", False), "--maxfail": ("maxfail", True),
    "--lf": ("last_failed", False), "--last-failed": ("last_failed", False),
    "--ff": ("failed_first", False), "--failed-first": ("failed_first", False),
    "--browser": ("browser", True), "--headed": ("headed", False), "--base-url": ("base_url", True),
    "--tracing": ("tracing", True), "--screenshot": ("screenshot", True), "--video": ("video", True),
    "--output": ("output", True), "--slowmo": ("slowmo", True),
    "--reruns": ("reruns", True), "--reruns-delay": ("reruns_delay", True),
    "--durations": ("durations", True), "--alluredir": ("alluredir", True),
}
HARMLESS = {"-v", "-vv", "-vvv", "-q", "-qq", "-s", "-ra", "-rA", "-rf", "--verbose", "--quiet",
            "--color=yes", "--color=no", "--no-header", "-p no:cacheprovider"}
HARMLESS_PREFIX = ("--tb=", "--color=")
MULTI = {"browser"}  # флаги, которые можно повторить
NAMES = {
    "marker": "маркеры (-m)", "keyword": "фильтр по имени (-k)", "workers": "число процессов (-n)",
    "junitxml": "отчёт JUnit (--junitxml)", "exitfirst": "остановка на первом падении (-x)",
    "maxfail": "--maxfail", "last_failed": "только упавшие в прошлый раз (--lf)", "failed_first": "--ff",
    "browser": "браузеры (--browser)", "headed": "--headed", "base_url": "адрес стенда (--base-url)",
    "tracing": "trace (--tracing)", "screenshot": "скриншоты (--screenshot)", "video": "видео (--video)",
    "output": "--output", "slowmo": "--slowmo", "reruns": "перезапуски (--reruns)", "reruns_delay": "--reruns-delay",
    "durations": "--durations", "alluredir": "--alluredir", "paths": "что запускать (путь)",
}


class CommandError(Exception):
    pass


def _norm_path(path: str) -> str:
    path = path.replace("\\", "/")
    while path.startswith("./"):
        path = path[2:]
    return path.rstrip("/") or "."


def _norm_expr(value: str) -> str:
    return " ".join(value.split()).lower()


def parse_pytest(tokens: list[str]) -> dict:
    """Аргументы pytest -> {параметр: значение}; повторяемые — списком, пути — в "paths"."""
    result: dict = {"paths": []}
    i = 0
    while i < len(tokens):
        token = tokens[i]
        if token == "-p" and i + 1 < len(tokens) and f"-p {tokens[i + 1]}" in HARMLESS:
            i += 2
            continue
        if token in HARMLESS or token.startswith(HARMLESS_PREFIX):
            i += 1
            continue
        if not token.startswith("-"):
            result["paths"].append(_norm_path(token))
            i += 1
            continue
        flag, value = token, None
        if token.startswith("--") and "=" in token:
            flag, value = token.split("=", 1)
        elif re.fullmatch(r"-[mkn].+", token):  # -n4, -msmoke
            flag, value = token[:2], token[2:]
        if flag not in PYTEST_FLAGS:
            raise CommandError(f"Флаг {flag} не знаю — опечатка? Если это плагин, проверь его документацию.")
        name, takes_value = PYTEST_FLAGS[flag]
        if takes_value and value is None:
            if i + 1 >= len(tokens):
                raise CommandError(f"После {flag} нужно значение.")
            value = tokens[i + 1]
            i += 1
        if not takes_value and value is not None:
            raise CommandError(f"Флаг {flag} значения не принимает.")
        if name in MULTI:
            result.setdefault(name, []).append(value)
        elif name in result:
            raise CommandError(f"{NAMES.get(name, flag)} указан дважды.")
        else:
            result[name] = True if value is None else value
        i += 1
    return result


def split_command(command: str) -> tuple[dict, list[str]]:
    """Строка -> (переменные окружения в начале, слова команды)."""
    try:
        tokens = shlex.split(command.strip().replace("\n", " "))
    except ValueError as e:
        raise CommandError(f"Не получается разобрать строку: {e} (незакрытая кавычка?)")
    env = {}
    while tokens and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*=.*", tokens[0]):
        key, _, value = tokens.pop(0).partition("=")
        env[key] = value
    return env, tokens


def program_args(tokens: list[str], program: str) -> list[str]:
    for prefix in ([program], ["python", "-m", program], ["python3", "-m", program], ["py", "-m", program]):
        if tokens[:len(prefix)] == prefix:
            return tokens[len(prefix):]
    if program == "pytest" and tokens[:1] == ["py.test"]:
        return tokens[1:]
    raise CommandError(f"Команда должна начинаться с {program} (или python -m {program}).")


def check_command(task: CodeTask, answer: str) -> dict:
    if "\n" in answer.strip():
        return {"ok": False, "message": "Нужна одна строка — одна команда."}
    try:
        env, tokens = split_command(answer)
        if task.data["program"] == "playwright":
            return _check_playwright(task, program_args(tokens, "playwright"))
        got = parse_pytest(program_args(tokens, "pytest"))
    except CommandError as e:
        return {"ok": False, "error": str(e)}
    want: dict = task.data["expect"]
    for name, accepted in want.items():
        if name == "env":
            for key, value in accepted.items():
                if env.get(key) != value:
                    return {"ok": False, "message": f"Не хватает переменной окружения {key}={value} перед командой."}
            continue
        value = got.get(name)
        if name == "paths":
            if sorted(value) != sorted(_norm_path(p) for p in accepted):
                shown = " ".join(accepted)
                return {"ok": False, "message": f"Запускать нужно {shown}, а в команде: {' '.join(value) or 'ничего'}."}
            continue
        if value is None:
            return {"ok": False, "message": f"Не хватает: {NAMES[name]}."}
        if name in MULTI:
            if sorted(value) != sorted(accepted):
                return {"ok": False, "message": f"{NAMES[name]}: нужно {', '.join(accepted)}, а у тебя {', '.join(value)}."}
        elif accepted is not True and _norm_expr(str(value)) not in {_norm_expr(a) for a in accepted}:
            return {"ok": False, "message": f"{NAMES[name]}: значение «{value}» не подходит к заданию."}
    extra = [NAMES[name] for name in got if name not in want and name != "paths"]
    if extra:
        return {"ok": False, "message": "Лишнее для этой задачи: " + ", ".join(extra) + "."}
    if got["paths"] and "paths" not in want:
        return {"ok": False, "message": "Путь здесь не нужен: pytest и так берёт testpaths из pytest.ini."}
    return {"ok": True, "message": None}


def _check_playwright(task: CodeTask, args: list[str]) -> dict:
    if args[:1] != ["install"]:
        return {"ok": False, "message": "Браузеры ставит подкоманда install: playwright install …"}
    flags = {a for a in args[1:] if a.startswith("-")}
    browsers = sorted(a for a in args[1:] if not a.startswith("-"))
    unknown = flags - {"--with-deps"}
    if unknown:
        return {"ok": False, "error": f"Флаг {sorted(unknown)[0]} у playwright install не нужен или не существует."}
    if "--with-deps" not in flags:
        return {"ok": False, "message": "Чистой Linux-машине CI не хватит системных библиотек браузера — нужен флаг --with-deps."}
    if browsers != task.data["browsers"]:
        return {"ok": False, "message": "Ставить нужно только " + ", ".join(task.data["browsers"])
                + " — остальные браузеры только удлинят сборку."}
    return {"ok": True, "message": None}


def command(id, title, text, solution, hint, expect=None, program="pytest", browsers=()):
    return CodeTask(id, title, text, hint, solution, check_command, input="line", language="shell",
                    data={"program": program, "expect": expect or {}, "browsers": sorted(browsers)})


# ---------- подмножество YAML ----------

class YamlError(Exception):
    pass


def _strip_comment(line: str) -> str:
    quote = None
    for i, ch in enumerate(line):
        if ch in "\"'" and quote in (None, ch):
            quote = None if quote else ch
        elif ch == "#" and quote is None and (i == 0 or line[i - 1] in " \t"):
            return line[:i].rstrip()
    return line.rstrip()


def _scalar(text: str):
    text = text.strip()
    if text.startswith("[") and text.endswith("]"):
        inner = text[1:-1].strip()
        return [_scalar(part) for part in inner.split(",")] if inner else []
    if text == "{}":
        return {}
    if len(text) >= 2 and text[0] == text[-1] and text[0] in "\"'":
        return text[1:-1]
    return text


def _split_key(text: str, lineno: int) -> tuple[str, str]:
    match = re.match(r"""^("[^"]*"|'[^']*'|[^:"']+?)\s*:(?:\s+(.*)|$)""", text)
    if not match:
        raise YamlError(f"Строка {lineno}: ожидалось «ключ: значение».")
    return _scalar(match.group(1)), (match.group(2) or "")


def parse_yaml(source: str):
    if "\t" in source:
        raise YamlError("В YAML нельзя отступать табуляцией — только пробелами.")
    raw = source.splitlines()
    lines = []  # (номер строки, отступ, текст)
    for n, line in enumerate(raw, 1):
        text = _strip_comment(line)
        if text.strip() and text.strip() != "---":
            lines.append((n, len(text) - len(text.lstrip(" ")), text.strip()))
    if not lines:
        raise YamlError("Файл пустой.")
    value, pos = _block(lines, 0, lines[0][1], raw)
    if pos < len(lines):
        raise YamlError(f"Строка {lines[pos][0]}: неожиданный отступ.")
    return value


def _block_scalar(lines, pos, parent_indent, style, raw, start_line):
    """Текст после | или >: все следующие строки с отступом больше родительского (берутся из исходника)."""
    body, end = [], pos
    while end < len(lines) and lines[end][1] > parent_indent:
        end += 1
    if end > pos:
        first, last = lines[pos][0], lines[end - 1][0]
        indent = lines[pos][1]
        body = [line[indent:] if line.strip() else "" for line in raw[first - 1:last]]
    joined = "\n".join(body) if style.startswith("|") else " ".join(b for b in body if b)
    return joined, end


def _block(lines, pos, indent, raw):
    n, cur, text = lines[pos]
    if cur != indent:
        raise YamlError(f"Строка {n}: неожиданный отступ.")
    if text == "-" or text.startswith("- "):
        items = []
        while pos < len(lines) and lines[pos][1] == indent and (lines[pos][2] == "-" or lines[pos][2].startswith("- ")):
            n, _, text = lines[pos]
            rest = text[1:].strip()
            if not rest:
                if pos + 1 < len(lines) and lines[pos + 1][1] > indent:
                    value, pos = _block(lines, pos + 1, lines[pos + 1][1], raw)
                else:
                    value, pos = None, pos + 1
                items.append(value)
                continue
            if re.match(r"""^("[^"]*"|'[^']*'|[^:"'\[{]+?)\s*:(\s|$)""", rest):
                # элемент-словарь: «- key: value» и следующие ключи с отступом содержимого
                inner = indent + (len(text) - len(rest))
                lines[pos] = (n, inner, rest)
                value, pos = _block(lines, pos, inner, raw)
            else:
                value, pos = _scalar(rest), pos + 1
            items.append(value)
        return items, pos
    mapping = {}
    while pos < len(lines) and lines[pos][1] == indent:
        n, _, text = lines[pos]
        if text.startswith("- "):
            raise YamlError(f"Строка {n}: элемент списка там, где ждали «ключ: значение».")
        key, rest = _split_key(text, n)
        if key in mapping:
            raise YamlError(f"Строка {n}: ключ «{key}» повторяется.")
        pos += 1
        if rest in ("|", ">", "|-", ">-", "|+", ">+"):
            mapping[key], pos = _block_scalar(lines, pos, indent, rest, raw, n)
        elif rest:
            mapping[key] = _scalar(rest)
        elif pos < len(lines) and (lines[pos][1] > indent or
                                   (lines[pos][1] == indent and lines[pos][2].startswith("- "))):
            mapping[key], pos = _block(lines, pos, lines[pos][1], raw)
        else:
            mapping[key] = None
    return mapping, pos


# ---------- workflow ----------

class WorkflowProblem(Exception):
    pass


def triggers(doc: dict) -> set[str]:
    on = doc.get("on", doc.get(True))
    if isinstance(on, str):
        return {on}
    if isinstance(on, list):
        return {str(x) for x in on}
    if isinstance(on, dict):
        return set(on)
    raise WorkflowProblem("Нет блока on: — когда запускать workflow.")


def the_job(doc: dict) -> dict:
    jobs = doc.get("jobs")
    if not isinstance(jobs, dict) or not jobs:
        raise WorkflowProblem("Нет блока jobs: с хотя бы одной задачей.")
    job = next((j for j in jobs.values() if isinstance(j, dict) and j.get("steps")), None)
    if job is None:
        raise WorkflowProblem("У задачи в jobs нет steps: — списка шагов.")
    if not isinstance(job["steps"], list) or not all(isinstance(s, dict) for s in job["steps"]):
        raise WorkflowProblem("steps — это список шагов, каждый начинается с «- » и содержит uses: или run:.")
    return job


def step_index(steps: list[dict], predicate, what: str) -> int:
    for i, step in enumerate(steps):
        if predicate(step):
            return i
    raise WorkflowProblem(f"Не нашёл шаг: {what}.")


def uses(prefix: str):
    return lambda step: str(step.get("uses", "")).startswith(prefix)


def runs(*parts: str):
    return lambda step: all(p in str(step.get("run", "")) for p in parts)


def base_steps(job: dict) -> dict:
    """Обязательная основа: checkout → python → зависимости → браузер → pytest. Возвращает индексы шагов."""
    if "ubuntu" not in str(job.get("runs-on", "")):
        raise WorkflowProblem("runs-on: нужна Linux-машина — ubuntu-latest.")
    steps = job["steps"]
    idx = {
        "checkout": step_index(steps, uses("actions/checkout@"), "uses: actions/checkout@v4 — забрать код"),
        "python": step_index(steps, uses("actions/setup-python@"), "uses: actions/setup-python@v5 — поставить Python"),
        "deps": step_index(steps, runs("pip install", "requirements.txt"),
                           "run: pip install -r requirements.txt — зависимости"),
        "browsers": step_index(steps, runs("playwright install", "--with-deps"),
                               "run: playwright install --with-deps … — браузер и системные библиотеки"),
        "pytest": step_index(steps, runs("pytest"), "run: pytest … — сами тесты"),
    }
    with_ = steps[idx["python"]].get("with") or {}
    if not isinstance(with_, dict) or not with_.get("python-version"):
        raise WorkflowProblem("У setup-python укажи версию: with: → python-version: \"3.12\".")
    order = ["checkout", "python", "deps", "browsers", "pytest"]
    for a, b in zip(order, order[1:]):
        if idx[a] > idx[b]:
            raise WorkflowProblem(f"Порядок шагов: «{a}» должен идти раньше «{b}» — шаги выполняются сверху вниз.")
    return idx


def wf_basic(doc: dict) -> None:
    missing = {"push", "pull_request"} - triggers(doc)
    if missing:
        raise WorkflowProblem("Запускать нужно и на push, и на pull_request — не хватает: " + ", ".join(sorted(missing)) + ".")
    base_steps(the_job(doc))


def wf_artifacts(doc: dict) -> None:
    job = the_job(doc)
    idx = base_steps(job)
    steps = job["steps"]
    run = str(steps[idx["pytest"]]["run"])
    if not re.search(r"--tracing[ =](retain-on-failure|on)\b", run):
        raise WorkflowProblem("Чтобы было что выкладывать, pytest должен сохранять trace: --tracing retain-on-failure.")
    up = step_index(steps, uses("actions/upload-artifact@"), "uses: actions/upload-artifact@v4 — выложить артефакты")
    if up < idx["pytest"]:
        raise WorkflowProblem("Артефакты выкладываются после шага с pytest — переставь upload-artifact ниже.")
    condition = str(steps[up].get("if", "")).replace(" ", "")
    if condition not in ("failure()", "always()", "${{failure()}}", "${{always()}}", "!cancelled()"):
        raise WorkflowProblem("Без условия if: шаг после упавшего pytest не выполнится. Нужно if: failure() "
                              "(или always()).")
    with_ = steps[up].get("with") or {}
    if not isinstance(with_, dict) or "test-results" not in str(with_.get("path", "")):
        raise WorkflowProblem("Укажи, что выкладывать: with: → path: test-results/ (туда pytest-playwright кладёт trace).")


def wf_matrix(doc: dict) -> None:
    job = the_job(doc)
    idx = base_steps(job)
    strategy = job.get("strategy") or {}
    matrix = strategy.get("matrix") if isinstance(strategy, dict) else None
    browsers = matrix.get("browser") if isinstance(matrix, dict) else None
    if not isinstance(browsers, list) or sorted(map(str, browsers)) != ["chromium", "firefox"]:
        raise WorkflowProblem("Нужна матрица: strategy: → matrix: → browser: [chromium, firefox].")
    if str(strategy.get("fail-fast", "true")).lower() != "false":
        raise WorkflowProblem("По умолчанию падение в одном браузере отменяет остальные — поставь fail-fast: false, "
                              "чтобы видеть результат в каждом.")
    steps = job["steps"]
    ref = re.compile(r"\$\{\{\s*matrix\.browser\s*\}\}")
    if not ref.search(str(steps[idx["pytest"]]["run"])) or "--browser" not in str(steps[idx["pytest"]]["run"]):
        raise WorkflowProblem("pytest должен запускаться в браузере из матрицы: --browser ${{ matrix.browser }}.")
    if not ref.search(str(steps[idx["browsers"]]["run"])):
        raise WorkflowProblem("Ставь только браузер из матрицы: playwright install --with-deps ${{ matrix.browser }}.")


def wf_secrets(doc: dict, source: str) -> None:
    job = the_job(doc)
    idx = base_steps(job)
    if "playwright123" in source:
        raise WorkflowProblem("Пароль открытым текстом в репозитории увидит любой, у кого есть доступ к коду. "
                              "Убери его и возьми из секретов.")
    step = job["steps"][idx["pytest"]]
    for env in (step.get("env"), job.get("env"), doc.get("env")):
        if isinstance(env, dict) and "SHOP_PASSWORD" in env:
            if not re.fullmatch(r"\$\{\{\s*secrets\.SHOP_PASSWORD\s*\}\}", str(env["SHOP_PASSWORD"]).strip()):
                raise WorkflowProblem("SHOP_PASSWORD должен браться из секрета: ${{ secrets.SHOP_PASSWORD }}.")
            return
    raise WorkflowProblem("Тестам нужна переменная окружения SHOP_PASSWORD: добавь env: → "
                          "SHOP_PASSWORD: ${{ secrets.SHOP_PASSWORD }} у шага с pytest (или у всей задачи).")


CRON = re.compile(r"^(\S+\s+){4}\S+$")


def wf_nightly(doc: dict) -> None:
    on = doc.get("on")
    if not isinstance(on, dict):
        raise WorkflowProblem("Для расписания on: должен быть словарём: schedule: и workflow_dispatch: — ключами.")
    if "workflow_dispatch" not in on:
        raise WorkflowProblem("Добавь workflow_dispatch: — чтобы ночной прогон можно было запустить и вручную.")
    schedule = on.get("schedule")
    crons = [item.get("cron") for item in schedule if isinstance(item, dict)] if isinstance(schedule, list) else []
    if not crons or not all(isinstance(c, str) and CRON.match(c.strip()) for c in crons):
        raise WorkflowProblem("Расписание — список: schedule: → - cron: \"0 3 * * *\" (5 полей: минуты, часы, день, "
                              "месяц, день недели).")
    if crons[0].split()[:2] != ["0", "3"]:
        raise WorkflowProblem("По заданию прогон в 03:00 UTC: cron: \"0 3 * * *\".")
    job = the_job(doc)
    idx = base_steps(job)
    run = str(job["steps"][idx["pytest"]]["run"])
    if not re.search(r"(-n\s*auto|--numprocesses[ =]auto)", run):
        raise WorkflowProblem("Полный регресс длинный — запусти его параллельно по числу ядер: pytest -n auto.")


ALWAYS = ("always()", "${{always()}}", "!cancelled()", "${{!cancelled()}}")


def wf_allure(doc: dict) -> None:
    """Отчёт Allure с историей: результаты → история прошлого отчёта → генерация → публикация, даже на красном прогоне."""
    job = the_job(doc)
    idx = base_steps(job)
    steps = job["steps"]
    match = re.search(r"--alluredir[ =](\S+)", str(steps[idx["pytest"]]["run"]))
    if not match:
        raise WorkflowProblem("pytest должен сохранять результаты для Allure: --alluredir allure-results.")
    results = match.group(1).strip("\"'").rstrip("/")
    after = list(range(idx["pytest"] + 1, len(steps)))
    text = lambda i: f"{steps[i].get('uses', '')} {steps[i].get('run', '')}"
    previous = next((i for i in range(len(steps)) if i != idx["checkout"] and (
        (uses("actions/checkout@")(steps[i]) and "gh-pages" in str(steps[i].get("with", "")))
        or uses("actions/cache@")(steps[i]) or "download-artifact" in str(steps[i].get("uses", "")))), None)
    if previous is None:
        raise WorkflowProblem("Истории неоткуда взяться: забери прошлый отчёт — например, вторым actions/checkout@v4 "
                              "с with: → ref: gh-pages и path: gh-pages.")
    copy = next((i for i in after if "history" in str(steps[i].get("run", "")) and results in str(steps[i].get("run", ""))), None)
    if copy is None:
        raise WorkflowProblem(f"Перед генерацией положи историю прошлого отчёта в результаты: "
                              f"cp -r gh-pages/history {results}/")
    generate = next((i for i in after if "allure generate" in str(steps[i].get("run", ""))
                     or "allure-report-action" in str(steps[i].get("uses", ""))), None)
    if generate is None:
        raise WorkflowProblem(f"Нет генерации отчёта: run: allure generate {results} -o allure-report --clean.")
    if generate < copy:
        raise WorkflowProblem("История копируется ДО генерации отчёта, иначе в отчёт она не попадёт.")
    if "allure generate" in str(steps[generate].get("run", "")) and not any(
            "allure" in text(i) for i in range(generate) if i not in (idx["pytest"], copy, previous)
            and "allure-pytest" not in text(i)):
        raise WorkflowProblem("На машине CI нет Allure CLI — поставь его перед генерацией: "
                              "run: npm install -g allure-commandline.")
    publish = next((i for i in after if i > generate and re.search(
        r"actions-gh-pages|upload-artifact|upload-pages-artifact|deploy-pages", str(steps[i].get("uses", "")))), None)
    if publish is None:
        raise WorkflowProblem("Отчёт нужно опубликовать: peaceiris/actions-gh-pages@v4 (publish_dir: allure-report) — "
                              "так в gh-pages окажется и история для следующего прогона.")
    for i in after:  # упал pytest — шаг без условия пропускается, и отчёта не будет
        if str(steps[i].get("if", "")).replace(" ", "") not in ALWAYS:
            raise WorkflowProblem("Отчёт нужнее всего, когда тесты упали: у шагов после pytest поставь if: always().")


def check_workflow(task: CodeTask, source: str) -> dict:
    try:
        doc = parse_yaml(source)
    except YamlError as e:
        return {"ok": False, "error": f"YAML не разобрался. {e}"}
    if not isinstance(doc, dict):
        return {"ok": False, "error": "Workflow — это словарь верхнего уровня: name:, on:, jobs:."}
    try:
        rule = task.data["rule"]
        rule(doc, source) if rule is wf_secrets else rule(doc)
    except WorkflowProblem as e:
        return {"ok": False, "message": str(e)}
    return {"ok": True, "message": None}


def workflow(id, title, text, starter, solution, hint, rule):
    return CodeTask(id, title, text, hint, solution, check_workflow, starter=starter, language="yaml",
                    data={"rule": rule})


# ---------- логи ----------

def _norm_answer(value: str) -> str:
    return re.sub(r"\s+", " ", value.strip().strip("\"'«»`").lower())


def check_answer(task: CodeTask, answer: str) -> dict:
    if _norm_answer(answer) in {_norm_answer(a) for a in task.data["accepted"]}:
        return {"ok": True, "message": None}
    return {"ok": False, "message": task.data.get("wrong", "Не то — перечитай лог внимательнее.")}


def answer(id, title, text, material, accepted, hint, wrong=None):
    return CodeTask(id, title, text, hint, accepted[0], check_answer, input="line", material=material,
                    language="text", data={"accepted": list(accepted), "wrong": wrong} if wrong
                    else {"accepted": list(accepted)})


# ---------- задания ----------

BASE_WORKFLOW = """name: tests

on: [push, pull_request]

jobs:
  test:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: "3.12"
      - run: pip install -r requirements.txt
      - run: python -m playwright install --with-deps chromium
      - run: pytest
"""

LOG_NO_BROWSER = """Run pytest
============================= test session starts ==============================
platform linux -- Python 3.12.4, pytest-8.3.2
plugins: playwright-0.5.1, base-url-2.1.0, xdist-3.6.1
collected 42 items

tests/test_cart.py EEEEEEEE
==================================== ERRORS ====================================
______________ ERROR at setup of test_add_to_cart[chromium] ______________
playwright._impl._errors.Error: BrowserType.launch: Executable doesn't exist at
/home/runner/.cache/ms-playwright/chromium_headless_shell-1129/chrome-linux/headless_shell
╔═════════════════════════════════════════════════════════════════════════╗
║ Looks like Playwright was just installed or updated.                    ║
║ Please run the following command to download new browsers:              ║
║                                                                         ║
║     playwright install                                                  ║
╚═════════════════════════════════════════════════════════════════════════╝
=========================== short test summary info ============================
ERROR tests/test_cart.py::test_add_to_cart[chromium] - playwright._impl._errors.Error
...
======================== 42 errors in 3.18s ===================================
Error: Process completed with exit code 1."""

LOG_ASSERT = """Run pytest -n 4 --junitxml=reports/junit.xml
============================= test session starts ==============================
4 workers [118 items]
........................................................................ [ 61%]
...........F.................................s...                        [100%]
=================================== FAILURES ===================================
_____________________ test_order_total_with_delivery[chromium] _____________________
[gw2] linux -- Python 3.12.4
tests/test_checkout.py:58: in test_order_total_with_delivery
    expect(order.total).to_have_text("3 370 ₽")
E   AssertionError: Locator expected to have text '3 370 ₽'
E   Actual value: 2 980 ₽
E   Call log:
E     - Expect "to_have_text" with timeout 5000ms
E     - waiting for get_by_test_id("order-total")
E       9 × locator resolved to <dd id="order-total" data-testid="order-total">2 980 ₽</dd>
- generated xml file: /home/runner/work/shop/shop/reports/junit.xml -
=========================== short test summary info ============================
FAILED tests/test_checkout.py::test_order_total_with_delivery[chromium] - AssertionError
=================== 1 failed, 116 passed, 1 skipped in 41.27s ===================
Error: Process completed with exit code 1."""

LOG_FLAKY = """Ветка main, задача test, последние прогоны:

#1812  a41f9c2  ✗ failed  tests/test_catalog.py::test_search_by_name[chromium]
                          TimeoutError: Locator.click: Timeout 30000ms exceeded.
                          - waiting for get_by_role("button", name="В корзину")
                          - element is not stable
#1813  a41f9c2  ✓ passed  118 passed  (повторный запуск того же коммита)
#1814  a41f9c2  ✗ failed  tests/test_catalog.py::test_add_from_search[chromium]
                          TimeoutError: Locator.click: Timeout 30000ms exceeded.
                          - waiting for get_by_role("button", name="В корзину")
                          - element is not stable
#1815  7be31d0  ✗ failed  tests/test_orders.py::test_orders_page_lists_order[chromium]
                          AssertionError: Locator expected to contain text 'A-1001'
#1816  7be31d0  ✗ failed  tests/test_orders.py::test_orders_page_lists_order[chromium]
                          AssertionError: Locator expected to contain text 'A-1001'
                          (повторный запуск того же коммита)

7be31d0 — «orders: новая вёрстка списка заказов»."""

TASKS = (
    command("smoke", "Только smoke",
            "<p>На каждый push в CI гоняют быстрый набор. Запусти из папки <code>tests</code> только тесты "
            "с маркером <code>smoke</code>.</p>",
            "pytest tests -m smoke",
            "Маркеры выбирает <code>-m</code>, а папка — позиционный аргумент.",
            expect={"paths": ["tests"], "marker": ["smoke"]}),
    command("parallel-junit", "Параллельно и с отчётом",
            "<p>Регресс долгий. Запусти <code>tests</code> в <b>4 процесса</b> и сохрани отчёт JUnit в "
            "<code>reports/junit.xml</code> — его читает CI, чтобы показать упавшие тесты в интерфейсе.</p>",
            "pytest tests -n 4 --junitxml=reports/junit.xml",
            "Процессы — <code>-n</code> из pytest-xdist, отчёт — <code>--junitxml=путь</code>.",
            expect={"paths": ["tests"], "workers": ["4"], "junitxml": ["reports/junit.xml"]}),
    command("not-slow", "Без медленных и до первого падения",
            "<p>Перед пушем хочется быстро понять, всё ли в порядке: запусти все тесты, <b>кроме</b> помеченных "
            "<code>slow</code>, и останови прогон на первом же падении.</p>",
            'pytest -m "not slow" -x',
            "Выражение маркеров поддерживает <code>not</code>, <code>and</code>, <code>or</code> — возьми его в "
            "кавычки. Остановка на первом падении — <code>-x</code>.",
            expect={"marker": ["not slow"], "exitfirst": True}),
    command("keyword", "Тесты по имени",
            "<p>Запусти тесты, в имени которых есть <code>checkout</code>, кроме тех, где есть <code>slow</code>.</p>",
            'pytest -k "checkout and not slow"',
            "Фильтр по имени — <code>-k</code>, выражение такое же, как у <code>-m</code>.",
            expect={"keyword": ["checkout and not slow"]}),
    command("artifacts", "Что сохранить при падении",
            "<p>В CI нельзя посмотреть на браузер — смотрят на артефакты. Запусти тесты так, чтобы для "
            "<b>упавших</b> тестов сохранялись trace, скриншот и видео, а для прошедших — нет.</p>",
            "pytest --tracing retain-on-failure --screenshot only-on-failure --video retain-on-failure",
            "Флаги pytest-playwright: <code>--tracing</code> и <code>--video</code> принимают "
            "<code>retain-on-failure</code>, <code>--screenshot</code> — <code>only-on-failure</code>.",
            expect={"tracing": ["retain-on-failure"], "screenshot": ["only-on-failure"], "video": ["retain-on-failure"]}),
    command("staging-browsers", "Стенд и браузеры",
            "<p>Прогони тесты на стенде <code>https://staging.shop.example</code> сразу в Chromium и Firefox.</p>",
            "pytest --base-url https://staging.shop.example --browser chromium --browser firefox",
            "Адрес — <code>--base-url</code> (тогда <code>page.goto(\"/shop\")</code> пойдёт на стенд), браузеры — "
            "<code>--browser</code>, повторённый для каждого.",
            expect={"base_url": ["https://staging.shop.example", "https://staging.shop.example/"],
                    "browser": ["chromium", "firefox"]}),
    command("last-failed", "Перезапуск упавших",
            "<p>Регресс упал в 3 тестах из 400. Ты поправил тест — перезапусти <b>только упавшие в прошлый раз</b>.</p>",
            "pytest --lf",
            "pytest помнит упавшие тесты между запусками (кэш в <code>.pytest_cache</code>) — флаг "
            "<code>--lf</code> (<code>--last-failed</code>).",
            expect={"last_failed": True}),
    command("install-browser", "Браузер в CI",
            "<p>Машина CI чистая: на ней нет ни браузеров, ни их системных библиотек. Установи только Chromium "
            "вместе с зависимостями.</p>",
            "playwright install --with-deps chromium",
            "<code>playwright install</code> скачивает браузеры, <code>--with-deps</code> ставит системные пакеты, "
            "имя браузера ограничивает установку одним.",
            program="playwright", browsers=["chromium"]),
    workflow("wf-basic", "Первый workflow",
             "<p>Допиши <code>.github/workflows/tests.yml</code>: запуск на <code>push</code> и "
             "<code>pull_request</code>, машина <code>ubuntu-latest</code>, шаги по порядку — забрать код, поставить "
             "Python 3.12, зависимости из <code>requirements.txt</code>, Chromium с системными библиотеками и "
             "запустить pytest.</p>",
             "name: tests\n\non:\n  # TODO: когда запускать\n\njobs:\n  test:\n    runs-on: ubuntu-latest\n"
             "    steps:\n      - uses: actions/checkout@v4\n      # TODO: Python, зависимости, браузер, тесты\n",
             BASE_WORKFLOW,
             "Каждый шаг — элемент списка <code>steps</code>: <code>- uses: действие@версия</code> (с параметрами в "
             "<code>with:</code>) или <code>- run: команда</code>. События — <code>on: [push, pull_request]</code>.",
             wf_basic),
    workflow("wf-artifacts", "Артефакты упавших тестов",
             "<p>Тесты в CI падают, а понять почему нельзя. Сохраняй trace упавших тестов и выкладывай папку "
             "<code>test-results/</code> артефактом — <b>только когда тесты упали</b>.</p>",
             BASE_WORKFLOW + "      # TODO: выложить test-results/ артефактом\n",
             BASE_WORKFLOW.replace("- run: pytest\n", "- run: pytest --tracing retain-on-failure\n")
             + "      - uses: actions/upload-artifact@v4\n        if: failure()\n        with:\n"
               "          name: test-results\n          path: test-results/\n",
             "Шаг после упавшего по умолчанию не выполняется — поэтому <code>if: failure()</code>. Артефакт — "
             "<code>actions/upload-artifact@v4</code> с <code>with: name</code> и <code>path</code>. Скачанный "
             "trace открывается командой <code>playwright show-trace</code>.",
             wf_artifacts),
    workflow("wf-matrix", "Матрица браузеров",
             "<p>Тесты нужно гонять в Chromium и Firefox параллельно, двумя задачами. Сделай матрицу по "
             "<code>browser</code>; падение в одном браузере не должно отменять другой.</p>",
             BASE_WORKFLOW.replace("    runs-on: ubuntu-latest\n", "    runs-on: ubuntu-latest\n    # TODO: матрица\n"),
             BASE_WORKFLOW.replace("    runs-on: ubuntu-latest\n",
                                   "    runs-on: ubuntu-latest\n    strategy:\n      fail-fast: false\n      matrix:\n"
                                   "        browser: [chromium, firefox]\n")
             .replace("--with-deps chromium", "--with-deps ${{ matrix.browser }}")
             .replace("- run: pytest\n", "- run: pytest --browser ${{ matrix.browser }}\n"),
             "<code>strategy: → matrix: → browser: [chromium, firefox]</code> создаёт по задаче на значение, в шагах "
             "оно доступно как <code>${{ matrix.browser }}</code>. <code>fail-fast: false</code> — не отменять "
             "соседей при падении.",
             wf_matrix),
    workflow("wf-secrets", "Пароль из секретов",
             "<p>Тесты берут пароль тестового пользователя из переменной окружения <code>SHOP_PASSWORD</code>. "
             "Кто-то вписал его прямо в workflow — исправь: значение должно браться из секрета репозитория "
             "<code>SHOP_PASSWORD</code>.</p>",
             BASE_WORKFLOW.replace("      - run: pytest\n", "      - run: pytest\n        env:\n"
                                   "          SHOP_PASSWORD: playwright123\n"),
             BASE_WORKFLOW.replace("      - run: pytest\n", "      - run: pytest\n        env:\n"
                                   "          SHOP_PASSWORD: ${{ secrets.SHOP_PASSWORD }}\n"),
             "Секреты задаются в настройках репозитория (Settings → Secrets and variables → Actions) и подставляются "
             "выражением <code>${{ secrets.ИМЯ }}</code>; в логах GitHub их маскирует.",
             wf_secrets),
    workflow("wf-nightly", "Ночной регресс",
             "<p>Полный регресс не нужен на каждый push — его гоняют ночью. Запускай workflow по расписанию "
             "каждый день в <b>03:00 UTC</b> и вручную кнопкой; тесты — параллельно по числу ядер.</p>",
             BASE_WORKFLOW.replace("on: [push, pull_request]\n", "on:\n  # TODO: расписание и ручной запуск\n"),
             BASE_WORKFLOW.replace("on: [push, pull_request]\n",
                                   "on:\n  schedule:\n    - cron: \"0 3 * * *\"\n  workflow_dispatch:\n")
             .replace("- run: pytest\n", "- run: pytest -n auto\n"),
             "<code>schedule:</code> — список <code>- cron: \"мин час день месяц день_недели\"</code>, время в UTC. "
             "Ручной запуск — пустой ключ <code>workflow_dispatch:</code>. Параллельно — <code>pytest -n auto</code>.",
             wf_nightly),
    answer("log-browser", "Упало до тестов",
           "<p>Все 42 теста упали с ошибкой ещё на подготовке. Какой команды не хватает в workflow перед pytest? "
           "Введи команду.</p>",
           LOG_NO_BROWSER,
           ["playwright install", "python -m playwright install", "playwright install --with-deps",
            "playwright install chromium", "playwright install --with-deps chromium",
            "python -m playwright install --with-deps chromium", "python -m playwright install chromium",
            "python -m playwright install --with-deps"],
           "Прочитай рамку в логе: Playwright прямо пишет, что запустить. <code>E</code> (error) вместо "
           "<code>F</code> (failed) — тест упал на подготовке, до своих проверок.",
           wrong="Ищи в логе подсказку самого Playwright — в рамке."),
    answer("log-failed-test", "Какой тест упал",
           "<p>Прогон красный. Введи <b>имя функции</b> упавшего теста — с него начинается разбор.</p>",
           LOG_ASSERT,
           ["test_order_total_with_delivery", "test_order_total_with_delivery[chromium]"],
           "Строки <code>FAILED</code> в «short test summary info» — список упавших. Имя функции — после "
           "<code>::</code>, без параметров в скобках.",
           wrong="Это не имя упавшей функции. Посмотри секцию FAILURES или строку FAILED в конце лога."),
    answer("log-flaky-vs-bug", "Флейк или баг",
           "<p>Ниже — пять прогонов. В одном случае тест нестабилен (флейк), а в другом сломан реальной правкой. "
           "Введи <b>имя функции</b> теста, который упал из-за изменения кода, а не случайно.</p>",
           LOG_FLAKY,
           ["test_orders_page_lists_order", "test_orders_page_lists_order[chromium]"],
           "Флейк — падает то там, то тут на одном и том же коммите. Баг — падает стабильно, начиная с "
           "определённого коммита. Посмотри, после какого коммита начались одинаковые падения.",
           wrong="Этот тест падал на том же коммите, на котором прогон бывал и зелёным, — похоже на флейк."),
    workflow("wf-allure", "Отчёт Allure с историей",
             "<p>Нужен отчёт Allure с <b>историей прогонов</b> (тренды, флейки) и на зелёных, и на красных прогонах. "
             "Отчёт публикуется в ветку <code>gh-pages</code>; там же лежит прошлый отчёт с папкой "
             "<code>history</code>. Допиши шаги после pytest.</p>",
             BASE_WORKFLOW.replace("- run: pytest\n", "- run: pytest --alluredir allure-results\n")
             + "      # TODO: забрать прошлый отчёт из gh-pages, положить history в результаты,\n"
               "      # сгенерировать отчёт и опубликовать его в gh-pages\n",
             BASE_WORKFLOW.replace("- run: pytest\n", "- run: pytest --alluredir allure-results\n")
             + "      - uses: actions/checkout@v4\n        if: always()\n        continue-on-error: true\n"
               "        with:\n          ref: gh-pages\n          path: gh-pages\n"
               "      - run: cp -r gh-pages/history allure-results/ || true\n        if: always()\n"
               "      - run: npm install -g allure-commandline\n        if: always()\n"
               "      - run: allure generate allure-results -o allure-report --clean\n        if: always()\n"
               "      - uses: peaceiris/actions-gh-pages@v4\n        if: always()\n        with:\n"
               "          github_token: ${{ secrets.GITHUB_TOKEN }}\n          publish_branch: gh-pages\n"
               "          publish_dir: allure-report\n",
             "Порядок: прошлый отчёт (второй <code>actions/checkout</code> с <code>ref: gh-pages</code>) → "
             "<code>cp -r gh-pages/history allure-results/</code> → Allure CLI → <code>allure generate</code> → "
             "<code>peaceiris/actions-gh-pages</code>. У всех шагов после pytest — <code>if: always()</code>; "
             "у checkout gh-pages ещё <code>continue-on-error: true</code>: при первом запуске ветки нет.",
             wf_allure),
)
