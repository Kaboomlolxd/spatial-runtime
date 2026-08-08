import json
import tempfile
import unittest
from pathlib import Path
from threading import Thread
from urllib.request import Request, urlopen

from spatial.studio import create_studio_server

DRAWING = (
    "from spatial import Circle, Scene\n"
    "scene = Scene(80, 80)\n"
    "scene.add(Circle((40, 40), 12, id='dot', style={'fill':'#54a8ff'}))\n"
)


class StudioTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        root = Path(self.temporary.name)
        self.source = root / "drawing.py"
        self.source.write_text(DRAWING, encoding="utf-8")
        self.server = create_studio_server(self.source, port=0, debounce=0)
        self.thread = Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        host, port = self.server.server_address
        self.base = f"http://{host}:{port}"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)
        self.temporary.cleanup()

    def get(self, path, *, binary=False):
        with urlopen(self.base + path, timeout=3) as response:
            payload = response.read()
            return payload if binary else json.loads(payload)

    def post(self, path, body=None):
        request = Request(
            self.base + path,
            data=json.dumps(body or {}).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urlopen(request, timeout=3) as response:
            return json.loads(response.read())

    def test_assets_and_read_endpoints(self):
        self.assertIn(b"Spatial Studio", self.get("/", binary=True))
        self.assertIn(b"makePatch", self.get("/core.js", binary=True))
        self.assertTrue(self.get("/api/status")["ready"])
        self.assertEqual(self.get("/api/scene")["schema"], "spatial.scene")
        self.assertEqual(self.get("/api/canvas")["schema"], "spatial.canvas")
        self.assertEqual(self.get("/api/inspection")["schema"], "spatial.inspection")
        self.assertIn(b'data-spatial-id="dot"', self.get("/api/svg", binary=True))
        self.assertEqual(self.get("/api/export")["schema"], "spatial.scene")

    def test_patch_preview_history_and_reload(self):
        patch = {
            "schema": "spatial.patch",
            "schema_version": 1,
            "label": "Move dot",
            "operations": [{"op": "move", "target": "dot", "dx": 8, "dy": 0}],
        }
        preview = self.post("/api/preview", patch)
        self.assertTrue(preview["dry_run"])
        self.assertFalse(preview["applied"])
        self.assertEqual(
            self.get("/api/scene")["nodes"][0]["geometry"]["center"], [40.0, 40.0]
        )
        applied = self.post("/api/patch", patch)
        self.assertTrue(applied["applied"])
        self.assertEqual(
            self.get("/api/scene")["nodes"][0]["geometry"]["center"], [48.0, 40.0]
        )
        self.assertTrue(self.post("/api/undo")["changed"])
        self.assertEqual(
            self.get("/api/scene")["nodes"][0]["geometry"]["center"], [40.0, 40.0]
        )
        self.assertTrue(self.post("/api/redo")["changed"])
        self.assertTrue(self.post("/api/reload")["ok"])
        self.assertEqual(
            self.get("/api/scene")["nodes"][0]["geometry"]["center"], [40.0, 40.0]
        )


if __name__ == "__main__":
    unittest.main()
