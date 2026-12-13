"""Тренажёр локаторов: уровни описаны полно, эталоны CSS и XPath находят одно и то же,
проверка ответа сравнивает узлы и объясняет ошибки, прогресс живёт в localStorage,
а выражение пользователя никогда не выполняется как код."""

import json
import re

import pytest
from playwright.sync_api import Page, expect

import app as lab
import locator_lab

DATA = locator_lab.load()
LEVELS = DATA["levels"]


def level(level_id):
    return next(item for item in LEVELS if item["id"] == level_id)


@pytest.fixture
def client():
    return lab.create_app().test_client()


@pytest.fixture
def lab_page(page: Page):
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto("/locators")
    page.wait_for_function("window.LocatorLab !== undefined")
    yield page
    assert not errors, errors


def check(page: Page, level_id, mode, expr):
    return page.evaluate("([id, mode, expr]) => LocatorLab.checkLevel(id, mode, expr)", [level_id, mode, expr])


# ---------- данные ----------

def test_levels_cover_all_topics():
    assert len(LEVELS) >= 30
    topics = {t["id"] for t in DATA["topics"]}
    assert {item["topic"] for item in LEVELS} == topics
    assert {"css-basics", "css-attrs", "css-relations", "css-pseudo", "qa"} <= topics
    assert sum(item["topic"].startswith("xpath") for item in LEVELS) >= 10
    assert sum(item["topic"] == "qa" for item in LEVELS) >= 4
    for item in LEVELS:
        # Стартовый режим уровня — тот, для которого есть эталон
        assert item["expected"].get(item["mode"]), item["id"]


def test_broken_level_is_reported(tmp_path):
    bad = {"topics": [{"id": "t", "title": "T"}],
           "levels": [{"id": "x", "topic": "t", "title": "X", "task": "…", "html": "<p></p>",
                       "expected": {}, "hint": "…", "playwright": ["page.locator(\"p\")"]}]}
    path = tmp_path / "levels.json"
    path.write_text(json.dumps(bad), encoding="utf-8")
    with pytest.raises(locator_lab.LevelError, match="expected"):
        locator_lab.load(path)
    bad["levels"][0]["expected"] = {"css": "p"}
    bad["levels"].append({**bad["levels"][0]})
    path.write_text(json.dumps(bad), encoding="utf-8")
    with pytest.raises(locator_lab.LevelError, match="повторяются"):
        locator_lab.load(path)


def test_page_lists_levels_and_nav_link(client):
    body = client.get("/locators").get_data(as_text=True)
    assert re.search(r'<iframe id="ll-frame"[^>]* sandbox="allow-same-origin">', body)
    embedded = json.loads(re.search(r'<script type="application/json" id="ll-data">(.*?)</script>', body, re.S)[1])
    assert [item["id"] for item in embedded["levels"]] == [item["id"] for item in LEVELS]
    assert 'href="/locators"' in client.get("/").get_data(as_text=True)


# ---------- проверка ответа (в браузере) ----------

def test_every_reference_answer_is_accepted(lab_page: Page):
    for item in LEVELS:
        answers = [(m, e) for m, e in item["expected"].items() if e]
        answers += [(m, e) for m, exprs in item["answers"].items() for e in exprs]
        for mode, expr in answers:
            verdict = check(lab_page, item["id"], mode, expr)
            assert verdict["ok"], (item["id"], mode, expr, verdict)
            # Эталон находит что-то, но не всё подряд: иначе уровень ничего не проверяет
            assert verdict["expected"] > 0, item["id"]
        everything = check(lab_page, item["id"], "css", "body *")
        assert not everything["ok"], item["id"]


def test_correct_css_and_xpath(lab_page: Page):
    # Любое корректное выражение, а не только эталон: сравниваются узлы, не строки
    assert check(lab_page, "css-class", "css", "button.btn.primary")["ok"]
    assert check(lab_page, "css-class", "xpath", "//button[@class='btn primary']")["ok"]
    verdict = check(lab_page, "qa-table-button", "xpath", "//td[.='Петров']/following-sibling::td/button[2]")
    assert verdict == {"status": "ok", "ok": True, "kind": None, "found": 1, "expected": 1, "extra": 0, "missing": 0,
                       "message": "Найдено 1 элемент — ровно то, что нужно."}


