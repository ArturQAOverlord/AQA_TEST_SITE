import re

from playwright.sync_api import Page, expect


def test_test_id(page: Page):
    page.goto("/play/test-id")

    # TODO: твой код здесь
    page.get_by_test_id('plan-pro').click()
    expect(page.get_by_test_id("mission-status")).to_have_attribute("data-status", "success")
