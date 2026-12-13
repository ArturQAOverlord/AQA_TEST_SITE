"""SQL-практикумы трека Manual QA: эталоны проходят свою проверку, ошибки объясняются,
опасные команды не выполняются, решённые задания засчитываются, страница работает в браузере."""

import time

import pytest
from playwright.sync_api import Page, expect

import app as lab
from qa_course import QUIZZES, QUIZZES_BY_SLUG
from sql_lab import TASKS, SqlError, check, run

PRACTICES = [quiz for quiz in QUIZZES if quiz.lab == "sql"]


def task(slug, task_id):
    return next(t for t in QUIZZES_BY_SLUG[slug].tasks if t.id == task_id)


@pytest.fixture
def client(tmp_path, monkeypatch):
    # Прогресс — во временный файл, чтобы не трогать настоящий qa_progress.json
    monkeypatch.setattr(lab, "QA_PROGRESS_FILE", tmp_path / "qa_progress.json")
    return lab.create_app().test_client()


# ---------- задания ----------

def test_sql_practices_are_in_track():
    assert {quiz.slug for quiz in PRACTICES} == set(TASKS)
    for quiz in PRACTICES:
        ids = [t.id for t in quiz.tasks]
        assert len(ids) == len(set(ids)), quiz.slug
        for t in quiz.tasks:
            assert t.title and t.text and t.hint, t.id


@pytest.mark.parametrize("item", [t for quiz in PRACTICES for t in quiz.tasks], ids=lambda t: t.id)
def test_sql_reference_solution_passes(item):
    verdict = check(item, item.solution)
    assert verdict["ok"], verdict
    if not item.check:
        assert verdict["actual"]["rows"], f"{item.id}: эталон ничего не вернул — задание ничего не проверяет"


def test_sql_ordered_tasks_have_no_ties():
    """Где порядок важен, у эталона не должно быть одинаковых ключей сортировки — иначе верный ответ может не совпасть."""
    for quiz in PRACTICES:
        for t in quiz.tasks:
            if t.ordered:
                rows = [tuple(r) for r in run(t.solution)["result"]["rows"]]
                assert len(set(rows)) == len(rows), t.id


def test_sql_mistakes_are_explained():
    columns = task("sql", "columns")
    assert "Столбцов: нужно 2, у тебя 7" in check(columns, "SELECT * FROM users")["message"]
    assert "в другом порядке" in check(columns, "SELECT email, name FROM users")["message"]
    assert check(columns, "select NAME, Email from USERS;")["ok"], "регистр и «;» не важны"
    assert check(columns, "SELECT name AS имя, email AS почта FROM users")["ok"], "псевдонимы не важны"

    top = task("sql", "order-limit")
    unsorted = "SELECT name, price FROM (SELECT * FROM products ORDER BY price DESC LIMIT 3) ORDER BY price"
    assert "порядок другой" in check(top, unsorted)["message"]

    null = check(task("sql", "is-null"), "SELECT id, name FROM users WHERE phone = NULL")
    assert not null["ok"] and null["expected"]["rows"], "на ошибке показывается ожидаемый результат"
    assert "SELECT" in check(task("sql", "count"), "UPDATE users SET age = 1")["message"]
    assert "syntax error" in check(task("sql", "count"), "SELEC COUNT(*) FROM orders")["error"]


def test_sql_data_changes_are_checked_by_table_state():
    update = task("sql", "update")
    assert "Таблица products" in check(update, "UPDATE products SET price = price + 100")["message"]
    assert "COMMIT" in check(update, "BEGIN; UPDATE products SET price = price + 100 WHERE category = 'Книги';")["message"]
    assert check(update, "BEGIN; UPDATE products SET price = price + 100 WHERE category = 'Книги'; COMMIT;")["ok"]
    # Удалили заказы, но забыли позиции — «висящие» записи
    cascade = task("sql-advanced", "delete-cascade")
    assert "order_items" in check(cascade, "DELETE FROM orders WHERE status = 'cancelled'")["message"]


def test_sql_each_run_starts_from_fresh_database():
    run("DELETE FROM users")
    assert len(run("SELECT * FROM users")["result"]["rows"]) == 10


@pytest.mark.parametrize("sql", [
    "ATTACH DATABASE 'stolen.db' AS x",
    "VACUUM INTO 'leak.db'",
    "SELECT load_extension('evil')",
    "PRAGMA writable_schema = 1",
])
def test_sql_dangerous_commands_are_blocked(sql):
    with pytest.raises(SqlError, match="недоступна"):
        run(sql)


