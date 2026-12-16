import unittest
import tempfile
from pathlib import Path
from unittest.mock import patch
from data import article_text as article_text_module
from data.article_text import extract_article_text, enrich_articles_with_full_text


class ArticleTextTests(unittest.TestCase):
    def test_extracts_article_paragraphs_and_ignores_navigation(self):
        markup = """<html><body><nav>Microsoft partners with OpenAI navigation</nav>
        <main><article><h1>Company announcement</h1>
        <p>Microsoft and OpenAI announced a multi-year strategic partnership
        covering infrastructure, research, and product deployment.</p>
        <p>The agreement includes additional compute capacity for training.</p>
        </article></main><footer>Subscribe now</footer></body></html>"""
        text = extract_article_text(markup)
        self.assertIn("multi-year strategic partnership", text)
        self.assertNotIn("Subscribe now", text)
        self.assertNotIn("navigation", text)

    def test_enrichment_uses_full_text_without_mutating_source_record(self):
        calls = []
        articles = [{"url": "https://example.test/story", "title": "Story", "summary": "Brief"}]
        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(article_text_module, "CACHE_FILE", Path(tmp) / "cache.csv"):
                result = enrich_articles_with_full_text(
                    articles, limit=1,
                    fetcher=lambda url: calls.append(url) or ("A full article body " * 12),
                )
        self.assertEqual(len(calls), 1)
        self.assertIn("full article body", result[0]["full_text"])
        self.assertNotIn("full_text", articles[0])


if __name__ == "__main__":
    unittest.main()
