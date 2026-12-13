import re

from playwright.sync_api import Page, expect


def test_exact_match(page: Page):
    page.goto("/play/exact-match")

    # TODO: твой код здесь
    page.get_by_role("button", name="Сохранить", exact=True).click()
    expect(page.get_by_test_id("mission-status")).to_have_attribute("data-status", "success")
