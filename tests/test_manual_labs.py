"""Практикумы трека Manual QA с вводом ответа: Git, Postman/Newman/cURL, Linux и ручное тестирование,
плюс разбор отчёта Allure в verify.py (миссия allure-report).

Эталон каждого задания засчитывается; типичные ошибки получают понятное сообщение; равноценные варианты
команд принимаются; ничего не выполняется в системе; эталоны не уходят на страницу."""

import ast
import json
import re
from pathlib import Path

import pytest
from playwright.sync_api import Page, expect

import app as lab
import git_lab
import linux_lab
import manual_lab
import postman_lab
import verify
from code_lab import check
from qa_course import QUIZZES, QUIZZES_BY_SLUG

LABS = {"git-lab": git_lab.TASKS, "postman-lab": postman_lab.TASKS, "linux-lab": linux_lab.TASKS,
        "manual-lab": manual_lab.TASKS}
ALL = [t for tasks in LABS.values() for t in tasks]
BY_ID = {t.id: t for t in ALL}
BASE = Path(__file__).resolve().parent.parent


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(lab, "QA_PROGRESS_FILE", tmp_path / "qa_progress.json")
    return lab.create_app().test_client()


def verdict(task_id, answer):
    return check(BY_ID[task_id], answer)


@pytest.mark.parametrize("task", ALL, ids=lambda t: t.id)
def test_reference_passes(task):
    assert check(task, task.solution)["ok"], check(task, task.solution)


def test_labs_are_in_manual_track():
    for slug, tasks in LABS.items():
        quiz = QUIZZES_BY_SLUG[slug]
        assert quiz in QUIZZES and quiz.tasks == tasks and quiz.lab in lab.CODE_LABS
    every = [t.id for q in QUIZZES_BY_SLUG.values() for t in q.tasks]
    assert len(every) == len(set(every)), "id заданий уникальны на весь сайт (на них ссылается повторение)"


# ---------- Git ----------

@pytest.mark.parametrize("task_id, answer", [
    ("new-branch", "git checkout -b bugfix/login-timeout"),
    ("commit-test", 'git add ./tests/test_login.py && git commit -m "add login timeout test"'),
    ("log-5", "git log -n5 --oneline"),
    ("log-5", "git log --max-count=5 --oneline"),
    ("unstage", "git reset -- tests/conftest.py"),
    ("blame", "git blame -L40,45 tests/test_cart.py"),
    ("stash-switch", "git stash push\ngit checkout main"),
    ("staged-files", "tests/pages/cart_page.py, tests/test_cart.py"),
    ("find-commit", "19BE7A0"),
])
def test_git_equivalents(task_id, answer):
    assert verdict(task_id, answer)["ok"]


@pytest.mark.parametrize("task_id, answer, message", [
    ("unstage", "git restore tests/conftest.py", "не хватает флага"),
    ("log-5", "git log --oneline -3", "значение"),
    ("commit-test", "git commit -m x", "2 команды"),
    ("new-branch", "git branch bugfix/login-timeout", "другая подкоманда"),
    ("commit-test", 'git add tests/test_login.py\ngit commit -am "Add login timeout test"', "лишний флаг"),
    ("staged-files", "tests/test_cart.py", "не хватает"),
    ("staged-files", "tests/test_cart.py tests/pages/cart_page.py pytest.ini", "Changes to be committed"),
])
def test_git_mistakes(task_id, answer, message):
    result = verdict(task_id, answer)
    assert not result["ok"] and message in (result.get("message") or "")


def test_git_unknown_input():
    assert "git" in verdict("status-short", "status -s")["error"]
    assert "не знает" in verdict("status-short", "git stauts -s")["error"]


# ---------- Postman, Newman, cURL ----------

