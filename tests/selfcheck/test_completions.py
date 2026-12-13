"""Словарь автодополнения собирается из установленного Playwright — после его обновления он не должен опустеть."""

from app import create_app


def test_completions_follow_playwright_api():
    data = create_app().test_client().get("/api/completions").get_json()
    page = {m["n"]: m for m in data["types"]["Page"]}
    locator = {m["n"]: m for m in data["types"]["Locator"]}

    # Цепочки: редактор выводит тип выражения по тому, что возвращают методы
    assert page["get_by_role"]["r"] == "Locator"
    assert page["keyboard"]["r"] == "Keyboard"
    assert page["expect_popup"]["r"] == "Event:Page"
    assert locator["all"]["r"] == "Locator[]"
    # Аргументы и их допустимые значения
    role, *kwargs = page["get_by_role"]["p"]
    assert "button" in role["v"]
    assert [p["n"] for p in kwargs[:2]] == ["name", "exact"]
    assert "dialog" in next(p for p in page["on"]["p"] if p["n"] == "event")["v"]
    # Действия по селектору у page — устаревший стиль
    assert page["click"].get("old") and not locator["click"].get("old")
    assert {"to_have_text", "to_be_visible"} <= {m["n"] for m in data["types"]["LocatorAssertions"]}
