import re

from playwright.sync_api import Page, expect


def test_by_placeholder(page: Page):
    page.goto("/play/by-placeholder")

    # TODO: твой код здесь
    page.get_by_placeholder('Поиск по каталогу').fill('наушники')
    page.get_by_placeholder('Поиск по каталогу').press('Enter')
    expect(page.get_by_test_id("mission-status")).to_have_attribute("data-status", "success")
