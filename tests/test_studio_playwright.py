import importlib.util
import os
import tempfile
import unittest
from pathlib import Path
from threading import Thread

from spatial.studio import create_studio_server

RUN_PLAYWRIGHT = (
    os.environ.get("SPATIAL_PLAYWRIGHT") == "1"
    and importlib.util.find_spec("playwright") is not None
)

DRAWING = (
    "from spatial import Circle, Scene\n"
    "scene = Scene(120, 90)\n"
    "scene.add(Circle((60, 45), 14, id='dot', "
    "style={'fill':'#54a8ff'}, role='structural'))\n"
)


@unittest.skipUnless(
    RUN_PLAYWRIGHT,
    "set SPATIAL_PLAYWRIGHT=1 with Playwright installed",
)
class StudioPlaywrightSmokeTest(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.source = Path(self.temporary.name) / "drawing.py"
        self.source.write_text(DRAWING, encoding="utf-8")
        self.server = create_studio_server(self.source, port=0, debounce=0.02)
        self.thread = Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        host, port = self.server.server_address
        self.base = f"http://{host}:{port}"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)
        self.temporary.cleanup()

    def test_select_drag_diff_undo_blueprint_and_source_error_recovery(self):
        from playwright.sync_api import expect, sync_playwright

        with sync_playwright() as playwright:
            browser = playwright.chromium.launch()
            page = browser.new_page(viewport={"width": 1440, "height": 900})
            page.goto(self.base)
            expect(page.locator("#status-pill")).to_have_text("Ready")

            page.locator('.tree-row[data-id="dot"]').click()
            expect(page.locator("#inspector-title")).to_have_text("dot")
            shape = page.locator('[data-spatial-id="dot"]')
            box = shape.bounding_box()
            self.assertIsNotNone(box)
            assert box is not None
            page.mouse.move(
                box["x"] + box["width"] / 2,
                box["y"] + box["height"] / 2,
            )
            page.mouse.down()
            page.mouse.move(
                box["x"] + box["width"] / 2 + 30,
                box["y"] + box["height"] / 2,
            )
            with page.expect_response(
                lambda response: (
                    response.url.endswith("/api/patch")
                    and response.request.method == "POST"
                )
            ) as patch_response:
                page.mouse.up()
            self.assertTrue(patch_response.value.json()["applied"])
            expect(page.locator("#pixel-ratio")).not_to_have_text("")
            expect(page.locator("#undo-button")).to_be_enabled()

            page.locator("#undo-button").click()
            expect(page.locator("#redo-button")).to_be_enabled()
            page.locator("#blueprint-mode").click()
            expect(page.locator("#blueprint-mode")).to_have_class("active")

            self.source.write_text("this is invalid Python!", encoding="utf-8")
            expect(page.locator("#status-pill")).to_have_text(
                "Source error",
                timeout=10_000,
            )
            expect(page.locator('[data-spatial-id="dot"]')).to_be_visible()
            browser.close()


if __name__ == "__main__":
    unittest.main()
