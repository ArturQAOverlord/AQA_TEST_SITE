import io
import json
import re
from pathlib import Path

import allure
import pytest
from PIL import Image, ImageChops
from playwright.sync_api import Page, expect


def assert_passed(page: Page):
    expect(page.get_by_test_id("mission-status")).to_have_attribute("data-status", "success")


SNAPSHOTS = Path(__file__).parent / "__snapshots__"


def assert_matches_snapshot(image: bytes, name: str, max_diff_ratio: float = 0.001) -> None:
    """Сравнивает скриншот с эталоном; если эталона нет — сохраняет его."""
    baseline = SNAPSHOTS / name
    if not baseline.exists():
        SNAPSHOTS.mkdir(exist_ok=True)
        baseline.write_bytes(image)
        return
    expected = Image.open(baseline).convert("RGB")
    actual = Image.open(io.BytesIO(image)).convert("RGB")
    assert actual.size == expected.size, f"размер изменился: {expected.size} → {actual.size}"
    # Пиксель считается изменённым, если разница яркости больше 16 из 255 — так не мешает сглаживание
    diff = ImageChops.difference(expected, actual).convert("L").point(lambda v: 255 if v > 16 else 0)
    ratio = diff.histogram()[255] / (expected.width * expected.height)
    assert ratio <= max_diff_ratio, f"отличается {ratio:.2%} пикселей (допустимо {max_diff_ratio:.2%})"


def test_allure_steps(page: Page):
    with allure.step("Открыть страницу подписки"):
        page.goto("/play/allure-steps")
    with allure.step("Выбрать тариф Pro и указать email"):
        page.get_by_label("Pro").check()
        page.get_by_label("Email").fill("me@aqa.lab")
    with allure.step("Оформить подписку"):
        page.get_by_role("button", name="Оформить").click()
        expect(page.get_by_role("status")).to_have_text("Подписка Pro оформлена")
    allure.attach(page.screenshot(), name="Итог", attachment_type=allure.attachment_type.PNG)
    assert_passed(page)


def test_trace_debug(page: Page):
    # В trace: SALE10 истёк, действующий промокод — AUTUMN26
    page.goto("/play/trace-debug")
    page.get_by_placeholder("Промокод").fill("AUTUMN26")
    page.get_by_role("button", name="Применить").click()
    expect(page.get_by_test_id("total")).to_have_text("Итого: 8100 ₽")
    page.get_by_role("button", name="Оплатить").click()
    assert_passed(page)


def test_visual_regression(page: Page):
    page.goto("/play/visual-regression")
    page.get_by_role("button", name="Показать отчёт").click()
    chart = page.get_by_test_id("sales-chart")
    image = chart.screenshot(animations="disabled", mask=[page.get_by_test_id("updated-at")])
    assert_matches_snapshot(image, "visual-regression.png")
    assert_passed(page)


# ---------- отчёт Allure: метки, шаги с параметрами, вложения, окружение ----------

@pytest.fixture(scope="session", autouse=True)
def allure_environment(request, browser_name, base_url):
    """environment.properties — блок «Окружение» в отчёте; без --alluredir отчёта нет, и писать некуда."""
    results = request.config.getoption("--alluredir")
    if results:
        Path(results).mkdir(parents=True, exist_ok=True)
        (Path(results) / "environment.properties").write_text(
            f"Browser={browser_name}\nBase_URL={base_url}\n", encoding="utf-8")


@allure.step("Войти как {username}")
def login(page: Page, username: str, password: str):
    with allure.step("Заполнить форму входа"):
        page.get_by_label("Логин").fill(username)
        page.get_by_label("Пароль").fill(password)
    page.get_by_role("button", name="Войти").click()
    expect(page.get_by_text(f"Вы вошли как {username}")).to_be_visible()


@allure.step("Оформить билет {route}")
def order_ticket(page: Page, route: str) -> dict:
    page.get_by_label("Маршрут").select_option(route)
    page.get_by_role("button", name="Оформить заказ").click()
    expect(page.get_by_role("status")).to_have_text(re.compile(r"Заказ № A-\d+ оформлен"))
    return {"number": page.get_by_test_id("order-number").inner_text(), "route": route,
            "price": page.get_by_test_id("order-price").inner_text()}


@allure.feature("Заказы")
@allure.story("Покупка билета")
@allure.severity(allure.severity_level.CRITICAL)
@allure.title("Студент покупает билет Москва → Казань")
@allure.link("https://tracker.example/REQ-12", name="REQ-12: покупка билета")
def test_allure_report(page: Page):
    with allure.step("Открыть кассу"):
        page.goto("/play/allure-report")
    login(page, "student", "playwright123")
    order = order_ticket(page, "Москва → Казань")
    with allure.step("Проверить заказ"):
        assert order["price"] == "2 750 ₽"
        allure.attach(json.dumps(order, ensure_ascii=False, indent=2), name="Заказ",
                      attachment_type=allure.attachment_type.JSON)
        allure.attach(page.screenshot(), name="Итог", attachment_type=allure.attachment_type.PNG)
    assert_passed(page)
