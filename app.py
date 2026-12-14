"""AQA Lab — тренажёр локаторов и Playwright.

Запуск: python app.py  ->  

Переменная окружения LAB_MUTANT="<slug>:<мутант>" включает другую версию
одной песочницы — так verify.py проверяет тесты (см. missions.py).
"""

import ast
import hashlib
import hmac
import itertools
import json
import os
import random
import secrets
import shutil
import subprocess
import sys
import threading
import time
import uuid
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse

from flask import Flask, Response, abort, jsonify, make_response, render_template, request, send_from_directory, url_for
from flask_sock import Sock
from jinja2 import TemplateNotFound
from markupsafe import Markup

import api_shop
from completions import completion_data
from missions import CATEGORIES, MISSIONS, MISSIONS_BY_SLUG, TRACKS, TRACKS_BY_ID
from qa_course import AQA_QUIZZES, QUIZZES, QUIZZES_BY_SLUG, TOPICS_BY_ID
from qa_theory import THEORY
import locator_lab
import code_lab
import lab_db
import regex_lab
import review
import sql_lab

BASE_DIR = Path(__file__).resolve().parent
# В Docker прогресс хранится в примонтированной папке (LAB_DATA_DIR), локально — рядом с app.py
DATA_DIR = Path(os.environ.get("LAB_DATA_DIR", BASE_DIR))
PROGRESS_FILE = DATA_DIR / "progress.json"
VERIFIED_FILE = DATA_DIR / "verified.json"
QA_PROGRESS_FILE = DATA_DIR / "qa_progress.json"
# Повторение ошибок: вопросы и задания, где ученик ошибся, со сроком следующего повторения (review.py)
REVIEW_FILE = DATA_DIR / "review.json"
# Видео последнего прогона каждой миссии: тест идёт в отдельном браузере, запись показывает, что он делал
RUNS_DIR = DATA_DIR / "runs"
# Тест трека Manual QA считается сданным от 80% верных ответов с первой попытки
QA_PASS_RATIO = 0.8
SOLUTIONS_DIR = BASE_DIR / "tests"
EXERCISES_DIR = BASE_DIR / "exercises"
# Сюда сохраняет код редактор на странице миссии: exercises/web/test_<миссия>.py
WEB_SOLUTIONS_DIR = EXERCISES_DIR / "web"
RUN_TIMEOUT = 180
MAX_CODE_SIZE = 100_000
# Запуск кода из редактора — это выполнение произвольного Python на сервере.
# По умолчанию разрешён только с этой же машины; в Docker порт публикуется
# только на localhost хоста, и проверка адреса отключается (LAB_ALLOW_REMOTE_RUN=1).
ALLOW_REMOTE_RUN = os.environ.get("LAB_ALLOW_REMOTE_RUN") == "1"
# Без дисплея (Docker) браузер можно запускать только headless
HEADLESS_ONLY = os.environ.get("LAB_HEADLESS_ONLY") == "1"
# Запуск кода и сохранение решений доступны только когда сайт открыт как «свой»
# (loopback-адрес в строке браузера). Это гасит две атаки:
#  * DNS rebinding — чужой домен, указывающий на 127.0.0.1 (проверяем Host);
#  * CSRF — запрос, отправленный с чужой вкладки (проверяем Origin).
LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}
EXTRA_HOSTS = {h.strip() for h in os.environ.get("LAB_ALLOWED_HOSTS", "").split(",") if h.strip()}
ALLOWED_HOSTS = LOOPBACK_HOSTS | EXTRA_HOSTS

STARTER_TEMPLATE = '''import re

from playwright.sync_api import Page, expect


def {func}(page: Page):
    page.goto("/play/{slug}")

    # TODO: твой код здесь

    {check}
'''

BUG_STARTER_TEMPLATE = '''import re

from playwright.sync_api import Page, expect


def {func}(page: Page):
    page.goto("/play/{slug}")

    # TODO: проверь поведение страницы по спецификации из задания.
    # На текущей версии страницы этот тест должен УПАСТЬ — значит, баг найден.
    # Убедиться, что тест падает именно из-за бага: python verify.py {slug}
'''

# API-миссии: тест без браузера, отдельный HTTP-клиент Playwright
API_STARTER_TEMPLATE = '''import pytest
from playwright.sync_api import APIRequestContext, Playwright


@pytest.fixture
def api(playwright: Playwright, base_url: str):
    # HTTP-клиент без браузера: относительные пути считаются от base_url
    context = playwright.request.new_context(base_url=base_url)
    yield context
    context.dispose()


def {func}(api: APIRequestContext):
    # Документация API и консоль для пробных запросов — справа, в песочнице.
    # TODO: твои запросы и проверки
    response = api.get({request})
'''

# С какого запроса начинается шаблон API-миссии; по умолчанию — один товар
API_STARTER_REQUESTS = {
    "api-query-params": '"/api/shop/products", params={"category": "books"}',
    "api-pagination": '"/api/shop/products", params={"page": 1, "limit": 5}',
}

# Раздел Test Data & DB: тест ходит в ту же SQLite-базу, что и стенд
DB_STARTER_TEMPLATE = '''import re
import sqlite3
import uuid

import pytest
from playwright.sync_api import Page, expect


@pytest.fixture
def db(page: Page):
    # Путь к базе стенда отдаёт сам стенд; в настоящем проекте строка подключения приходит из конфигурации.
    # isolation_level=None — каждый запрос сразу фиксируется (autocommit), commit() не нужен.
    path = page.request.get("/api/db/info").json()["path"]
    conn = sqlite3.connect(path, timeout=15, isolation_level=None)
    conn.row_factory = sqlite3.Row  # строки как словари: row["email"]
    yield conn
    conn.close()


def {func}(page: Page, db: sqlite3.Connection):
    page.goto("/play/{slug}")

    # TODO: твой код здесь
'''

# Финальный проект: тест работает с витриной /shop, статуса миссии на ней нет — всё проверяют твои expect()
CAPSTONE_STARTER_TEMPLATE = '''import re

import pytest
from playwright.sync_api import Page, expect

# Требования к магазину — /shop/spec. Каждый этап проверяется по своему файлу:
# Page Object и фикстуры из прошлых этапов перенеси сюда.


def {func}(page: Page):
    page.goto("/shop")

    # TODO: твой код здесь
'''

# Последний этап — целый набор тестов в одном файле: verify.py запускает файл целиком
CAPSTONE_SUITE_TEMPLATE = '''import re

import pytest
from playwright.sync_api import Page, expect

# Регрессионный набор перед релизом: сколько угодно тестов в этом файле.
# verify.py запускает файл целиком на каждой версии магазина с багом — хотя бы один тест должен упасть.
# Требования — /shop/spec.


@pytest.mark.smoke
def test_smoke_login(page: Page):
    page.goto("/shop/login")

    # TODO: твой код здесь
'''

