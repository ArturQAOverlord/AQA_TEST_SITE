import re

from playwright.sync_api import Page, expect


def test_alt_title(page: Page):
    page.goto("/play/alt-title")

    # TODO: твой код здесь
    page.get_by_alt_text('Море').click()
    page.get_by_title('Добавить в избранное').click()
    expect(page.get_by_test_id("mission-status")).to_have_attribute("data-status", "success")
