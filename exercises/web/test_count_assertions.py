import re

from playwright.sync_api import Page, expect


def test_count_assertions(page: Page):
    page.goto("/play/count-assertions")
    
    # TODO: твой код здесь
    page.get_by_role('button', name='Добавить').nth(1).click()
    page.get_by_role('button', name='Добавить').nth(2).click()
    page.get_by_role('button', name='Добавить').nth(3).click()
    expect(page.get_by_role('button', name='Убрать')).to_have_count(3)
    expect(page.get_by_test_id('cart-count')).to_have_text('3')
    page.get_by_role('button', name='Убрать').nth(1).click()
    expect(page.get_by_role('button', name='Убрать')).to_have_count(2)
    expect(page.get_by_test_id('cart-count')).to_have_text('2')
    expect(page.get_by_test_id("mission-status")).to_have_attribute("data-status", "success")
