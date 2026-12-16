"""Bounded full-text acquisition for relationship evidence."""
import csv
import hashlib
import html
import json
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from html.parser import HTMLParser
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

BASE_DIR = Path(__file__).resolve().parent.parent
CACHE_FILE = BASE_DIR / "data" / "article_text_cache.csv"
CACHE_FIELDS = ["url", "content_hash", "text", "fetched_at"]
MAX_BYTES = 1_500_000
MAX_TEXT = 80_000
USER_AGENT = "MarketAtlas/0.3 (relationship research; +https://github.com/adyaaashi/market-atlas)"


class ArticleTextParser(HTMLParser):
    SKIP = {"script", "style", "noscript", "svg", "nav", "footer", "header", "aside", "form"}
    BLOCK = {"p", "h1", "h2", "h3", "h4", "li", "blockquote", "article", "main", "section"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.skip_depth = 0
        self.current = []
        self.paragraphs = []
        self.jsonld_depth = 0
        self.jsonld_parts = []

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        attrs = dict(attrs)
        if tag in self.SKIP:
            self.skip_depth += 1
            return
        if self.skip_depth:
            return
        if tag in self.BLOCK and self.current:
            self._flush()
        if tag == "script" and "ld+json" in (attrs.get("type") or "").lower():
            self.jsonld_depth += 1

    def handle_endtag(self, tag):
        tag = tag.lower()
        if tag in self.SKIP and self.skip_depth:
            self.skip_depth -= 1
            return
        if self.skip_depth:
            return
        if tag in self.BLOCK:
            self._flush()
        if tag == "script" and self.jsonld_depth:
            self.jsonld_depth -= 1

    def handle_data(self, data):
        if self.skip_depth:
            return
        value = re.sub(r"\s+", " ", html.unescape(data or "")).strip()
        if not value:
            return
        self.current.append(value)
        if self.jsonld_depth:
            self.jsonld_parts.append(value)

    def _flush(self):
        value = re.sub(r"\s+", " ", " ".join(self.current)).strip()
        if len(value) >= 35:
            self.paragraphs.append(value)
        self.current = []

    def text(self):
        self._flush()
        body = "\n".join(self.paragraphs)
        for raw in self.jsonld_parts:
            try:
                payload = json.loads(raw)
            except (TypeError, json.JSONDecodeError):
                continue
            stack = payload if isinstance(payload, list) else [payload]
            while stack:
                item = stack.pop()
                if isinstance(item, dict):
                    article_body = item.get("articleBody")
                    if isinstance(article_body, str) and len(article_body) > len(body):
                        body = article_body
                    if isinstance(item.get("@graph"), list):
                        stack.extend(item["@graph"])
        return re.sub(r"\n{2,}", "\n", body)[:MAX_TEXT].strip()


def extract_article_text(markup):
    parser = ArticleTextParser()
    parser.feed(markup or "")
    return parser.text()


def _read_cache():
    if not CACHE_FILE.exists():
        return {}
    with CACHE_FILE.open("r", encoding="utf-8-sig", newline="") as handle:
        return {row.get("url", ""): row.get("text", "") for row in csv.DictReader(handle)
                if row.get("url") and row.get("text")}


def _write_cache(cache):
    CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
    temporary = CACHE_FILE.with_suffix(".csv.tmp")
    with temporary.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CACHE_FIELDS)
        writer.writeheader()
        for url, text in sorted(cache.items()):
            writer.writerow({"url": url, "content_hash": hashlib.sha256(text.encode("utf-8")).hexdigest(),
                             "text": text, "fetched_at": ""})
    temporary.replace(CACHE_FILE)


def fetch_article_text(url, timeout=12):
    if not url or not url.startswith(("http://", "https://")):
        return ""
    request = Request(url, headers={"User-Agent": USER_AGENT, "Accept": "text/html,application/xhtml+xml"})
    try:
        with urlopen(request, timeout=timeout) as response:
            content_type = (response.headers.get("Content-Type") or "").lower()
            if content_type and not any(kind in content_type for kind in ("html", "xml")):
                return ""
            payload = response.read(MAX_BYTES + 1)[:MAX_BYTES]
            markup = payload.decode(response.headers.get_content_charset() or "utf-8", errors="replace")
        return extract_article_text(markup)
    except (HTTPError, URLError, TimeoutError, OSError, ValueError):
        return ""


def enrich_articles_with_full_text(articles, limit=80, fetcher=None):
    cache = _read_cache()
    fetcher = fetcher or fetch_article_text
    enriched = [dict(article) for article in articles]
    eligible = sorted(
        (i for i, article in enumerate(enriched)
         if article.get("url") and not (article.get("full_text") or article.get("article_text") or article.get("content"))
         and article.get("url") not in cache),
        key=lambda i: enriched[i].get("published", ""), reverse=True,
    )[:max(0, limit)]
    changed = False
    # A small bounded worker pool avoids making discovery take many minutes
    # when several publishers have slow response times.
    with ThreadPoolExecutor(max_workers=4) as pool:
        futures = {
            pool.submit(fetcher, enriched[index].get("url", "")): enriched[index].get("url", "")
            for index in eligible
        }
        for future in as_completed(futures):
            url = futures[future]
            try:
                text = future.result()
            except Exception:
                text = ""
            if text and len(text) >= 120:
                cache[url] = text[:MAX_TEXT]
                changed = True
    if changed:
        _write_cache(cache)
    for article in enriched:
        body = article.get("full_text") or article.get("article_text") or article.get("content") or cache.get(article.get("url", ""), "")
        if body:
            article["full_text"] = body
    return enriched
