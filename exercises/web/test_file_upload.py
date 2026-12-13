import re

from playwright.sync_api import Page, expect


def test_file_upload(page: Page):
    page.goto("/play/file-upload")

    # TODO: твой код здесь
    page.locator('label[@class="btn"]').set_input_files({"name": "me.png", "mimeType": "image/png", "buffer": b"fake"})
    page.locator('button[@id="attach"]').set_input_files('report.csv')
    expect(page.get_by_test_id("mission-status")).to_have_attribute("data-status", "success")