@pytest.mark.parametrize("task_id, answer", [
    ("curl-include", "curl http://localhost:5000/api/shop/products/1 -v"),
    ("curl-query", "curl 'http://127.0.0.1:5000/api/shop/products?limit=5&category=books'"),
    ("curl-query", "curl -G http://127.0.0.1:5000/api/shop/products -d category=books -d limit=5"),
    ("curl-post-json", "curl http://127.0.0.1:5000/api/shop/auth --json "
                       "'{\"password\":\"playwright123\",\"username\":\"student\"}'"),
    ("curl-bearer", "curl -H 'authorization: Bearer abc123' http://127.0.0.1:5000/api/shop/me"),
    ("newman-junit", "newman run ./shop.postman_collection.json --environment staging.postman_environment.json "
                     "--reporters junit,cli --reporter-junit-export=results/newman.xml"),
    ("pm-status-time", "pm.test('ok', () => { pm.expect(pm.response.code).to.equal(200) })\n"
                       "pm.test('fast', () => { pm.expect(pm.response.responseTime).to.be.lessThan(500) })"),
    ("pm-body", "let j = pm.response.json()\npm.test('x', () => {\n  pm.expect(j.name).to.eql('Чистый код')\n"
                "  pm.expect(typeof j.price).to.eql('number') // тип\n  pm.expect(j.in_stock).to.eql(true)\n})"),
])
def test_postman_equivalents(task_id, answer):
    assert verdict(task_id, answer)["ok"], verdict(task_id, answer)


@pytest.mark.parametrize("task_id, answer, message", [
    ("curl-include", "curl http://127.0.0.1:5000/api/shop/products/1", "-i"),
    ("curl-query", "curl http://127.0.0.1:5000/api/shop/products?category=books", "кавычки"),
    ("curl-post-json", "curl -X POST http://127.0.0.1:5000/api/shop/auth "
                       "-d '{\"username\":\"student\",\"password\":\"playwright123\"}'", "content-type"),
    ("curl-delete", "curl http://127.0.0.1:5000/api/shop/products/5 -H 'Authorization: Bearer abc123'", "DELETE"),
    ("newman-data", "newman run login.postman_collection.json -d users.csv -n 3", "Лишнее"),
    ("pm-status-time", "pm.test('all', () => { pm.response.to.have.status(200); "
                       "pm.expect(pm.response.responseTime).to.be.below(500) })", "минимум 2"),
    ("pm-token", "pm.test('s', function(){ pm.response.to.have.status(200) });\n"
                 "pm.collectionVariables.set('token', pm.response.json().access_token);", "окружения token"),
    ("pm-token", "pm.response.to.have.status(200)\npm.test('x', () => {})", "вне pm.test"),
])
def test_postman_mistakes(task_id, answer, message):
    result = verdict(task_id, answer)
    assert not result["ok"] and message in (result.get("message") or result.get("error") or "")


# ---------- Linux ----------

@pytest.mark.parametrize("task_id, answer", [
    ("count-errors", "grep ERROR app.log | wc -l"),
    ("warn-error", 'grep -v -E "INFO|DEBUG" app.log'),
    ("warn-error", r'grep "WARN\|ERROR" app.log'),
    ("payment-lines", "grep -n ERROR app.log | grep payment"),
    ("unique-users", "grep \"login ok\" app.log | awk '{print $5}' | sort | uniq | wc -l"),
    ("status-stats", 'cut -d" " -f9 access.log | sort | uniq -c | sort -nr'),
    ("server-errors", "awk '$9 ~ /^5/ {print $7}' access.log"),
    ("slowest", 'sort -t" " -k11 -n -r access.log | head -n 3'),
    ("cities", "awk -F, 'NR > 1 {print $3}' users.csv | sort -u"),
    ("tail-5", "tail -5 app.log"),
])
def test_linux_equivalents(task_id, answer):
    assert verdict(task_id, answer)["ok"], verdict(task_id, answer)


def test_linux_hidden_data_catches_hardcode():
    result = verdict("payment-lines", "grep -n order=104 app.log")
    assert not result["ok"] and "скрытая проверка" in result["message"]