def test_sql_runaway_query_is_stopped():
    started = time.monotonic()
    with pytest.raises(SqlError, match="остановлен"):
        run("WITH RECURSIVE r(n) AS (SELECT 1 UNION ALL SELECT n + 1 FROM r) SELECT COUNT(*) FROM r")
    assert time.monotonic() - started < 5


# ---------- API и зачёт ----------

def test_sql_api_run_and_errors(client):
    data = client.post("/api/sql/run", json={"sql": "SELECT name FROM users WHERE id = 1"}).get_json()
    assert data == {"ok": True, "changed": 0,
                    "result": {"columns": ["name"], "rows": [["Анна Смирнова"]], "truncated": False}}
    assert client.post("/api/sql/run", json={"sql": "SELECT nope FROM users"}).get_json()["ok"] is False
    assert client.post("/api/sql/run", json={"query": "x"}).status_code == 400
    assert client.post("/api/sql/run", json={"sql": "SELECT 1;" * 3000}).status_code == 413


def test_sql_solved_tasks_count_towards_track(client):
    practice = QUIZZES_BY_SLUG["sql"]
    need = next(n for n in range(len(practice.tasks) + 1) if n >= lab.QA_PASS_RATIO * len(practice.tasks))
    for t in practice.tasks[:need]:
        wrong = client.post(f"/api/sql/sql/{t.id}/check", json={"sql": "SELECT 1"}).get_json()
        assert not wrong["ok"]
        assert client.post(f"/api/sql/sql/{t.id}/check", json={"sql": t.solution}).get_json()["ok"]
    progress = client.get("/api/qa/progress").get_json()["sql"]
    assert len(progress["solved"]) == need
    assert lab.qa_summary({"sql": progress})["passed"] == {"sql"}
    # Эталонные прогоны (заголовок X-Lab-Reference) в зачёт не идут
    last = practice.tasks[-1]
    assert client.post(f"/api/sql/sql/{last.id}/check", json={"sql": last.solution},
                       headers={"X-Lab-Reference": "1"}).get_json()["ok"]
    assert last.id not in client.get("/api/qa/progress").get_json()["sql"]["solved"]


def test_sql_page_hides_solutions(client):
    body = client.get("/qa/sql").get_data(as_text=True)
    assert "users" in body and "Анна Смирнова" in body, "схема и данные базы — на странице"
    for t in QUIZZES_BY_SLUG["sql"].tasks:
        assert t.solution not in body, t.id
    assert client.get("/api/sql/sql/select-all/solution").get_json() == {"solution": "SELECT * FROM users;"}
    assert client.get("/api/sql/sql/no-such-task/solution").status_code == 404
    assert client.post("/api/qa/sql/result", json={"score": 1}).status_code == 404


# ---------- в браузере ----------

def test_sql_practice_in_browser(page: Page, fresh_progress):
    page.goto("/qa/sql")
    editor = page.locator(".CodeMirror")
    expect(editor).to_be_visible()

    page.get_by_role("button", name="Задание 3: Фильтр по городу").click()
    editor.click()
    page.keyboard.type("SELECT * FROM users WHERE city = 'Казань'")
    page.get_by_role("button", name="▶ Выполнить").click()
    expect(page.locator(".sql-caption")).to_have_text("Результат · 2 строки")

    page.get_by_role("button", name="✓ Проверить").click()
    expect(page.locator(".quiz-verdict")).to_have_text("❌ Пока не то")
    expect(page.get_by_text("Строк: нужно 4, у тебя 2.")).to_be_visible()
    expect(page.locator(".sql-caption").nth(1)).to_have_text("Ожидаемый результат · 4 строки")

    page.get_by_role("button", name="🔑 Решение").click()
    page.get_by_role("button", name="Вставить в редактор").click()
    page.keyboard.press("Control+Shift+Enter")
    expect(page.locator(".quiz-verdict")).to_have_text("✅ Верно")
    expect(page.get_by_role("button", name="Задание 3: Фильтр по городу — решено")).to_be_visible()

    # fresh_progress: решённого до теста нет, значит, следующее нерешённое — задание 4
    page.get_by_role("button", name="Следующее задание →").click()
    expect(page.locator("#sql-task h2")).to_have_text(QUIZZES_BY_SLUG["sql"].tasks[3].title)
    # у нового задания свой, пока пустой запрос
    assert page.evaluate("document.querySelector('.CodeMirror').CodeMirror.getValue()") == ""