STATUS_CHECK = 'expect(page.get_by_test_id("mission-status")).to_have_attribute("data-status", "success")'

# Подпись идентификаторов прогноза (миссия har-replay): так сервер узнаёт свой
# старый ответ даже после перезапуска, ничего не храня.
FORECAST_KEY = b"aqa-lab-forecast"

_file_lock = threading.Lock()


def read_json(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    # Запись атомарна: несколько процессов (сервер + параллельные verify.py) пишут
    # один файл, и читатель не должен увидеть его наполовину записанным.
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def mark_solved(slug: str) -> None:
    with _file_lock:
        progress = read_json(PROGRESS_FILE)
        progress.setdefault(slug, datetime.now().isoformat(timespec="seconds"))
        write_json(PROGRESS_FILE, progress)


def _node_name(node: ast.stmt) -> str | None:
    if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
        return node.name
    if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
        return node.targets[0].id
    return None


def _used_names(node: ast.AST) -> set[str]:
    names = {n.id for n in ast.walk(node) if isinstance(n, ast.Name)}
    if isinstance(node, ast.FunctionDef):
        names |= {a.arg for a in node.args.args}  # фикстуры приходят параметрами
    return names


def _with_decorators(source: str, node: ast.stmt) -> str:
    decorators = "".join("@" + ast.get_source_segment(source, d) + "\n" for d in getattr(node, "decorator_list", []))
    return decorators + ast.get_source_segment(source, node)


def load_solutions(directory: Path = SOLUTIONS_DIR, expand_helper: bool = True,
                   with_imports: bool = False) -> dict[str, str]:
    """Достаёт исходники test_* функций из test_*.py, ключ — имя функции.

    Вместе с тестом берутся определения из того же файла, которыми он пользуется
    (Page Object классы, фикстуры, константы), — чтобы решение было полным.
    with_imports добавляет импорты файла (нужно для редактора: код должен запускаться).
    Хелпер assert_passed(page) разворачивается в полную проверку статуса,
    чтобы решение можно было скопировать в свой файл как есть.
    """
    solutions = {}
    pattern = "test_*.py" if directory == SOLUTIONS_DIR else "**/test_*.py"
    # Свежий файл идёт позже и перекрывает старый с тем же тестом — так на странице
    # миссии видно последнее решение (своё из IDE или из редактора на сайте).
    for path in sorted(directory.glob(pattern), key=lambda p: p.stat().st_mtime):
        try:
            source = path.read_text(encoding="utf-8")
            tree = ast.parse(source)
        except (SyntaxError, UnicodeDecodeError, OSError):
            continue  # чужой файл не в UTF-8 или с ошибкой не должен ронять страницу
        helpers = {name: node for node in tree.body
                   if (name := _node_name(node)) and not name.startswith("test_") and name != "assert_passed"}
        imports = [ast.get_source_segment(source, n) for n in tree.body
                   if isinstance(n, (ast.Import, ast.ImportFrom))]
        for node in tree.body:
            if not (isinstance(node, ast.FunctionDef) and node.name.startswith("test_")):
                continue
            needed, queue = set(), [node]
            while queue:
                for name in _used_names(queue.pop()) & helpers.keys() - needed:
                    needed.add(name)
                    queue.append(helpers[name])
            blocks = ([_with_decorators(source, n) for n in tree.body if _node_name(n) in needed]
                      + [_with_decorators(source, node)])
            parts = ["\n".join(imports)] * bool(with_imports and imports) + ["\n\n\n".join(blocks)]
            code = "\n\n\n".join(parts)
            if expand_helper:
                code = code.replace("assert_passed(page)", STATUS_CHECK)
            solutions[node.name] = code
    return solutions


def forecast_id(issued_ms: int) -> str:
    sig = hmac.new(FORECAST_KEY, str(issued_ms).encode(), hashlib.sha256).hexdigest()[:10]
    return f"{issued_ms}-{sig}"


def forecast_issued_at(fid: str) -> int | None:
    issued, _, sig = fid.partition("-")
    if not issued.isdigit() or not hmac.compare_digest(forecast_id(int(issued)), fid):
        return None
    return int(issued)


def solution_path(mission) -> Path:
    return WEB_SOLUTIONS_DIR / f"{mission.func_name}.py"


def suite_file(directory: Path, mission) -> Path | None:
    """Файл набора тестов миссии-«сьюта» (финальный этап проекта): самый свежий <func_name>.py в папке."""
    files = sorted(directory.rglob(f"{mission.func_name}.py"), key=lambda p: p.stat().st_mtime)
    return files[-1] if files else None


def suite_text(directory: Path, mission) -> str | None:
    path = suite_file(directory, mission)
    return path.read_text(encoding="utf-8") if path else None


def qa_score(quiz, record: dict) -> tuple[int, int]:
    """Результат теста трека: лучший балл, а у SQL-практикума — сколько заданий решено."""
    if quiz.tasks:
        return len(set(record.get("solved", {})) & {t.id for t in quiz.tasks}), len(quiz.tasks)
    return record["best"], record["total"]


def qa_summary(qa_progress: dict, quizzes: list = QUIZZES) -> dict:
    """Сколько тестов трека сдано (результат от QA_PASS_RATIO): Manual QA по умолчанию или AQA_QUIZZES."""
    slugs = {q.slug for q in quizzes}
    scores = {slug: qa_score(QUIZZES_BY_SLUG[slug], r) for slug, r in qa_progress.items() if slug in slugs}
    passed = {slug for slug, (done, total) in scores.items() if done >= QA_PASS_RATIO * total}
    return {"passed": passed, "total": len(quizzes), "scores": scores}


# Практикумы с кодом: страница qa/code.html, проверка — code_lab.check. Выполняется (в отдельном процессе)
# только код Python-практикума; команды и скрипты остальных лишь разбираются
CODE_LABS = ("python", "ci", "git", "postman", "linux", "manual")


def quiz_track(quiz) -> tuple[list, str, str]:
    """Трек теста: его список тестов, страница трека и название."""
    if quiz in AQA_QUIZZES:
        return AQA_QUIZZES, "aqa_index", "Теория AQA"
    return QUIZZES, "qa_index", "Manual QA"


def create_app() -> Flask:
    app = Flask(__name__)
    app.json.ensure_ascii = False
    # Поля в JSON — в том порядке, в каком их собрал код (как в справочнике API), а не по алфавиту
    app.json.sort_keys = False
    sock = Sock(app)

    mutant_slug, _, mutant_name = os.environ.get("LAB_MUTANT", "").partition(":")
    sessions: dict[str, str] = {}
    todos: list[dict] = []
    parts: dict[tuple[str, bool], set[str]] = {}
    verify_jobs: dict[str, dict] = {}
    # Живой показ прогона: браузер теста шлёт кадры экрана (conftest.py), страница миссии получает их по WebSocket
    live_runs: dict[str, dict] = {}
    live_changed = threading.Condition()
    run_locks: dict[str, threading.Lock] = {}

    chat_rooms: dict[str, list[dict]] = {}
    chat_cond = threading.Condition()

    board_lock = threading.Lock()
    board: list[dict] = []
    board_titles: set[str] = set()
    board_ids = itertools.count(1)

    def mutant_for(slug):
        return mutant_name if slug == mutant_slug else None

    def capstone_mutant():
        """Баг витрины /shop: его включает мутант любой миссии финального проекта."""
        return mutant_name if mutant_slug.startswith("capstone-") else None

    # Учебный API магазина; пока идёт прогон API-миссии из редактора, запросы теста пишутся в api_logs[slug]
    api_logs: dict[str, list] = {}
    api_shop.register(app, mutant_for, api_logs, capstone_mutant)
    lab_db.register(app, mutant_for, DATA_DIR / "lab.sqlite")

    def is_reference():
        return bool(request.headers.get("X-Lab-Reference"))

    def runner_forbidden():
        """Ответ 403, если запрос на запуск/сохранение кода небезопасен.

        Эти эндпоинты выполняют Python на сервере, поэтому защищаем их от:
         * DNS rebinding — в заголовке Host должен стоять свой же loopback-адрес;
         * CSRF — если есть Origin (кросс-доменный fetch), он должен совпадать;
         * запуска по сети — remote_addr должен быть loopback (кроме Docker).
        """
        host = request.host.rsplit(":", 1)[0].strip("[]")
        if host not in ALLOWED_HOSTS:
            return jsonify(error="Недопустимый Host — открой сайт по адресу http://127.0.0.1:5000"), 403
        origin = request.headers.get("Origin")
        if origin is not None and (urlparse(origin).hostname or "") not in ALLOWED_HOSTS:
            return jsonify(error="Запрос пришёл с другого сайта и отклонён"), 403
        if not (ALLOW_REMOTE_RUN or request.remote_addr in ("127.0.0.1", "::1")):
            return jsonify(error="Запуск тестов разрешён только с компьютера, где работает сайт"), 403
        return None

    def get_mission(slug):
        mission = MISSIONS_BY_SLUG.get(slug)
        if mission is None:
            abort(404)
        return mission

    def render_block(mission, block):
        """Рендерит один {% block %} из шаблона песочницы (бриф, подсказка)."""
        tmpl = app.jinja_env.get_template(f"playgrounds/{mission.slug}.html")
        if block not in tmpl.blocks:
            return ""
        ctx = tmpl.new_context({"mission": mission, "mutant": None})
        return Markup("".join(tmpl.blocks[block](ctx)))

    @app.context_processor
    def inject_globals():
        # review_due — сколько пора повторить: число в пункте «Повторение» верхнего меню
        due = sum(review.is_due(r, review.today()) for r in read_json(REVIEW_FILE).values())
        return {"missions_by_slug": MISSIONS_BY_SLUG, "tracks": TRACKS, "review_due": due}

    @app.after_request
    def mark_lab(resp):
        resp.headers["X-Lab"] = "1"  # маркер «это наша лаборатория» для conftest
        return resp

    # ---------- страницы ----------

    @app.get("/")
    def index():
        progress = read_json(PROGRESS_FILE)
        groups = [(c, [m for m in MISSIONS if m.category == c.id]) for c in CATEGORIES]
        return render_template("index.html", groups=groups, progress=progress,
                               verified=read_json(VERIFIED_FILE), total=len(MISSIONS),
                               qa=qa_summary(read_json(QA_PROGRESS_FILE)),
                               aqa=qa_summary(read_json(QA_PROGRESS_FILE), AQA_QUIZZES),
                               locator_ids=[level["id"] for level in locator_lab.load()["levels"]])

    # ---------- трек Manual QA ----------

    @app.get("/qa")
    def qa_index():
        qa_progress = read_json(QA_PROGRESS_FILE)
        return render_template("qa/index.html", quizzes=QUIZZES, topics=TOPICS_BY_ID,
                               results=qa_progress, qa=qa_summary(qa_progress), pass_ratio=QA_PASS_RATIO)

    @app.get("/aqa")
    def aqa_index():
        # Тот же движок тестов, что у Manual QA, свой список и своя страница
        qa_progress = read_json(QA_PROGRESS_FILE)
        return render_template("qa/aqa.html", quizzes=AQA_QUIZZES, topics=TOPICS_BY_ID,
                               results=qa_progress, qa=qa_summary(qa_progress, AQA_QUIZZES), pass_ratio=QA_PASS_RATIO)

    @app.get("/qa/<slug>")
    def qa_quiz(slug):
        quiz = QUIZZES_BY_SLUG.get(slug) or abort(404)
        track, track_endpoint, track_title = quiz_track(quiz)
        idx = track.index(quiz)
        record = read_json(QA_PROGRESS_FILE).get(slug)
        common = dict(quiz=quiz, topic=TOPICS_BY_ID[quiz.topic], pass_ratio=QA_PASS_RATIO, position=idx + 1,
                      total=len(track), next=track[idx + 1] if idx + 1 < len(track) else None,
                      track_url=url_for(track_endpoint), track_title=track_title)
        if quiz.lab in CODE_LABS:
            # Задания без эталонов и параметров проверки
            tasks = [t.public() for t in quiz.tasks]
            solved = [t["id"] for t in tasks if t["id"] in (record or {}).get("solved", {})]
            return render_template("qa/code.html", **common, tasks=tasks, solved=solved)
        if quiz.lab == "regex":
            # На страницу уходят видимые данные заданий — без эталонов и скрытых проверок
            tasks = [{"id": t.id, "title": t.title, "text": t.text, "hint": t.hint, "kind": t.kind,
                      "good": list(t.good), "bad": list(t.bad), "sample": t.sample} for t in quiz.tasks]
            solved = [t["id"] for t in tasks if t["id"] in (record or {}).get("solved", {})]
            return render_template("qa/regex.html", **common, tasks=tasks, solved=solved)
        if quiz.tasks:
            # На страницу уходят задания без эталонных решений
            tasks = [{"id": t.id, "title": t.title, "text": t.text, "hint": t.hint, "dml": bool(t.check)}
                     for t in quiz.tasks]
            solved = [t["id"] for t in tasks if t["id"] in (record or {}).get("solved", {})]
            schema = sql_lab.schema()
            # Таблицы и столбцы — для подсказок в редакторе запроса
            tables = {t["name"]: [c["name"] for c in t["columns"]] for t in schema}
            return render_template("qa/sql.html", **common, tasks=tasks, solved=solved, schema=schema, tables=tables)
        # На страницу уходят вопросы без правильных ответов
        questions = [{"id": q.id, "kind": q.kind, "text": q.text, "options": list(q.options),
                      "placeholder": q.placeholder} for q in quiz.questions]
        return render_template("qa/quiz.html", **common, questions=questions, result=record)

    @app.get("/qa/lab/<name>")
    def qa_lab(name):
        try:
            return render_template(f"qa/labs/{name}.html")
        except TemplateNotFound:
            abort(404)

    @app.get("/tracks/<track_id>")
    def track_page(track_id):
        track = TRACKS_BY_ID.get(track_id) or abort(404)
        return render_template("track.html", track=track, progress=read_json(PROGRESS_FILE),
                               verified=read_json(VERIFIED_FILE))

    @app.get("/cheatsheet")
    def cheatsheet():
        return render_template("cheatsheet.html")

    # ---------- собеседование и повторение ошибок (review.py) ----------

    def update_review(change):
        """Изменение списка повторения; запросы эталонных тестов (X-Lab-Reference) его не трогают."""
        if is_reference():
            return
        with _file_lock:
            data = read_json(REVIEW_FILE)
            change(data)
            write_json(REVIEW_FILE, data)

    def review_lab_task(slug, task_id, ok):
        """Задание практикума: ошибка — в повторение; решение в срок — следующий интервал."""
        key = review.task_key(slug, task_id)

        def change(data):
            if not ok:
                review.add_mistake(data, key, review.today())
            elif key in data and review.is_due(data[key], review.today()):
                review.record_answer(data, key, True, review.today())
        update_review(change)

    @app.get("/interview")
    def interview_page():
        return render_template("qa/interview.html", sizes=review.INTERVIEW_SIZES,
                               seconds=review.INTERVIEW_SECONDS_PER_QUESTION,
                               pool={track: sum(len(q.questions) for q in review.interview_pool(track))
                                     for track in review.INTERVIEW_TRACKS})

    @app.get("/api/interview/questions")
    def interview_questions():
        track = request.args.get("track", "all")
        count = request.args.get("count", type=int)
        if track not in review.INTERVIEW_TRACKS or count not in review.INTERVIEW_SIZES:
            abort(400)
        # Вопросы без ответов и объяснений: всё это приходит только в итоге
        questions = [review.public_question(q) for q in review.pick_questions(track, count)]
        return jsonify(questions=questions, seconds=count * review.INTERVIEW_SECONDS_PER_QUESTION)

    @app.post("/api/interview/finish")
    def interview_finish():
        data = request.get_json(silent=True)
        answers = data.get("answers") if isinstance(data, dict) else None
        if not isinstance(answers, list) or not 1 <= len(answers) <= max(review.INTERVIEW_SIZES):
            abort(400)
        qids = [a.get("qid") if isinstance(a, dict) else None for a in answers]
        if any(qid not in review.QUESTIONS_BY_ID for qid in qids) or len(set(qids)) != len(qids):
            abort(400)
        for a in answers:
            value = a.get("answer")
            if not (value is None or isinstance(value, (int, str, list))) or len(str(value)) > 500:
                abort(400)
        result = review.grade_interview(answers)

        def change(store):
            for item in result["items"]:
                if not item["correct"]:
                    review.add_mistake(store, review.question_key(item["id"]), review.today())
        update_review(change)
        return jsonify(result)

    @app.get("/review")
    def review_page():
        return render_template("qa/review.html", **review.overview(read_json(REVIEW_FILE), review.today()))

    @app.post("/api/review/answer")
    def review_answer():
        data = request.get_json(silent=True) or {}
        key = data.get("key")
        store = read_json(REVIEW_FILE)
        if not isinstance(key, str) or not key.startswith("q:") or key not in store:
            abort(404)
        question = review.QUESTIONS_BY_ID.get(key[2:]) or abort(404)
        if not review.is_due(store[key], review.today()):
            return jsonify(error="Срок повторения этого вопроса ещё не наступил"), 409
        result = review.verdict(question, data.get("answer"))
        if is_reference():
            return jsonify(**result, learned=False, due=store[key]["due"])
        with _file_lock:
            store = read_json(REVIEW_FILE)
            record = review.record_answer(store, key, result["correct"], review.today()) if key in store else None
            write_json(REVIEW_FILE, store)
        return jsonify(**result, learned=record is None, due=record["due"] if record else None)

    @app.get("/locators")
    def locators():
        # Прогресс тренажёра хранится в localStorage браузера, на сервере — только уровни
        return render_template("locators.html", **locator_lab.load())

    # ---------- витрина учебного магазина (финальный проект) ----------

    def shop_page(template, page, **ctx):
        return render_template(f"shop/{template}.html", page=page, bug=capstone_mutant(), **ctx)

    @app.get("/shop")
    def shop_catalog():
        return shop_page("catalog", "catalog")

    @app.get("/shop/login")
    def shop_login():
        return shop_page("login", "login")

    @app.get("/shop/cart")
    def shop_cart_page():
        return shop_page("cart", "cart")

    @app.get("/shop/checkout")
    def shop_checkout_page():
        return shop_page("checkout", "checkout")

    @app.get("/shop/orders")
    def shop_orders_page():
        return shop_page("orders", "orders")

    @app.get("/shop/orders/<int:order_id>")
    def shop_order_page(order_id):
        return shop_page("order", "order", order_id=order_id)

    @app.get("/shop/spec")
    def shop_spec():
        return shop_page("spec", "spec")

    @app.get("/missions/<slug>")
    def mission_page(slug):
        mission = get_mission(slug)
        idx = MISSIONS.index(mission)
        template = (BUG_STARTER_TEMPLATE if mission.kind == "bug"
                    else CAPSTONE_SUITE_TEMPLATE if mission.suite
                    else CAPSTONE_STARTER_TEMPLATE if mission.category == "capstone"
                    else DB_STARTER_TEMPLATE if mission.category == "data"
                    else STARTER_TEMPLATE if mission.browser else API_STARTER_TEMPLATE)
        in_tracks = [
            (t, t.slugs.index(slug), MISSIONS_BY_SLUG.get(t.slugs[t.slugs.index(slug) + 1])
             if t.slugs.index(slug) + 1 < len(t.slugs) else None)
            for t in TRACKS if slug in t.slugs
        ]
        starter = template.format(func=mission.func_name, slug=slug, check=STATUS_CHECK,
                                  request=API_STARTER_REQUESTS.get(slug, '"/api/shop/products/1"'))
        saved = solution_path(mission)
        # В редактор — сохранённый файл; иначе последнее решение из exercises/ (чтобы
        # «Запустить» не затёр его шаблоном); иначе стартовый шаблон.
        if saved.exists():
            editor_code = saved.read_text(encoding="utf-8")
        elif mission.suite:
            editor_code = suite_text(EXERCISES_DIR, mission) or starter
        else:
            editor_code = load_solutions(EXERCISES_DIR, expand_helper=False,
                                         with_imports=True).get(mission.func_name, starter)
        return render_template(
            "mission.html",
            mission=mission,
            category=next(c for c in CATEGORIES if c.id == mission.category),
            brief=render_block(mission, "brief"),
            hint=render_block(mission, "hint"),
            starter=starter,
            editor_code=editor_code,
            editor_path=saved.relative_to(BASE_DIR).as_posix(),
            editor_saved=saved.exists(),
            headless_only=HEADLESS_ONLY,
            solution=suite_text(SOLUTIONS_DIR, mission) if mission.suite else load_solutions().get(mission.func_name),
            user_solution=(suite_text(EXERCISES_DIR, mission) if mission.suite
                           else load_solutions(EXERCISES_DIR, expand_helper=False).get(mission.func_name)),
            preview_url=url_for("shop_catalog") if mission.category == "capstone" else None,
            solved_at=read_json(PROGRESS_FILE).get(slug),
            verification=read_json(VERIFIED_FILE).get(slug),
            in_tracks=in_tracks,
            prev=MISSIONS[idx - 1] if idx > 0 else None,
            next=MISSIONS[idx + 1] if idx + 1 < len(MISSIONS) else None,
        )

    @app.get("/play/<slug>")
    def playground(slug):
        return render_template(f"playgrounds/{slug}.html", mission=get_mission(slug), mutant=mutant_for(slug))

    @app.get("/play/<slug>/<page>")
    def playground_subpage(slug, page):
        mission = get_mission(slug)
        try:
            return render_template(f"playgrounds/{slug}__{page}.html", mission=mission, mutant=mutant_for(slug))
        except TemplateNotFound:
            abort(404)

    @app.get("/sw-offline.js")
    def service_worker():
        # Лежит в корне сайта, чтобы его scope мог покрыть /play/offline-sw
        resp = send_from_directory(app.static_folder, "sw-offline.js", mimetype="application/javascript")
        resp.headers["Cache-Control"] = "no-cache"
        return resp

    # ---------- прогресс и проверка ----------

    @app.get("/api/progress")
    def progress_list():
        return jsonify(read_json(PROGRESS_FILE))

    @app.post("/api/progress/<slug>")
    def progress_mark(slug):
        mission = get_mission(slug)
        # Миссии «найди баг», «почини тест» и миссии на assertions засчитывает только verify.py
        if is_reference() or mutant_slug or mission.verify_only:
            return jsonify(ok=True, counted=False)
        mark_solved(slug)
        return jsonify(ok=True, counted=True)

    @app.delete("/api/progress")
    def progress_reset():
        with _file_lock:
            write_json(PROGRESS_FILE, {})
            write_json(VERIFIED_FILE, {})
            write_json(QA_PROGRESS_FILE, {})
            write_json(REVIEW_FILE, {})
        parts.clear()
        return jsonify(ok=True)

    # ---------- трек Manual QA: проверка ответов и результаты ----------

    @app.post("/api/qa/<slug>/check")
    def qa_check(slug):
        quiz = QUIZZES_BY_SLUG.get(slug) or abort(404)
        data = request.get_json(silent=True) or {}
        question = next((q for q in quiz.questions if q.id == data.get("qid")), None) or abort(404)
        result = review.verdict(question, data.get("answer"))
        if not result["correct"]:
            update_review(lambda store: review.add_mistake(store, review.question_key(question.id), review.today()))
        return jsonify(result)

    @app.get("/api/qa/<slug>/theory")
    def qa_theory(slug):
        # Страница запрашивает теорию только после завершения теста, чтобы она не подсказывала ответы
        quiz = QUIZZES_BY_SLUG.get(slug) or abort(404)
        return jsonify(title=quiz.title, html=THEORY[slug])

    @app.get("/api/qa/progress")
    def qa_progress_list():
        return jsonify(read_json(QA_PROGRESS_FILE))

    @app.post("/api/qa/<slug>/result")
    def qa_result(slug):
        quiz = QUIZZES_BY_SLUG.get(slug)
        if quiz is None or quiz.tasks:  # практикум засчитывается по решённым заданиям, а не баллом
            abort(404)
        data = request.get_json(silent=True) or {}
        score, total = data.get("score"), len(quiz.questions)
        if not isinstance(score, int) or not 0 <= score <= total:
            return jsonify(error="score must be an integer from 0 to the number of questions"), 422
        if is_reference():
            return jsonify(best=score, total=total, saved=False)
        with _file_lock:
            results = read_json(QA_PROGRESS_FILE)
            previous = results.get(slug, {})
            results[slug] = {
                "best": max(score, previous.get("best", 0)),
                "last": score,
                "total": total,
                "attempts": previous.get("attempts", 0) + 1,
                "at": datetime.now().isoformat(timespec="seconds"),
            }
            write_json(QA_PROGRESS_FILE, results)
        return jsonify(best=results[slug]["best"], total=total, saved=True)

    # ---------- практикумы с заданиями: решённое задание идёт в зачёт ----------

    def lab_task(lab, slug, task_id):
        quiz = QUIZZES_BY_SLUG.get(slug)
        item = next((t for t in quiz.tasks if t.id == task_id), None) if quiz and quiz.lab == lab else None
        return item or abort(404)

    def save_solved(slug, task_id):
        if is_reference():
            return
        with _file_lock:
            results = read_json(QA_PROGRESS_FILE)
            # Запись старого формата (когда здесь был тест с вопросами) заменяется
            record = results.get(slug) if "solved" in results.get(slug, {}) else {"solved": {}}
            now = datetime.now().isoformat(timespec="seconds")
            record["solved"].setdefault(task_id, now)
            record["at"] = now
            results[slug] = record
            write_json(QA_PROGRESS_FILE, results)

    # ---------- SQL-практикумы: запросы выполняются на свежей учебной базе в памяти ----------

    def sql_task(slug, task_id):
        return lab_task("sql", slug, task_id)

    def read_sql():
        data = request.get_json(silent=True)
        if not isinstance(data, dict) or not isinstance(data.get("sql"), str):
            abort(400)
        if len(data["sql"]) > sql_lab.MAX_SQL_SIZE:
            abort(413)
        return data["sql"]

    @app.post("/api/sql/run")
    def sql_run():
        try:
            return jsonify(ok=True, **sql_lab.run(read_sql()))
        except sql_lab.SqlError as e:
            return jsonify(ok=False, error=str(e))

    @app.post("/api/sql/<slug>/<task_id>/check")
    def sql_check(slug, task_id):
        item = sql_task(slug, task_id)
        verdict = sql_lab.check(item, read_sql())
        if verdict["ok"]:
            save_solved(slug, task_id)
        review_lab_task(slug, task_id, verdict["ok"])
        return jsonify(verdict)

    @app.get("/api/sql/<slug>/<task_id>/solution")
    def sql_solution(slug, task_id):
        return jsonify(solution=sql_task(slug, task_id).solution)

    # ---------- регекс-практикум: паттерн выполняется в отдельном процессе с таймаутом ----------

    def read_pattern():
        data = request.get_json(silent=True)
        if not isinstance(data, dict) or not isinstance(data.get("pattern"), str)                 or not isinstance(data.get("replacement", ""), str):
            abort(400)
        return data["pattern"], data.get("replacement")

    @app.post("/api/regex/<slug>/<task_id>/run")
    def regex_run(slug, task_id):
        item = lab_task("regex", slug, task_id)
        try:
            return jsonify(ok=True, results=regex_lab.run(item, *read_pattern()))
        except regex_lab.RegexError as e:
            return jsonify(ok=False, error=str(e))

    @app.post("/api/regex/<slug>/<task_id>/check")
    def regex_check(slug, task_id):
        item = lab_task("regex", slug, task_id)
        verdict = regex_lab.check(item, *read_pattern())
        if verdict["ok"]:
            save_solved(slug, task_id)
        review_lab_task(slug, task_id, verdict["ok"])
        return jsonify(verdict)

    @app.get("/api/regex/<slug>/<task_id>/solution")
    def regex_solution(slug, task_id):
        item = lab_task("regex", slug, task_id)
        return jsonify(pattern=item.solution, replacement=item.replacement if item.kind == "replace" else None)

    # ---------- практикумы с кодом (Python, CI): проверка в code_lab.py ----------

    def code_task(slug, task_id):
        quiz = QUIZZES_BY_SLUG.get(slug)
        if quiz is None or quiz.lab not in CODE_LABS:
            abort(404)
        return quiz, lab_task(quiz.lab, slug, task_id)

    @app.post("/api/code/<slug>/<task_id>/check")
    def code_check(slug, task_id):
        quiz, item = code_task(slug, task_id)
        # Python-практикум выполняет код ученика — та же защита, что у запуска тестов из редактора
        if quiz.lab == "python" and (forbidden := runner_forbidden()):
            return forbidden
        data = request.get_json(silent=True)
        if not isinstance(data, dict) or not isinstance(data.get("answer"), str):
            abort(400)
        if len(data["answer"]) > code_lab.MAX_ANSWER_SIZE:
            abort(413)
        verdict = code_lab.check(item, data["answer"])
        if verdict["ok"]:
            save_solved(slug, task_id)
        review_lab_task(slug, task_id, verdict["ok"])
        return jsonify(verdict)

    @app.get("/api/code/<slug>/<task_id>/solution")
    def code_solution(slug, task_id):
        return jsonify(solution=code_task(slug, task_id)[1].solution)

    # --- стенд «найди ответ в DevTools» ---

    @app.get("/api/qa-lab/profile")
    def qa_lab_profile():
        return jsonify(id=42, name="Анна Тестова", email="anna@qa.lab", secret_code="QA-7731")

    @app.post("/api/qa-lab/order")
    def qa_lab_order():
        return jsonify(error="validation_error", field="phone", message="Поле phone обязательно"), 422

    @app.get("/api/qa-lab/catalog/<int:part>")
    def qa_lab_catalog(part):
        return jsonify(part=part, items=[f"Курс {part}.{i}" for i in range(1, 4)])

    @app.post("/api/parts/<slug>")
    def parts_mark(slug):
        """Миссии из нескольких тестов (параметризация): засчитываются, когда покрыты все части."""
        mission = get_mission(slug)
        data = request.get_json(force=True, silent=True) or {}
        try:
            total = int(data["total"])
        except (KeyError, TypeError, ValueError):
            return jsonify(error="part and total required"), 422
        covered = parts.setdefault((slug, is_reference()), set())
        covered.add(str(data.get("part")))
        complete = len(covered) >= total
        if complete and not is_reference() and not mutant_slug and not mission.verify_only:
            mark_solved(slug)
        return jsonify(covered=sorted(covered), total=int(data["total"]), complete=complete)

    # ---------- редактор: сохранение и запуск кода ----------

    def save_solution(mission, code) -> Path:
        path = solution_path(mission)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(code, encoding="utf-8", newline="\n")
        return path

    def read_payload():
        # Строго application/json: кросс-доменный fetch не поставит такой заголовок
        # без preflight, а preflight на этот сервер не пройдёт (нет CORS) — ещё один
        # барьер против CSRF поверх проверки Origin.
        if not request.is_json:
            abort(415)
        data = request.get_json(silent=True)
        if not isinstance(data, dict) or not isinstance(data.get("code"), str):
            abort(400)
        if len(data["code"]) > MAX_CODE_SIZE:
            abort(413)
        return data

    @app.get("/api/completions")
    def completions():
        # Словарь меняется только вместе с версией Playwright — браузер перепроверяет его по ETag
        resp = jsonify(completion_data())
        resp.add_etag()
        resp.cache_control.no_cache = True
        return resp.make_conditional(request)

    @app.put("/api/solution/<slug>")
    def solution_save(slug):
        mission = get_mission(slug)
        if forbidden := runner_forbidden():
            return forbidden
        path = save_solution(mission, read_payload()["code"])
        return jsonify(ok=True, path=path.relative_to(BASE_DIR).as_posix())

    @app.post("/api/run/<slug>")
    def solution_run(slug):
        mission = get_mission(slug)
        if forbidden := runner_forbidden():
            return forbidden
        data = read_payload()
        code = data["code"]
        headed = bool(data.get("headed")) and not HEADLESS_ONLY
        lock = run_locks.setdefault(slug, threading.Lock())
        if not lock.acquire(blocking=False):
            return jsonify(error="Тест этой миссии уже выполняется — дождись результата"), 409
        try:
            path = save_solution(mission, code)
            # Тест ходит в этот же сервер: прогресс засчитывается как при обычном запуске pytest
            cmd = [sys.executable, "-m", "pytest", path.relative_to(BASE_DIR).as_posix(),
                   "-q", "--tb=short", "--color=no", "-p", "no:cacheprovider",
                   "--base-url", request.host_url.rstrip("/")]
            if headed or data.get("slow"):
                cmd += ["--slowmo", "300"]
            if headed:
                cmd += ["--headed"]
            videos = RUNS_DIR / slug
            shutil.rmtree(videos, ignore_errors=True)
            cmd += ["--video", "on", "--output", str(videos)]
            token = secrets.token_hex(16)
            if mission.category == "api":
                api_logs[slug] = []
            with live_changed:
                live_runs[slug] = {"token": token, "frame": None, "seq": 0, "done": False}
                live_changed.notify_all()
            env = {**os.environ, "PYTHONIOENCODING": "utf-8", "LAB_MUTANT": "",
                   "LAB_LIVE_URL": f"{request.host_url}api/live/{slug}/frame", "LAB_LIVE_TOKEN": token}
            started = time.time()
            try:
                proc = subprocess.run(cmd, cwd=BASE_DIR, env=env, capture_output=True, text=True,
                                      encoding="utf-8", errors="replace", timeout=RUN_TIMEOUT)
                exit_code, output = proc.returncode, (proc.stdout + proc.stderr).strip()
            except subprocess.TimeoutExpired:
                exit_code, output = -1, f"Тест не уложился в {RUN_TIMEOUT} секунд и был остановлен."
            return jsonify(
                exit_code=exit_code,
                output=output[-20_000:],
                duration=round(time.time() - started, 1),
                path=path.relative_to(BASE_DIR).as_posix(),
                solved=slug in read_json(PROGRESS_FILE),
                videos=run_videos(slug),
                api_log=api_logs.get(slug),
            )
        finally:
            api_logs.pop(slug, None)
            with live_changed:
                if slug in live_runs:
                    live_runs[slug]["done"] = True
                live_changed.notify_all()
            lock.release()

    @app.post("/api/live/<slug>/frame")
    def live_frame(slug):
        # Кадры шлёт только запущенный нами pytest: он знает одноразовый токен прогона
        run = live_runs.get(slug)
        token = request.headers.get("X-Live-Token", "")
        if not run or run["done"] or not hmac.compare_digest(token, run["token"]):
            return jsonify(error="no active run"), 403
        frame = request.get_data()
        if not frame or len(frame) > 2_000_000:
            return jsonify(error="bad frame"), 400
        with live_changed:
            run["frame"], run["seq"] = frame, run["seq"] + 1
            live_changed.notify_all()
        return "", 204

    @sock.route("/ws/live/<slug>")
    def ws_live(ws, slug):
        """Транслирует кадры текущего (или следующего, если ещё не начался) прогона миссии."""
        get_mission(slug)
        if runner_forbidden():
            return
        deadline = time.time() + 15
        with live_changed:
            # Ждём активный прогон: страница подключается чуть раньше, чем сервер его создаст
            while not (slug in live_runs and not live_runs[slug]["done"]):
                if not live_changed.wait(timeout=max(0.0, deadline - time.time())):
                    return
            run, sent = live_runs[slug], 0
        while True:
            with live_changed:
                while run["seq"] == sent and not run["done"]:
                    live_changed.wait(timeout=1)
                frame, sent, done = run["frame"], run["seq"], run["done"]
            if frame is not None and sent:
                ws.send(frame)
            if done:
                return

    def run_videos(slug: str) -> list[str]:
        """Адреса видео последнего прогона: по одному на каждую страницу, которую открыл тест."""
        folder = RUNS_DIR / slug
        files = sorted(folder.rglob("*.webm"), key=lambda f: f.stat().st_mtime) if folder.is_dir() else []
        stamp = int(time.time())
        return [f"/api/run/{slug}/video/{f.relative_to(folder).as_posix()}?t={stamp}" for f in files]

    @app.get("/api/run/<slug>/video/<path:name>")
    def solution_video(slug, name):
        get_mission(slug)
        if not name.endswith(".webm"):
            abort(404)
        response = send_from_directory(RUNS_DIR / slug, name, mimetype="video/webm")
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.post("/api/verify/<slug>")
    def verify_start(slug):
        mission = get_mission(slug)
        if forbidden := runner_forbidden():
            return forbidden
        if not mission.verifiable:
            return jsonify(error="У этой миссии нет проверки verify.py"), 400
        job = verify_jobs.get(slug)
        if job and job["state"] == "running":
            return jsonify(job), 202
        job = {"state": "running", "started": time.time(), "result": None}
        verify_jobs[slug] = job

        def run():
            proc = subprocess.run(
                [sys.executable, str(BASE_DIR / "verify.py"), slug, "--json"],
                cwd=BASE_DIR, capture_output=True, text=True, encoding="utf-8", errors="replace",
            )
            lines = proc.stdout.strip().splitlines()
            try:
                job["result"] = json.loads(lines[-1])
            except (IndexError, json.JSONDecodeError):
                job["result"] = {"error": (proc.stdout + proc.stderr)[-3000:]}
            job["state"] = "done"

        threading.Thread(target=run, daemon=True).start()
        return jsonify(job), 202

    @app.get("/api/verify/<slug>")
    def verify_status(slug):
        get_mission(slug)
        return jsonify(verify_jobs.get(slug, {"state": "idle"}))

    # ---------- учебные API ----------

    @app.post("/api/analytics/track")
    def analytics_track():
        return "", 204

    @app.post("/api/feedback")
    def feedback():
        return "", 204

    @app.get("/api/users")
    def api_users():
        users = [
            {"id": 1, "name": "Алиса", "role": "QA Lead"},
            {"id": 2, "name": "Борис", "role": "Developer"},
            {"id": 3, "name": "Вера", "role": "AQA Engineer"},
        ]
        if mutant_for("api-assertions") == "users-2":
            users = users[:2]
        return jsonify(users)

    @app.get("/api/products")
    def api_products():
        return jsonify([
            {"id": 1, "name": "Механическая клавиатура", "price": 7490},
            {"id": 2, "name": "Мышь беспроводная", "price": 2190},
            {"id": 3, "name": "Монитор 27\"", "price": 24990},
        ])

    @app.get("/api/orders")
    def api_orders():
        return jsonify([
            {"id": 1001, "title": "Книга «Чистый код»", "status": "Доставлен"},
            {"id": 1002, "title": "Наушники", "status": "В пути"},
        ])

    @app.get("/api/articles")
    def api_articles():
        return jsonify([
            {"id": 1, "title": "Локаторы, которые не ломаются"},
            {"id": 2, "title": "Почему sleep — зло"},
            {"id": 3, "title": "Моки в Playwright за 5 минут"},
        ])

    @app.get("/api/profile")
    def api_profile():
        request_id = uuid.uuid4().hex
        resp = jsonify({"name": "Гость", "plan": "free", "request_id": request_id})
        resp.headers["X-Request-Id"] = request_id
        return resp

    @app.get("/api/search")
    def api_search():
        q = request.args.get("q", "").strip().lower()
        items = ["Playwright", "pytest", "Selenium", "Python", "Postman", "Allure"]
        resp = jsonify([i for i in items if q in i.lower()])
        resp.headers["X-Lab-Query"] = q
        return resp

    @app.get("/api/rates")
    def api_rates():
        time.sleep(random.uniform(0.8, 1.6))
        return jsonify({"currency": "USD", "rate": round(random.uniform(80, 99), 2)})

    @app.get("/api/widgets/<int:n>")
    def api_widget(n):
        time.sleep(0.4 + 0.3 * n)
        return jsonify({"id": n, "value": random.randint(100, 999)})

    @app.get("/api/secret")
    def api_secret():
        if request.headers.get("Authorization") != "Bearer lab-token":
            return jsonify(error="unauthorized"), 401
        return jsonify(code="LAB-" + secrets.token_hex(3).upper())

    @app.post("/api/login")
    def api_login():
        data = request.get_json(force=True)
        if data.get("username") != "student" or data.get("password") != "playwright123":
            return jsonify(error="Неверный логин или пароль"), 401
        token = secrets.token_hex(16)
        sessions[token] = data["username"]
        resp = jsonify(ok=True)
        resp.set_cookie("lab_session", token, httponly=True, samesite="Lax")
        return resp

    @app.get("/api/me")
    def api_me():
        user = sessions.get(request.cookies.get("lab_session", ""))
        if not user:
            return jsonify(error="unauthorized"), 401
        return jsonify(username=user)

    @app.post("/api/logout")
    def api_logout():
        sessions.pop(request.cookies.get("lab_session", ""), None)
        resp = jsonify(ok=True)
        resp.delete_cookie("lab_session")
        return resp

    @app.get("/api/todos")
    def api_todos():
        return jsonify(todos)

    @app.post("/api/todos")
    def api_todo_create():
        data = request.get_json(force=True, silent=True) or {}
        title = str(data.get("title", "")).strip()
        if not title:
            return jsonify(error="title is required"), 422
        mutant = mutant_for("api-assertions")
        todo = {"id": len(todos) + 1, "title": title, "done": mutant == "done-true"}
        todos.append(todo)
        resp = make_response(jsonify(todo), 200 if mutant == "status-200" else 201)
        resp.set_cookie("lab_todo", str(todo["id"]), samesite="Lax")
        return resp

    # --- har-replay ---

    @app.get("/api/forecast")
    def api_forecast():
        return jsonify(id=forecast_id(int(time.time() * 1000)), city="Казань",
                       temp=random.randint(-15, 25), condition=random.choice(["Ясно", "Облачно", "Снег", "Дождь"]))

    @app.get("/api/forecast/check")
    def api_forecast_check():
        issued = forecast_issued_at(request.args.get("id", ""))
        try:
            since = float(request.args.get("since", 0))
        except ValueError:
            since = 0.0
        # Ответ «из HAR» — это прогноз, выданный сервером раньше, чем загрузилась страница
        return jsonify(replayed=issued is not None and issued < since)

    # --- isolation: общая доска, по которой «ходят коллеги» ---

    def board_noise():
        if random.random() < 0.4:
            n = next(board_ids)
            board.append({"id": n, "title": f"Задача коллеги #{n}", "mine": False})
        colleagues = [c for c in board if not c["mine"]]
        if colleagues and random.random() < 0.3:
            board.remove(random.choice(colleagues))

    @app.get("/api/board")
    def api_board():
        with board_lock:
            board_noise()
            return jsonify([{"id": c["id"], "title": c["title"]} for c in board])

    @app.post("/api/board")
    def api_board_create():
        title = str((request.get_json(force=True, silent=True) or {}).get("title", "")).strip()
        if not title:
            return jsonify(error="Название обязательно"), 422
        with board_lock:
            if title in board_titles:
                return jsonify(error="Карточка с таким названием уже создавалась — используй уникальные данные"), 409
            board_titles.add(title)
            card = {"id": next(board_ids), "title": title, "mine": True}
            board.append(card)
        return jsonify(id=card["id"], title=title), 201

    @app.delete("/api/board/<int:card_id>")
    def api_board_delete(card_id):
        with board_lock:
            for card in board:
                if card["id"] == card_id:
                    board.remove(card)
                    return "", 204
        return jsonify(error="not found"), 404

    # --- multi-user-chat: Server-Sent Events ---

    @app.post("/api/chat/send")
    def chat_send():
        data = request.get_json(force=True)
        room = str(data.get("room", ""))[:64]
        message = {"author": str(data.get("author", ""))[:40], "text": str(data.get("text", ""))[:500]}
        with chat_cond:
            chat_rooms.setdefault(room, []).append(message)
            chat_cond.notify_all()
        return jsonify(ok=True)

    @app.get("/api/chat/stream")
    def chat_stream():
        room = request.args.get("room", "")[:64]

        def events():
            sent = 0
            yield "retry: 1000\n\n"
            while True:
                with chat_cond:
                    if len(chat_rooms.get(room, [])) <= sent:
                        chat_cond.wait(timeout=10)
                    new = chat_rooms.get(room, [])[sent:]
                sent += len(new)
                for message in new:
                    yield f"data: {json.dumps(message, ensure_ascii=False)}\n\n"
                if not new:
                    yield ": ping\n\n"

        return Response(events(), mimetype="text/event-stream", headers={"Cache-Control": "no-cache"})

    # --- websocket: котировки ---

    @sock.route("/ws/quotes")
    def ws_quotes(ws):
        prices = {"PWRT": 1250.0, "PYTS": 830.0, "SELN": 410.0}
        try:
            request_data = json.loads(ws.receive(timeout=10) or "{}")
        except json.JSONDecodeError:
            request_data = {}
        symbol = request_data.get("subscribe")
        if symbol not in prices:
            ws.send(json.dumps({"error": "unknown symbol", "symbol": symbol}))
            return
        price = prices[symbol]
        while True:
            price = round(max(1.0, price + random.uniform(-5, 5)), 2)
            ws.send(json.dumps({"symbol": symbol, "price": price}))
            time.sleep(0.5)

    return app


if __name__ == "__main__":
    create_app().run(
        host=os.environ.get("LAB_HOST", "127.0.0.1"),
        port=int(os.environ.get("LAB_PORT", "5000")),
        debug=os.environ.get("LAB_DEBUG", "1") == "1",
        threaded=True,
        # Автоперезагрузка не должна срабатывать на решения: редактор сохраняет их
        # прямо во время запроса «Запустить», и перезапуск оборвал бы этот запрос
        exclude_patterns=["*exercises*", "*tests*", "*test-results*", "*__snapshots__*"],
    )