def test_linux_mismatch_shows_output():
    result = verdict("grep-errors", "grep WARN app.log")
    assert not result["ok"] and "WARN" in result["actual"] and "ERROR" in result["expected"]


@pytest.mark.parametrize("answer, error", [
    ("rm -rf /", "Команды rm"),
    ("grep -c ERROR app.log > out.txt", "без >"),
    ("cat /etc/passwd", "нет такого файла"),
    ("grep ERROR app.log && ls", "без >, ; и &&"),
    ("echo $(whoami)", "Команды echo"),
])
def test_linux_nothing_is_executed(answer, error):
    assert error in verdict("count-errors", answer)["error"]


def test_linux_ls_lists_only_lab_files():
    assert linux_lab.run("ls") == sorted(linux_lab.FILES)


# ---------- ручное тестирование ----------

def form(**fields):
    base = json.loads(BY_ID["br-password"].solution)
    return json.dumps({**base, **fields}, ensure_ascii=False)


@pytest.mark.parametrize("fields, failed", [
    ({"title": "Баг с паролем!"}, "Заголовок называет место"),
    ({"title": "Исправить проверку длины пароля из 7 символов"}, "а не решение"),
    ({"steps": "Ввести короткий пароль"}, "минимум 3"),
    ({"steps": "1. Открыть форму\n2. Ввести пароль\n3. Нажать кнопку"}, "конкретными данными"),
    ({"actual": "Регистрация не проходит, показывается ошибка «Пароль — от 8 до 20 символов»"}, "различаются"),
    ({"severity": "Minor"}, "Severity"),
    ({"environment": "Windows"}, "браузер"),
])
def test_bugreport_checklist(fields, failed):
    result = check(BY_ID["br-password"], form(**fields))
    assert not result["ok"] and any(failed in i["text"] for i in result["checklist"] if not i["ok"])


def test_bugreport_rejects_non_form():
    assert "форм" in check(BY_ID["br-password"], "просто текст")["error"]


@pytest.mark.parametrize("answer, failed", [
    ("18 - ок\n65 - ок\n17 - ошибка\n66 - ошибка\n30 - ок\n40 - ок\n50 - ок\nпусто - ошибка\nабв - ошибка", "Без лишнего"),
    ("18 → валидно\n65 → валидно\n17 → невалидно\n66 → валидно\n\"\" → ошибка\n1,5 → ошибка", "неверно: «66"),
    ("18 — принято\n65 — принято\nпусто — ошибка\nabc — ошибка", "сразу за границами"),
])
def test_cases_checklist(answer, failed):
    result = check(BY_ID["tc-age"], answer)
    assert not result["ok"] and any(failed in i["text"] for i in result["checklist"] if not i["ok"])


def test_cases_unparsed_line():
    assert "Не понял строку" in check(BY_ID["tc-age"], "18 хорошо")["message"]


def test_decision_table():
    assert check(BY_ID["tc-delivery"], "3000; VIP; бесплатно\n5000; не VIP; бесплатно\n100; vip; 0\n"
                                       "2999; нет; платно")["ok"]
    result = check(BY_ID["tc-delivery"], "3000 | да | бесплатно\n2999 | нет | 300\n2999 | да | 300")
    assert not result["ok"] and [i["ok"] for i in result["checklist"]] == [False, False, True]


def test_session_counts_bugs_and_decoys():
    task = BY_ID["explore-shop"]
    result = check(task, "наушники нет в наличии но добавляются\nСкидка не даётся при 5000\n"
                         "доставка бесплатна от 3000 почему?\nсортировка неправильная\nкакая-то фигня")
    assert not result["ok"] and "Найдено 3 из 6" in result["message"]
    texts = [i["text"] for i in result["checklist"]]
    assert any(t.startswith("Не баг: Доставка") for t in texts) and any("какая-то фигня" in t for t in texts)
    result = check(task, "Можно купить наушники, которых нет в наличии\nминус уводит количество в 0\n"
                         "удаляется другой товар\nкопейки 299.969999\nудаляется не тот товар")
    assert result["ok"] and "Найдено 4 из 6" in result["message"]