def test_extra_elements(lab_page: Page):
    verdict = check(lab_page, "css-class", "css", ".primary")
    assert verdict["status"] == "extra" and verdict["extra"] == 1 and verdict["missing"] == 0
    assert verdict["message"].startswith("Найдено лишнее: 1 лишний элемент")
    # Классическая ловушка: // от корня вместо .// от контекста
    verdict = check(lab_page, "xp-dot-descendant", "xpath", "//button")
    assert verdict["status"] == "extra" and verdict["extra"] == 2
    assert check(lab_page, "qa-table-button", "xpath", "//tr[td[contains(., 'Петров')]]//button[.='Удалить']")["status"] == "extra"


def test_incomplete_answer(lab_page: Page):
    verdict = check(lab_page, "attr-exists", "css", "input[required]")
    assert verdict["status"] == "missing" and verdict["missing"] == 1 and verdict["extra"] == 0
    assert verdict["message"].startswith("Найдено не всё: не хватает 1 элемента")
    nothing = check(lab_page, "css-tag", "css", "section")
    assert nothing["status"] == "missing" and nothing["message"] == "Ничего не найдено, а нужно 2 элемента."
    # following-sibling::p[1] перескакивает через div и находит лишний абзац
    skipped = check(lab_page, "rel-adjacent", "xpath", "//h3/following-sibling::p[1]")
    assert skipped["status"] == "extra" and skipped["extra"] == 1
    mixed = check(lab_page, "css-tag", "css", "h2, p:first-of-type")
    assert mixed["status"] == "mismatch" and (mixed["extra"], mixed["missing"]) == (1, 1)


@pytest.mark.parametrize("mode, expr, kind, text", [
    ("css", "div[", "syntax", "CSS-селектор"),
    ("css", "//p", "syntax", "Похоже на XPath"),
    ("xpath", "//p[", "syntax", "XPath"),
    ("xpath", "#login", "syntax", "Похоже на CSS"),
    # Валидный XPath, но это сравнение p > span, и результат — true/false
    ("xpath", "p > span", "type", "Похоже на CSS"),
    ("xpath", "count(//a)", "type", "возвращает число"),
    ("xpath", "//a/text()", "nodes", "выбирает текст"),
    ("xpath", "//a/@href", "nodes", "выбирает атрибуты"),
])
def test_syntax_and_type_errors(lab_page: Page, mode, expr, kind, text):
    verdict = check(lab_page, "attr-prefix", mode, expr)
    assert verdict["status"] == "error" and verdict["kind"] == kind and not verdict["ok"]
    assert text in verdict["message"]


def test_empty_answer(lab_page: Page):
    assert check(lab_page, "css-tag", "css", "   ")["status"] == "empty"


# ---------- интерфейс ----------

