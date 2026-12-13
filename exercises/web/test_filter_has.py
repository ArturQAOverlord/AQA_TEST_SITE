import re

from playwright.sync_api import Page, expect


def test_filter_has(page: Page):
    page.goto("/play/filter-has")

    # TODO: твой код здесь
    needed = page.get_by_role('listitem').filter(has=page.get_by_test_id('icon-pinned')).get_by_role('button', name='Выполнить').click()
    expect(page.get_by_test_id("mission-status")).to_have_attribute("data-status", "success")
