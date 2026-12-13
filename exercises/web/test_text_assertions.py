import re

from playwright.sync_api import Page, expect


def test_text_assertions(page: Page):
    page.goto("/play/text-assertions")

    # TODO: твой код здесь
    page.get_by_role('button', name='Оформить заказ').click()
    expect(page.locator('[role="alert"]')).to_have_text(re.compile(r'  Заказ №[0-9]{5} успешно оформлен '))
    expect(page.locator('ul#next li').nth(0)).to_have_text('Мы соберём заказ')
    expect(page.locator('ul#next li').nth(1)).to_have_text('Курьер позвонит   заранее')
    expect(page.locator('ul#next li').nth(2)).to_have_text('Оплата при получении')
    expect(page.get_by_test_id("mission-status")).to_have_attribute("data-status", "success")
