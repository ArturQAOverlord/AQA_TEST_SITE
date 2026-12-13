import re

from playwright.sync_api import Page, expect


def test_value_assertions(page: Page):
    page.goto("/play/value-assertions")
    # TODO: твой код здесь
    page.locator('#city').select_option(label='Казань')
    expect(page.locator('#zip')).to_have_value(value='420111')
    page.locator('#phone').fill('9991234567')
    expect(page.locator('#phone')).to_have_value(value='+7 (999) 123-45-67')
    expect(page.locator('#comment')).to_be_empty()
    expect(page.get_by_test_id("mission-status")).to_have_attribute("data-status", "success")
