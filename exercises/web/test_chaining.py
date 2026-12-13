import re

from playwright.sync_api import Page, expect


def test_chaining(page: Page):
    page.goto("/play/chaining")

    # TODO: твой код здесь
    page.get_by_role('region', name='Отправленные').get_by_role('listitem').filter(has=page.get_by_text("Отчёт за квартал", exact=True)).get_by_role('button', name='Открыть').click()
    expect(page.get_by_test_id("mission-status")).to_have_attribute("data-status", "success")
