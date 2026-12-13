"""Регекс-практикум трека Manual QA: эталоны проходят свою проверку, скрытая проверка ловит подогнанные
паттерны, ошибки объясняются, зависший паттерн останавливается, решённые задания засчитываются."""

import time

import pytest
from playwright.sync_api import Page, expect

import app as lab
from qa_course import QUIZZES_BY_SLUG
from regex_lab import TASKS, RegexError, check, execute, reference

PRACTICE = QUIZZES_BY_SLUG["regex-lab"]


def task(task_id):
    return next(t for t in TASKS if t.id == task_id)


@pytest.fixture
def client(tmp_path, monkeypatch):
    # Прогресс — во временный файл, чтобы не трогать настоящий qa_progress.json
    monkeypatch.setattr(lab, "QA_PROGRESS_FILE", tmp_path / "qa_progress.json")
    return lab.create_app().test_client()


# ---------- задания ----------

def test_regex_tasks_are_consistent():
    assert PRACTICE.lab == "regex" and PRACTICE.tasks == TASKS
    ids = [t.id for t in TASKS]
    assert len(ids) == len(set(ids))
    for t in TASKS:
        assert t.title and t.text and t.hint, t.id
        if t.kind == "match":
            assert t.good and t.bad and (t.hidden_good or t.hidden_bad), t.id
            assert not set(t.good + t.hidden_good) & set(t.bad + t.hidden_bad), t.id
        else:
            assert t.kind in ("find", "replace") and t.sample and t.hidden_sample, t.id


@pytest.mark.parametrize("item", TASKS, ids=lambda t: t.id)
def test_regex_reference_solution_passes(item):
    assert check(item, item.solution, item.replacement)["ok"]
    if item.kind != "match":
        # Эталон что-то находит и в тексте задания, и в скрытом — иначе задание ничего не проверяет
        assert all(r["spans"] for r in reference(item, [item.sample, item.hidden_sample])), item.id


def test_regex_hidden_check_catches_overfitting():
    # Перечислили видимые строки вместо общего правила
    verdict = check(task("only-digits"), r"^(5|42|4500)$")
    assert not verdict["ok"] and "скрытая проверка" in verdict["message"]
    # Пустое значение в кавычках есть только в скрытом тексте
    verdict = check(task("quoted"), r'"[^"]+"')
    assert not verdict["ok"] and verdict["text"] == task("quoted").hidden_sample
    assert verdict["expected"] == ['""', '"smoke"', '"7"']


def test_regex_mistakes_are_explained():
    anchors = check(task("only-digits"), r"\d+")["message"]
    assert "«12a»" in anchors and "якоря ^ и $" in anchors
    assert "должна подойти" in check(task("date"), r"^\d{2}\.\d{2}\.\d{2}$")["message"]
    assert "пустые совпадения" in check(task("digits"), r"\d*")["message"]
    assert "длиннее" in check(task("postcode"), r"\b\d{6}\b\W")["message"]
    greedy = check(task("quoted"), r'".*"')
    assert greedy["message"] == "Совпадений: нужно 3, у тебя 1." and greedy["actual"] == ['"Ann" city="Moscow" role="QA"']
    swapped = check(task("date-format"), r"(\d{4})-(\d{2})-(\d{2})", r"\1.\2.\3")
    assert "строку замены" in swapped["message"] and swapped["expected"] == "Создан 15.01.2024, оплачен 17.01.2024"
    assert "скобка" in check(task("digits"), r"(\d+")["error"]
    assert "нечего повторять" in check(task("digits"), r"+\d")["error"]
    assert "в строке замены" in check(task("date-format"), r"(\d{4})", r"\2")["error"]


def test_regex_runaway_pattern_is_stopped():
    started = time.monotonic()
    with pytest.raises(RegexError, match="бэктрекинг"):
        execute(r"(a+)+$", ["a" * 40 + "!"])
    assert time.monotonic() - started < 5


def test_regex_handles_unicode():
    assert execute(r"\bбаг\b", ["баг и багрепорт, ёж"]) == [{"spans": [[0, 3]]}]
    assert execute("ё", ["ёж ёлка"]) == [{"spans": [[0, 1], [3, 4]]}]


# ---------- API и зачёт ----------

