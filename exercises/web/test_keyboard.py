import re

from playwright.sync_api import Page, expect


def test_keyboard(page: Page):
    page.goto("/play/keyboard")

    # TODO: твой код здесь
    page.get_by_role('textbox', name='Сообщение…').press_sequentially('Привет')
    page.keyboard.press('Enter')
    page.get_by_role('button', name='Настройки').click()
    page.keyboard.press('Escape')
    page.keyboard.press('Control+K')
    expect(page.get_by_test_id("mission-status")).to_have_attribute("data-status", "success")
