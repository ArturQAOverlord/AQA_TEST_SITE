import re

from playwright.sync_api import Page, expect


def test_login_form(page: Page):
    page.goto("/play/login-form")

    # TODO: твой код здесь
    page.get_by_label('Логин').fill('student')
    page.get_by_label('Пароль').fill('playwright123')
    page.locator('#remember').check()
    page.get_by_role('button', name='Войти').click()
    expect(page.get_by_test_id("mission-status")).to_have_attribute("data-status", "success")
