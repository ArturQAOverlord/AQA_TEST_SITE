import re

from playwright.sync_api import Page, expect


def test_state_assertions(page: Page):
    page.goto("/play/state-assertions")

    # TODO: твой код здесь
    expect(page.get_by_role('button', name='Зарегистрироваться')).to_be_disabled()
    expect(page.get_by_role('textbox', name='Логин')).not_to_be_editable()
    expect(page.get_by_role('textbox', name='Логин')).not_to_be_empty()
    expect(page.get_by_role('textbox', name='Email')).to_be_editable()
    page.get_by_role('textbox', name='Email').type('me@aqa.lab')
    expect(page.get_by_role('checkbox', name='Принимаю условия')).not_to_be_checked()
    page.get_by_role('checkbox', name='Принимаю условия').check()
    expect(page.get_by_role('checkbox', name='Принимаю условия')).to_be_checked()
    expect(page.get_by_role('button', name='Зарегистрироваться')).to_be_enabled()
    page.get_by_role('button', name='Зарегистрироваться').click()
    expect(page.get_by_test_id("mission-status")).to_have_attribute("data-status", "success")
