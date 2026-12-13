import re

from playwright.sync_api import Page, expect


def test_mock_empty(page: Page):
    page.goto("/play/mock-empty")

    # TODO: твой код здесь
    page.route('**/api/orders', lambda route: route.fulfill(status=200, json={}))
    page.get_by_role('button', name='Мои заказы').click()
    expect(page.get_by_text('У вас пока нет заказов')).to_be_visible()
    expect(page.get_by_role('link', name='Перейти в каталог')).to_be_visible()
    expect(page.get_by_role("table")).to_have_count(0)
    
    expect(page.get_by_test_id("mission-status")).to_have_attribute("data-status", "success")
