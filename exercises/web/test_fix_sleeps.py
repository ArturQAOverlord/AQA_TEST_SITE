import re

from playwright.sync_api import Page, expect


def test_fix_sleeps(page: Page):
    page.goto("/play/fix-sleeps")
    page.click("text=Сгенерировать")
    expect(page.locator(".result")).to_be_visible(timeout=9000)
    page.click("text=Скачать")
    # TODO: твой код здесь

    expect(page.get_by_test_id("mission-status")).to_have_attribute("data-status", "success")
