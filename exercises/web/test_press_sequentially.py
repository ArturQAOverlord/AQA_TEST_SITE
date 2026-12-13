import re

from playwright.sync_api import Page, expect


def test_press_sequentially(page: Page):
    page.goto("/play/press-sequentially")
    page.get_by_role('textbox', name='Пакет PyPI').type('pytest')
    page.get_by_text('pytest-playwright', exact=True).click()
    # TODO: твой код здесь

    expect(page.get_by_test_id("mission-status")).to_have_attribute("data-status", "success")
