"""Практикумы с кодом трека «Теория AQA»: Python (py_lab.py) и CI/CD (ci_lab.py).

Эталон каждого задания проходит, заготовка — нет; типичные ошибки получают понятные сообщения;
разбор YAML и команд; страница не выдаёт эталоны; прогресс сохраняется и не трогает чужое."""

import json

import pytest
from playwright.sync_api import Page, expect

import app as lab
import ci_lab
import py_lab
from code_lab import check
from qa_course import QUIZZES_BY_SLUG

LABS = {"aqa-python-lab": py_lab.TASKS, "aqa-ci-lab": ci_lab.TASKS}
PY = {t.id: t for t in py_lab.TASKS}
CI = {t.id: t for t in ci_lab.TASKS}
REFERENCE = {"X-Lab-Reference": "1"}  # прогоны тестов не идут в зачёт ученика


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(lab, "QA_PROGRESS_FILE", tmp_path / "qa_progress.json")
    return lab.create_app().test_client()


@pytest.mark.parametrize("task", [*py_lab.TASKS, *ci_lab.TASKS], ids=lambda t: t.id)
def test_reference_passes_and_starter_fails(task):
    assert check(task, task.solution)["ok"], check(task, task.solution)
    assert not check(task, task.starter or "pytest")["ok"]


def test_labs_are_in_aqa_track():
    for slug, tasks in LABS.items():
        quiz = QUIZZES_BY_SLUG[slug]
        assert quiz.tasks == tasks and quiz.lab in lab.CODE_LABS
    ids = [t.id for tasks in LABS.values() for t in tasks]
    assert len(ids) == len(set(ids))


# ---------- Python ----------

def test_python_reports_failed_case():
    # Подогнано под пример: проходит видимый случай, но не скрытый
    verdict = check(PY["pick"], 'def pick(data, keys):\n    return {k: data[k] for k in keys}\n')
    assert not verdict["ok"] and "скрытая проверка" in verdict["message"]
    assert verdict["call"] == 'pick({"id": 1}, ["id", "name"])' and verdict["actual"].startswith("исключение KeyError")

    verdict = check(PY["parse-price"], "def parse_price(text):\n    return text\n")
    assert verdict["message"] == "Пример из задания не проходит." and verdict["expected"] == "1490"
    assert verdict["actual"] == "'1 490 ₽'"


def test_python_errors_are_readable():
    assert "Синтаксическая ошибка в строке 2" in check(PY["pick"], "def pick(data, keys):\nreturn 1\n")["error"]
    assert "Не нашёл pick" in check(PY["pick"], "def choose(data, keys):\n    return {}\n")["error"]
    assert "дольше" in check(PY["pick"], "def pick(data, keys):\n    while True:\n        pass\n")["error"]
    assert "ещё до проверок" in check(PY["pick"], "raise SystemExit(0)\n")["error"]
    # print в решении не ломает ответ процесса проверки
    printing = "def pick(data, keys):\n    print('debug', data)\n    return {k: data[k] for k in keys if k in data}\n"
    assert check(PY["pick"], printing)["ok"]
    # исключение вместо значения и значение вместо исключения
    verdict = check(PY["pages-count"], "def pages_count(total, limit):\n    return -(-total // max(limit, 1))\n")
    assert verdict["expected"] == "исключение ValueError" and verdict["actual"] == "10"


def test_python_runs_isolated_from_project(tmp_path):
    # Процесс проверки запускается не в папке проекта: относительные пути не видят файлы сайта
    code = "import os\n\ndef pick(data, keys):\n    return {'cwd': os.path.exists('app.py')}\n"
    assert check(PY["pick"], code)["actual"] == "{'cwd': False}"


# ---------- команды ----------

@pytest.mark.parametrize(("task", "answer"), [
    ("smoke", "python -m pytest -msmoke ./tests/"),
    ("parallel-junit", "pytest --junit-xml reports/junit.xml tests -n4 -v"),
    ("not-slow", "pytest --exitfirst -m 'not  slow'"),
    ("staging-browsers", "pytest --browser firefox --browser=chromium --base-url=https://staging.shop.example/"),
    ("install-browser", "python -m playwright install chromium --with-deps"),
])
def test_command_equivalent_forms(task, answer):
    assert check(CI[task], answer)["ok"], check(CI[task], answer)


@pytest.mark.parametrize(("task", "answer", "message"), [
    ("smoke", "pytest -m smoke", "Запускать нужно tests"),
    ("smoke", "pytest tests -m smoke -x", "Лишнее для этой задачи: остановка на первом падении (-x)."),
    ("smoke", "pytest tests -m regression", "маркеры (-m): значение «regression» не подходит"),
    ("parallel-junit", "pytest tests -n 4", "Не хватает: отчёт JUnit (--junitxml)."),
    ("last-failed", "pytest --lf tests", "Путь здесь не нужен"),
    ("staging-browsers", "pytest --base-url https://staging.shop.example --browser chromium",
     "нужно chromium, firefox"),
    ("install-browser", "playwright install chromium", "--with-deps"),
    ("install-browser", "playwright install --with-deps", "Ставить нужно только chromium"),
])
def test_command_mistakes(task, answer, message):
    verdict = check(CI[task], answer)
    assert not verdict["ok"] and message in verdict["message"], verdict


