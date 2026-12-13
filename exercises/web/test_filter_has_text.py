import re

from playwright.sync_api import Page, expect


def test_filter_has_text(page: Page):
    page.goto("/play/filter-has-text")

    # TODO: твой код здесь
    page.get_by_role('listitem').filter(has_text='Скидка').get_by_role('button', name='В корзину').click()
    expect(page.get_by_test_id("mission-status")).to_have_attribute("data-status", "success")
