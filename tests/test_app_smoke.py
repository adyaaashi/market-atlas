"""Streamlit startup smoke tests for the visible application pages."""
import unittest
from pathlib import Path

from streamlit.testing.v1 import AppTest


class ApplicationSmokeTests(unittest.TestCase):
    def test_visible_pages_render_without_exceptions_on_seed_data(self):
        root = Path(__file__).resolve().parents[1]
        app_path = root / "app.py"
        pages = [
            "Market Map",
            "Company Explorer",
            "News Monitor",
            "Stock Similarity",
            "DCF Valuation",
            "Relationship Tracker",
            "Ecosystem Graph",
            "Relationship Evaluation",
            "Methodology",
            "About",
        ]

        app = AppTest.from_file(str(app_path))
        for page in pages:
            with self.subTest(page=page):
                app.session_state["atlas_navigation"] = page
                app.run(timeout=45)
                self.assertEqual(
                    len(app.exception),
                    0,
                    msg=f"{page} raised a Streamlit exception: "
                    + "; ".join(str(item.message) for item in app.exception),
                )


if __name__ == "__main__":
    unittest.main()
