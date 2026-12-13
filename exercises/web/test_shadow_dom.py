import re

from playwright.sync_api import Page, expect


def test_shadow_dom(page: Page):
    page.goto("/play/shadow-dom")

    # TODO: твой код здесь
    page.get_by_role('textbox', name='Никнейм').fill('neo')
    page.get_by_role('button', name='Сохранить').click()
    expect(page.get_by_test_id("mission-status")).to_have_attribute("data-status", "success")
