import tempfile
import unittest
from pathlib import Path

from woertle.app import create_app


class PreviewTests(unittest.TestCase):
    def test_preview_uses_only_the_configured_origin(self):
        with tempfile.TemporaryDirectory() as directory:
            for origin in ("", "https://example.org"):
                with self.subTest(origin=origin):
                    client = create_app(
                        {
                            "DATABASE": Path(directory) / "test.db",
                            "PUBLIC_ORIGIN": origin,
                        }
                    ).test_client()
                    html = client.get("/", base_url="https://untrusted.invalid").text
                    self.assertNotIn("untrusted.invalid", html)
                    if origin:
                        self.assertIn(
                            'content="https://example.org/static/social.png"', html
                        )
                        with client.get("/static/social.png") as image:
                            self.assertEqual(image.mimetype, "image/png")
                    else:
                        self.assertNotIn('property="og:image"', html)
