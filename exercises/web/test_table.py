import re

from playwright.sync_api import Page, expect


def test_table(page: Page):
    page.goto("/play/table")

    # TODO: твой код здесь
    page.locator('tr').filter(has=page.get_by_role('cell', name='QA', exact=True)).filter(has=page.get_by_role('cell', name='Анна Смирнова', exact=True)).get_by_role('button', name='Изменить').click()
    expect(page.get_by_test_id("mission-status")).to_have_attribute("data-status", "success")
