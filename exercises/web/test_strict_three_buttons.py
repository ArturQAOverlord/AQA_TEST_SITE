import re

from playwright.sync_api import Page, expect


def test_strict_three_buttons(page: Page):
    page.goto("/play/strict-three-buttons")

    # TODO: твой код здесь
    page.locator('[class="card stack"]').filter(has_text='Архив').get_by_role('button', name='Удалить').click()
    expect(page.get_by_test_id("mission-status")).to_have_attribute("data-status", "success")
    