@pytest.mark.parametrize(("answer", "error"), [
    ("pytest --headless", "Флаг --headless не знаю"),
    ("pytest -m", "После -m нужно значение"),
    ("pytest -m 'smoke", "незакрытая кавычка"),
    ("npm test", "должна начинаться с pytest"),
    ("pytest -m smoke -m slow", "указан дважды"),
])
def test_command_errors(answer, error):
    assert error in check(CI["smoke"], answer)["error"]


def test_commands_are_never_executed(tmp_path):
    marker = tmp_path / "pwned"
    assert not check(CI["smoke"], f"pytest tests -m smoke; touch {marker}")["ok"]
    assert not check(CI["smoke"], f"pytest tests -m smoke $(touch {marker})")["ok"]
    assert not marker.exists()


# ---------- YAML и workflow ----------

def test_yaml_subset():
    doc = ci_lab.parse_yaml('''
name: "tests"   # комментарий
on: [push, pull_request]
env:
  URL: https://x.example/#anchor
jobs:
  test:
    strategy:
      matrix:
        browser: [chromium, firefox]
    steps:
    - uses: actions/checkout@v4
    - name: run
      run: |
        pip install -r requirements.txt
        pytest -n auto
      with:
        key: 'value: with colon'
    -
      run: echo done
''')
    assert doc["name"] == "tests" and doc["on"] == ["push", "pull_request"]
    assert doc["env"] == {"URL": "https://x.example/#anchor"}
    job = doc["jobs"]["test"]
    assert job["strategy"]["matrix"]["browser"] == ["chromium", "firefox"]
    assert job["steps"][0] == {"uses": "actions/checkout@v4"}
    assert job["steps"][1]["run"] == "pip install -r requirements.txt\npytest -n auto"
    assert job["steps"][1]["with"] == {"key": "value: with colon"}
    assert job["steps"][2] == {"run": "echo done"}


@pytest.mark.parametrize(("source", "error"), [
    ("on:\n\tpush:", "табуляцией"),
    ("name: a\nname: b", "повторяется"),
    ("jobs:\n  test:\n      a: 1\n    b: 2", "неожиданный отступ"),
    ("just text", "ожидалось «ключ: значение»"),
])
def test_yaml_errors(source, error):
    with pytest.raises(ci_lab.YamlError, match=error):
        ci_lab.parse_yaml(source)


def test_workflow_mistakes():
    base = ci_lab.BASE_WORKFLOW
    swapped = base.replace("      - run: pip install -r requirements.txt\n", "").replace(
        "      - run: pytest\n", "      - run: pytest\n      - run: pip install -r requirements.txt\n")
    assert "Порядок шагов" in check(CI["wf-basic"], swapped)["message"]
    assert "pull_request" in check(CI["wf-basic"], base.replace("[push, pull_request]", "[push]"))["message"]
    no_if = CI["wf-artifacts"].solution.replace("        if: failure()\n", "")
    assert "if: failure()" in check(CI["wf-artifacts"], no_if)["message"]
    leaked = CI["wf-secrets"].solution + "# пароль: playwright123\n"
    assert "открытым текстом" in check(CI["wf-secrets"], leaked)["message"]
    fail_fast = CI["wf-matrix"].solution.replace("      fail-fast: false\n", "")
    assert "fail-fast: false" in check(CI["wf-matrix"], fail_fast)["message"]
    assert "YAML не разобрался" in check(CI["wf-basic"], "on:\n\tpush:\n")["error"]


def test_log_answers():
    assert check(CI["log-failed-test"], "  `test_order_total_with_delivery[chromium]` ")["ok"]
    assert check(CI["log-browser"], "Python -m playwright install --with-deps chromium")["ok"]
    assert not check(CI["log-flaky-vs-bug"], "test_search_by_name")["ok"]


# ---------- сервер и страница ----------

