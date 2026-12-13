import re

from playwright.sync_api import Page, expect


def test_wait_appear(page: Page):
    page.goto("/play/wait-appear")
    
    # TODO: твой код здесь
    page.get_by_role('button', name='Загрузить профиль').click()
    expect(page.get_by_role('button', name='Написать сообщение')).to_be_visible()
    page.get_by_role('button', name='Написать сообщение').click()
    expect(page.get_by_test_id("mission-status")).to_have_attribute("data-status", "success")
