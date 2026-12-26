import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app.pipeline import fetch_and_download


class AiOnlyVisualModeTests(unittest.TestCase):
    def test_missing_cloudflare_configuration_fails_instead_of_using_stock(self):
        with tempfile.TemporaryDirectory() as tmp:
            with patch("app.cloudflare_images.is_configured", return_value=False):
                with self.assertRaisesRegex(RuntimeError, "stock footage fallback is disabled"):
                    fetch_and_download(Path(tmp), [{"index": 1, "text": "A narrated scene"}])


if __name__ == "__main__":
    unittest.main()
