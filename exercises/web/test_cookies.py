import re

from playwright.sync_api import Page, expect
urlka = 'http://127.0.0.1:5000/play/cookies'

def test_cookies(page: Page):
    page.context.add_cookies([{"name": "beta", "value": "on", "url": urlka}])
    page.goto("/play/cookies")
    # TODO: твой код здесь
    page.get_by_role('button', name='Попробовать новый редактор').click()
    koks = {i['name']: i for i in page.context.cookies()}
    assert koks["beta"]["value"] == "on"
    expect(page.get_by_test_id("mission-status")).to_have_attribute("data-status", "success")
