import re

from playwright.sync_api import Page, expect


def test_checkbox_radio(page: Page):
    page.goto("/play/checkbox-radio")

    # TODO: твой код здесь
    page.locator('input[type=radio][value="dark"]').check()
    page.locator('input[type="checkbox"][id="email"]').uncheck()
    page.locator('input[type="checkbox"][id="push"]').check()
    page.locator('input[type="checkbox"][id="sms"]').uncheck()
    page.get_by_role('button', name='Сохранить').click()
    expect(page.get_by_test_id("mission-status")).to_have_attribute("data-status", "success")