def test_code_lab_api(client):
    assert client.get("/qa/aqa-python-lab").status_code == 200
    body = client.get("/qa/aqa-ci-lab").get_data(as_text=True)
    data = json.loads(body.split('<script type="application/json" id="code-data">')[1].split("</script>")[0])
    assert [t["id"] for t in data["tasks"]] == [t.id for t in ci_lab.TASKS]
    assert all("solution" not in t and "data" not in t for t in data["tasks"])
    assert CI["wf-basic"].solution not in body and "test_order_total_with_delivery" not in body.split("code-data")[0]

    task = CI["smoke"]
    assert not client.post("/api/code/aqa-ci-lab/smoke/check", json={"answer": "pytest"}).get_json()["ok"]
    assert client.post("/api/code/aqa-ci-lab/smoke/check", json={"answer": task.solution}).get_json()["ok"]
    progress = client.get("/api/qa/progress").get_json()["aqa-ci-lab"]
    assert list(progress["solved"]) == ["smoke"]
    # эталонные прогоны в зачёт не идут
    assert client.post("/api/code/aqa-ci-lab/keyword/check", json={"answer": CI["keyword"].solution},
                       headers=REFERENCE).get_json()["ok"]
    assert "keyword" not in client.get("/api/qa/progress").get_json()["aqa-ci-lab"]["solved"]

    assert client.get("/api/code/aqa-ci-lab/smoke/solution").get_json() == {"solution": task.solution}
    assert client.get("/api/code/aqa-ci-lab/nope/check").status_code == 405
    assert client.post("/api/code/aqa-ci-lab/nope/check", json={"answer": "x"}).status_code == 404
    assert client.post("/api/code/aqa-strategy/x/check", json={"answer": "x"}).status_code == 404
    assert client.post("/api/code/regex-lab/digits/check", json={"answer": "x"}).status_code == 404
    assert client.post("/api/code/aqa-ci-lab/smoke/check", json={"answer": 1}).status_code == 400
    assert client.post("/api/code/aqa-ci-lab/smoke/check", json={"answer": "x" * 30_000}).status_code == 413
    assert client.post("/api/qa/aqa-ci-lab/result", json={"score": 1}).status_code == 404


def test_python_check_is_protected_like_the_runner(client):
    code = PY["pick"].solution
    foreign = client.post("/api/code/aqa-python-lab/pick/check", json={"answer": code},
                          headers={"Origin": "https://evil.example"})
    assert foreign.status_code == 403
    rebinding = client.post("/api/code/aqa-python-lab/pick/check", json={"answer": code},
                            base_url="http://attacker.example:5000")
    assert rebinding.status_code == 403
    assert client.post("/api/code/aqa-python-lab/pick/check", json={"answer": code}).get_json()["ok"]


def test_solved_labs_count_towards_aqa_track(client):
    tasks = py_lab.TASKS
    need = next(n for n in range(len(tasks) + 1) if n >= lab.QA_PASS_RATIO * len(tasks))
    for t in tasks[:need]:
        assert client.post(f"/api/code/aqa-python-lab/{t.id}/check", json={"answer": t.solution}).get_json()["ok"]
    progress = client.get("/api/qa/progress").get_json()
    assert lab.qa_summary(progress, lab.AQA_QUIZZES)["passed"] == {"aqa-python-lab"}


# ---------- в браузере ----------

def test_code_labs_in_browser(page: Page, fresh_progress):
    page.set_extra_http_headers(REFERENCE)
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto("/qa/aqa-python-lab")
    page.evaluate("localStorage.clear()")
    page.reload()

    page.get_by_role("button", name="Задание 3: Только нужные поля ответа").click()
    editor = page.get_by_label("Код на Python")
    expect(editor).to_have_value(PY["pick"].starter)
    editor.fill("def pick(data, keys):\n    return {k: data[k] for k in keys}\n")
    editor.press("Control+Enter")
    expect(page.locator(".quiz-verdict")).to_have_text("❌ Пока не то")
    expect(page.locator(".code-case")).to_contain_text('pick({"id": 1}, ["id", "name"])')

    page.get_by_role("button", name="🔑 Решение").click()
    page.get_by_role("button", name="Вставить").click()
    page.get_by_role("button", name="✓ Проверить").click()
    expect(page.locator(".quiz-verdict")).to_have_text("✅ Верно")

    # черновик переживает перезагрузку, «Сбросить» возвращает заготовку
    page.reload()
    page.get_by_role("button", name="Задание 3: Только нужные поля ответа").click()
    expect(editor).to_have_value(PY["pick"].solution)
    page.get_by_role("button", name="↺ Сбросить").click()
    expect(editor).to_have_value(PY["pick"].starter)
    editor.press("Tab")  # Tab — отступ в редакторе, а не уход фокуса
    expect(editor).to_be_focused()

    page.goto("/qa/aqa-ci-lab")
    page.get_by_role("button", name="Задание 15: Какой тест упал").click()
    expect(page.get_by_label("Лог для разбора")).to_contain_text("1 failed, 116 passed")
    answer = page.get_by_label("Ответ")
    answer.fill("test_order_total_with_delivery")
    answer.press("Enter")
    expect(page.locator(".quiz-verdict")).to_have_text("✅ Верно")

    page.get_by_role("button", name="Задание 1: Только smoke").click()
    expect(page.get_by_label("Лог для разбора")).to_be_hidden()
    page.get_by_label("Команда").fill("pytest -m smoke")
    page.get_by_label("Команда").press("Enter")
    expect(page.get_by_role("status")).to_contain_text("Запускать нужно tests")

    page.get_by_role("button", name="📖 Теория").click()
    expect(page.get_by_role("dialog")).to_contain_text("Как читать лог")
    assert errors == []