def test_regex_api_run_and_errors(client):
    data = client.post("/api/regex/regex-lab/digits/run", json={"pattern": r"\d+"}).get_json()
    assert data == {"ok": True, "results": [{"spans": [[6, 8], [12, 13], [24, 28], [41, 42]]}]}
    replaced = client.post("/api/regex/regex-lab/date-format/run",
                           json={"pattern": r"(\d{4})-(\d{2})-(\d{2})", "replacement": r"\3.\2.\1"}).get_json()
    assert replaced["results"][0]["replaced"] == "Создан 15.01.2024, оплачен 17.01.2024"
    assert client.post("/api/regex/regex-lab/digits/run", json={"pattern": "("}).get_json()["ok"] is False
    assert client.post("/api/regex/regex-lab/digits/run", json={"regex": "x"}).status_code == 400
    assert client.post("/api/regex/regex-lab/nope/run", json={"pattern": "x"}).status_code == 404
    # Задания SQL через регекс-API не открываются, и наоборот
    assert client.post("/api/regex/sql/select-all/run", json={"pattern": "x"}).status_code == 404
    assert client.get("/api/sql/regex-lab/digits/solution").status_code == 404


def test_regex_solved_tasks_count_towards_track(client):
    need = next(n for n in range(len(TASKS) + 1) if n >= lab.QA_PASS_RATIO * len(TASKS))
    for t in TASKS[:need]:
        assert not client.post(f"/api/regex/regex-lab/{t.id}/check", json={"pattern": "zzz"}).get_json()["ok"]
        body = {"pattern": t.solution, "replacement": t.replacement}
        assert client.post(f"/api/regex/regex-lab/{t.id}/check", json=body).get_json()["ok"], t.id
    progress = client.get("/api/qa/progress").get_json()["regex-lab"]
    assert len(progress["solved"]) == need
    assert lab.qa_summary({"regex-lab": progress})["passed"] == {"regex-lab"}
    # Эталонные прогоны (заголовок X-Lab-Reference) в зачёт не идут
    last = TASKS[-1]
    assert client.post(f"/api/regex/regex-lab/{last.id}/check", json={"pattern": last.solution, "replacement": last.replacement},
                       headers={"X-Lab-Reference": "1"}).get_json()["ok"]
    assert last.id not in client.get("/api/qa/progress").get_json()["regex-lab"]["solved"]


def test_regex_page_hides_solutions_and_hidden_checks(client):
    body = client.get("/qa/regex-lab").get_data(as_text=True)
    for t in TASKS:
        assert t.title in body
        for hidden in (*t.hidden_good, *t.hidden_bad):
            assert f'"{hidden}"' not in body, (t.id, hidden)
        if t.hidden_sample:
            assert t.hidden_sample.splitlines()[0] not in body, t.id
    assert '"solution"' not in body and "replacement" not in body
    assert client.get("/api/regex/regex-lab/date-format/solution").get_json() == {
        "pattern": r"(\d{4})-(\d{2})-(\d{2})", "replacement": r"\3.\2.\1"}
    assert client.get("/api/regex/regex-lab/digits/solution").get_json() == {"pattern": r"\d+", "replacement": None}
    assert client.post("/api/qa/regex-lab/result", json={"score": 1}).status_code == 404


# ---------- в браузере ----------

def test_regex_practice_in_browser(page: Page, fresh_progress):
    page.goto("/qa/regex-lab")
    page.get_by_role("button", name="Задание 4: Только цифры").click()
    expect(page.get_by_label("Замена")).to_be_hidden()
    pattern = page.get_by_label("Паттерн")
    pattern.fill(r"\d+")
    # Подсветка на лету: «12a» без якорей подходит, и это видно ещё до проверки
    wrong = page.locator(".rx-bad li.rx-wrong")
    expect(wrong.first).to_contain_text("12a")
    expect(wrong.first.locator("mark")).to_have_text("12")

    pattern.press("Enter")
    expect(page.locator(".quiz-verdict")).to_have_text("❌ Пока не то")
    expect(page.get_by_role("status")).to_contain_text("якоря ^ и $")

    pattern.fill(r"^\d+$")
    expect(page.locator(".rx-list li.rx-wrong")).to_have_count(0)
    page.get_by_role("button", name="✓ Проверить").click()
    expect(page.locator(".quiz-verdict")).to_have_text("✅ Верно")
    expect(page.get_by_role("button", name="Задание 4: Только цифры — решено")).to_be_visible()

    # Замена: решение подставляется в оба поля, результат виден сразу
    page.get_by_role("button", name="Задание 17: Перевернуть дату").click()
    expect(page.get_by_label("Замена")).to_be_visible()
    page.get_by_role("button", name="🔑 Решение").click()
    page.get_by_role("button", name="Вставить").click()
    expect(page.get_by_label("Замена")).to_have_value(r"\3.\2.\1")
    expect(page.locator(".rx-sample").last).to_have_text("Создан 15.01.2024, оплачен 17.01.2024")
    page.get_by_role("button", name="✓ Проверить").click()
    expect(page.locator(".quiz-verdict")).to_have_text("✅ Верно")