def test_solve_level_in_browser(lab_page: Page):
    page = lab_page
    page.get_by_role("button", name="Уровень 2: Класс", exact=True).click()
    expr = page.get_by_label("CSS-селектор")
    expect(expr).to_be_focused()

    # Подсветка на лету: счётчик и рамки поверх фрагмента
    expr.fill(".primary")
    expect(page.locator("#ll-count")).to_have_text("Найдено: 3")
    expect(page.locator(".ll-box.ll-hit")).to_have_count(3)
    expr.press("Enter")
    expect(page.locator(".quiz-verdict")).to_have_text("❌ Пока не то")
    expect(page.get_by_role("status")).to_contain_text("Найдено лишнее")
    expect(page.locator(".ll-box.ll-extra")).to_have_count(1)
    expect(page.locator(".ll-el.ll-extra")).to_contain_text("Подробнее")

    # Сломанный селектор не роняет страницу, исправленный снова работает
    expr.fill("button[")
    expect(page.locator("#ll-count")).to_contain_text("Ошибка синтаксиса")
    expr.press("Enter")
    expect(page.locator(".quiz-verdict")).to_have_text("⚠️ Ошибка в выражении")

    expr.fill("button.primary")
    page.get_by_role("button", name="✓ Проверить").click()
    expect(page.locator(".quiz-verdict")).to_have_text("✅ Верно")
    solution = page.get_by_role("region", name="Эталонные ответы")
    expect(solution).to_contain_text("button.primary")
    expect(solution).to_contain_text('page.locator("button.primary")')
    expect(page.get_by_role("button", name="Уровень 2: Класс — пройден")).to_be_visible()
    expect(page.locator("#ll-progress")).to_have_text(f"Пройдено 1 из {len(LEVELS)}")

    # Подсказка раскрывается кнопкой
    page.get_by_role("button", name="Уровень 3: id", exact=True).click()
    expect(page.locator("#ll-hint-text")).to_be_hidden()
    page.get_by_role("button", name="💡 Подсказка").click()
    expect(page.locator("#ll-hint-text")).to_contain_text("через решётку")

    # Прогресс и черновики переживают перезагрузку
    page.get_by_role("radio", name="XPath").check()
    page.get_by_label("XPath-выражение").fill("//input")
    page.reload()
    expect(page.get_by_role("button", name="Уровень 2: Класс — пройден")).to_be_visible()
    expect(page.get_by_label("XPath-выражение")).to_have_value("//input")

    # Сброс прогресса — после подтверждения
    page.once("dialog", lambda d: d.accept())
    page.get_by_role("button", name="Сбросить прогресс").click()
    expect(page.locator("#ll-progress")).to_have_text(f"Пройдено 0 из {len(LEVELS)}")
    expect(page.get_by_role("button", name="Уровень 2: Класс", exact=True)).to_be_visible()


def test_xpath_level_with_context(lab_page: Page):
    page = lab_page
    page.goto("/locators#xp-dot-descendant")
    expect(page.locator(".ll-el.ll-context")).to_contain_text("Заказ №2")
    expr = page.get_by_label("XPath-выражение")
    expr.fill("//button")
    expect(page.locator("#ll-count")).to_have_text("Найдено: 4")
    expr.fill(".//button")
    expr.press("Enter")
    expect(page.locator(".quiz-verdict")).to_have_text("✅ Верно")
    expect(page.locator(".ll-box.ll-good")).to_have_count(2)


def test_user_input_is_never_executed(lab_page: Page):
    page = lab_page
    expr = page.get_by_label("CSS-селектор")
    for payload in ('<img src=x onerror="window.top.pwned=1">', "');window.pwned=1;('", "${window.pwned=1}"):
        expr.fill(payload)
        expr.press("Enter")
    page.get_by_role("radio", name="XPath").check()
    page.get_by_label("XPath-выражение").fill("//*[@onerror]")
    page.get_by_label("XPath-выражение").press("Enter")
    expect(page.locator(".quiz-verdict")).to_be_visible()
    assert page.evaluate("window.pwned") is None
    assert page.locator("#ll-verdict img, #ll-count img").count() == 0
    # В песочнице скрипты запрещены
    assert page.locator("#ll-frame").get_attribute("sandbox") == "allow-same-origin"


def test_track_card_on_home_page(page: Page):
    page.goto("/")
    card = page.locator("#tracks").get_by_role("link", name="Тренажёр локаторов")
    expect(card).to_contain_text(f"0 / {len(LEVELS)}")
    # Прогресс берётся из localStorage; несуществующие id не считаются
    page.evaluate("""localStorage.setItem('locator-lab:solved', JSON.stringify(['css-tag', 'css-class', 'gone']))""")
    page.reload()
    expect(card).to_contain_text(f"2 / {len(LEVELS)}")
    card.click()
    expect(page).to_have_url(re.compile(r"/locators"))
    expect(page.locator(".crumbs")).to_contain_text("Треки")


def test_storage_failure_does_not_break_page(page: Page):
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.add_init_script("""Object.defineProperty(window, 'localStorage', {
        get() { throw new DOMException('denied', 'SecurityError'); } });""")
    page.goto("/locators")
    expr = page.get_by_label("CSS-селектор")
    expr.fill("p")
    expr.press("Enter")
    expect(page.locator(".quiz-verdict")).to_have_text("✅ Верно")
    assert not errors, errors