# ---------- страница и сервер ----------

@pytest.mark.parametrize("slug", LABS)
def test_page_hides_solutions(client, slug):
    page = client.get(f"/qa/{slug}").get_data(as_text=True)
    assert 'id="code-data"' in page
    data = json.loads(re.search(r'<script type="application/json" id="code-data">(.*?)</script>', page, re.S).group(1))
    for task in data["tasks"]:
        assert "solution" not in task and "data" not in task
    for task in LABS[slug]:
        if len(task.solution) > 25:
            assert task.solution not in page


def test_check_endpoint_saves_progress_and_review(client):
    url = "/api/code/linux-lab/count-errors/check"
    assert client.post(url, json={"answer": "grep -c WARN app.log"}).get_json()["ok"] is False
    assert lab.read_json(lab.REVIEW_FILE)["t:linux-lab:count-errors"]["stage"] == 0
    assert client.post(url, json={"answer": "grep -c ERROR app.log"}).get_json()["ok"] is True
    assert "count-errors" in lab.read_json(lab.QA_PROGRESS_FILE)["linux-lab"]["solved"]


def test_manual_lab_in_browser(page: Page, fresh_progress):
    page.goto("/qa/manual-lab#br-password")
    expect(page.locator("#code-task h2")).to_have_text("Баг-репорт: короткий пароль")
    page.get_by_label("Заголовок").fill("Баг!")
    page.get_by_label("Серьёзность (severity)").select_option("Minor")
    page.get_by_role("button", name="✓ Проверить").click()
    checklist = page.locator(".lab-checklist li")
    expect(checklist).to_have_count(10)
    expect(checklist.filter(has_text="Severity")).to_have_class("fail")
    page.get_by_role("button", name="🔑 Решение").click()
    page.get_by_role("button", name="Вставить").click()
    expect(page.get_by_label("Серьёзность (severity)")).to_have_value("Major")
    page.get_by_role("button", name="✓ Проверить").click()
    expect(page.get_by_role("status")).to_contain_text("✅ Верно")

    page.clock.install()
    page.goto("about:blank")  # переход только по #хешу страницу не перезагружает
    page.goto("/qa/manual-lab#explore-shop")
    page.get_by_role("button", name="▶ Таймер на 20 минут").click()
    expect(page.get_by_role("timer")).to_have_text("⏱ 20:00")
    page.clock.run_for("20:01")
    expect(page.get_by_role("timer")).to_have_text("⏰ Время вышло — допиши находки и проверь")


def test_linux_lab_in_browser(page: Page, fresh_progress):
    page.goto("/qa/linux-lab#count-errors")
    expect(page.locator("#code-material")).to_contain_text("$ cat app.log")
    page.get_by_label("Команда").fill("grep ERROR app.log | wc -l")
    page.keyboard.press("Enter")
    expect(page.get_by_label("Вывод команды")).to_have_text("5")


# ---------- миссия allure-report: разбор отчёта ----------

def allure_result(**overrides):
    result = {
        "name": "Студент покупает билет", "fullName": "tests.test_debug#test_allure_report", "status": "passed",
        "stop": 1, "labels": [{"name": "feature", "value": "Заказы"}, {"name": "story", "value": "Покупка"},
                              {"name": "severity", "value": "critical"}],
        "links": [{"url": "https://tracker.example/REQ-12"}],
        "steps": [{"name": "Открыть", "steps": []},
                  {"name": "Войти как student", "parameters": [{"name": "username", "value": "'student'"}],
                   "steps": [{"name": "Заполнить форму"}]},
                  {"name": "Проверить", "attachments": [{"type": "application/json"}, {"type": "image/png"}]}],
    }
    result.update(overrides)
    return result


