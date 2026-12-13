import re

from playwright.sync_api import Page, expect


def test_select_option(page: Page):
    page.goto("/play/select-option")

    # TODO: твой код здесь
    page.get_by_label('Страна').select_option('Казахстан')
    page.get_by_label('Опыт').select_option(value="senior")
    page.get_by_label('Языки').select_option(['Python', 'JavaScript'])
    page.get_by_role('button', name='Сохранить').click()
    expect(page.get_by_test_id("mission-status")).to_have_attribute("data-status", "success")