def write_results(path: Path, result: dict, env: str = "Browser=chromium\nBase_URL=http://x\n") -> Path:
    path.mkdir(exist_ok=True)
    (path / "a-result.json").write_text(json.dumps(result), encoding="utf-8")
    if env:
        (path / "environment.properties").write_text(env, encoding="utf-8")
    return path


def test_allure_results_accepted(tmp_path):
    assert verify.check_allure_results(write_results(tmp_path, allure_result()), "test_allure_report") == []


@pytest.mark.parametrize("overrides, env, problem", [
    ({"labels": []}, None, "нет метки feature"),
    ({"name": "test_allure_report"}, None, "человеческого названия"),
    ({"links": []}, None, "нет ссылки"),
    ({"steps": [{"name": "Один", "attachments": [{"type": "image/png"}, {"type": "application/json"}]}]}, None,
     "нужно минимум 3"),
    ({"steps": [{"name": "a"}, {"name": "b"}, {"name": "c", "attachments": [{"type": "image/png"},
                                                                            {"type": "application/json"}]}]},
     None, "с параметром"),
    ({}, "", "environment.properties"),
    ({"fullName": "tests.test_debug#test_other"}, None, "нет результата этого теста"),
])
def test_allure_results_problems(tmp_path, overrides, env, problem):
    path = write_results(tmp_path, allure_result(**overrides), "Browser=chromium\nBase_URL=x\n" if env is None else env)
    assert any(problem in p for p in verify.check_allure_results(path, "test_allure_report"))


def test_allure_static_check():
    src = verify.find_source(BASE / "tests", "test_allure_report")
    assert verify.STATIC_CHECKS["allure-report"](src) == []
    # Шаги только через with allure.step — в отчёте нет шагов-функций с параметрами
    module = ast.parse("import allure\n\ndef test_allure_report(page):\n    with allure.step('a'):\n        pass\n")
    assert verify.STATIC_CHECKS["allure-report"](verify.TestSource(module.body[1], [module]))


def test_task_text_has_no_stray_null(page: Page):
    page.goto("/qa/git-lab")
    expect(page.locator("#code-task")).not_to_contain_text("null")


@pytest.mark.parametrize("change, problem", [
    (("      - run: npm install -g allure-commandline\n        if: always()\n",
      "      - run: npm install -g allure-commandline\n"), "if: always()"),
    (("cp -r gh-pages/history allure-results/ || true", "echo skip"), "историю прошлого отчёта"),
    (("      - run: npm install -g allure-commandline\n        if: always()\n", ""), "Allure CLI"),
    (("pytest --alluredir allure-results", "pytest"), "--alluredir"),
])
def test_ci_allure_history_workflow(change, problem):
    import ci_lab
    task = next(t for t in ci_lab.TASKS if t.id == "wf-allure")
    result = check(task, task.solution.replace(*change))
    assert not result["ok"] and problem in result["message"]


@pytest.mark.parametrize("slug", ["git-lab", "sql", "regex-lab"])
def test_task_step_buttons(page: Page, fresh_progress, slug):
    """«← Назад» и «Дальше →» листают задания без ответа; на краях кнопка неактивна."""
    tasks = QUIZZES_BY_SLUG[slug].tasks
    page.goto(f"/qa/{slug}#{tasks[0].id}")
    title = page.locator("#code-task h2, #sql-task h2, #rx-task h2").first
    expect(title).to_have_text(tasks[0].title)
    expect(page.get_by_role("button", name="Предыдущее задание")).to_be_disabled()
    page.get_by_role("button", name="К следующему заданию").click()
    expect(title).to_have_text(tasks[1].title)
    page.get_by_role("button", name="Предыдущее задание").click()
    expect(title).to_have_text(tasks[0].title)
    page.goto("about:blank")
    page.goto(f"/qa/{slug}#{tasks[-1].id}")
    expect(title).to_have_text(tasks[-1].title)
    expect(page.get_by_role("button", name="К следующему заданию")).to_be_disabled()
