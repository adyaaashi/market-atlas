
import csv
import feedparser
import hashlib
import calendar

from pathlib import Path
from datetime import datetime, timezone, timedelta


# ==========================================
# MARKET ATLAS — CONTINUOUS NEWS COLLECTION
# ==========================================

BASE_DIR = Path(__file__).parent.parent
DATA_DIR = BASE_DIR / "data"

SOURCES_FILE = DATA_DIR / "sources.csv"
NEWS_FILE = DATA_DIR / "news_inbox.csv"
STATE_FILE = DATA_DIR / "source_state.csv"

OVERLAP_DAYS = 7


def read_csv(file_path):
    if not file_path.exists():
        return []

    with open(file_path, "r", encoding="utf-8-sig", newline="") as file:
        return list(csv.DictReader(file, skipinitialspace=True))


def write_csv(file_path, fields, rows):
    with open(file_path, "w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def stable_article_id(url):
    """Create a consistent ID from an article URL."""
    return hashlib.sha256(url.encode("utf-8")).hexdigest()[:16]


def get_published_date(entry):
    """Read an article's publication date when available."""

    parsed_date = (
        entry.get("published_parsed")
        or entry.get("updated_parsed")
    )

    if not parsed_date:
        return ""

    timestamp = calendar.timegm(parsed_date)

    return datetime.fromtimestamp(
        timestamp, timezone.utc
    ).isoformat()


def parse_timestamp(value):
    if not value:
        return None

    try:
        return datetime.fromisoformat(
            value.replace("Z", "+00:00")
        )
    except ValueError:
        return None


def save_news(articles):
    fields = [
        "article_id",
        "source_id",
        "source_name",
        "title",
        "published",
        "url",
        "summary",
        "collected_at"
    ]

    write_csv(NEWS_FILE, fields, articles)


def save_source_state(states):
    fields = [
        "source_id",
        "last_checked",
        "status"
    ]

    write_csv(STATE_FILE, fields, states)


def collect_news():

    print("\nMARKET ATLAS — CONTINUOUS COLLECTION\n")

    sources = read_csv(SOURCES_FILE)
    existing_articles = read_csv(NEWS_FILE)
    states = read_csv(STATE_FILE)

    # Remember previously collected article URLs.
    existing_urls = {
        article["url"]
        for article in existing_articles
        if article.get("url")
    }

    # Look up the previous check time for each source.
    state_lookup = {
        state["source_id"]: state
        for state in states
    }

    collected_at = datetime.now(timezone.utc).isoformat()

    new_articles = []

    for source in sources:

        if source.get("enabled", "").lower() != "true":
            continue

        source_id = source["source_id"]
        source_name = source["name"]
        feed_url = source["feed_url"]

        previous_state = state_lookup.get(source_id, {})
        last_checked = parse_timestamp(
            previous_state.get("last_checked", "")
        )

        print(f"Checking: {source_name}")

        try:
            feed = feedparser.parse(feed_url)

            if getattr(feed, "status", 200) >= 400:
                raise ValueError(
                    f"Feed returned HTTP {feed.status}"
                )

            if feed.bozo and not feed.entries:
                raise ValueError("Could not read the RSS feed.")

            source_new_count = 0

            # Recheck a seven-day overlap to catch delayed feed entries.
            cutoff = None

            if last_checked:
                cutoff = last_checked - timedelta(days=OVERLAP_DAYS)

            for entry in feed.entries:

                url = entry.get("link", "").strip()

                if not url or url in existing_urls:
                    continue

                published = get_published_date(entry)
                published_time = parse_timestamp(published)

                # On the first check, preserve all available history.
                # On later checks, use the overlap window.
                if (
                    cutoff
                    and published_time
                    and published_time < cutoff
                ):
                    continue

                article = {
                    "article_id": stable_article_id(url),
                    "source_id": source_id,
                    "source_name": source_name,
                    "title": entry.get("title", "Untitled").strip(),
                    "published": published,
                    "url": url,
                    "summary": entry.get(
                        "summary",
                        entry.get("description", "")
                    ),
                    "collected_at": collected_at
                }

                new_articles.append(article)
                existing_urls.add(url)
                source_new_count += 1

            print(f"  New articles: {source_new_count}")

            # Only update the timestamp after a successful check.
            state_lookup[source_id] = {
                "source_id": source_id,
                "last_checked": collected_at,
                "status": "Success"
            }

        except Exception as error:

            print(f"  Collection error: {error}")

            # Preserve the previous successful check time.
            state_lookup[source_id] = {
                "source_id": source_id,
                "last_checked": previous_state.get(
                    "last_checked", ""
                ),
                "status": "Failed"
            }

    # Preserve all previously collected articles.
    all_articles = existing_articles + new_articles

    save_news(all_articles)

    # Save the latest source-checking information.
    updated_states = list(state_lookup.values())
    save_source_state(updated_states)

    # Rebuild relationship candidates whenever new article data is collected.
    try:
        from discover_relationships import discover_relationships
        discovered = discover_relationships()
        print(f"Relationship candidates discovered: {len(discovered)}")
    except Exception as error:
        print(f"Relationship discovery error: {error}")

    # Refresh the shared intelligence database after every collection run.
    try:
        from intelligence_engine import build_intelligence
        intelligence = build_intelligence()
        print(f"Article findings extracted: {intelligence['summary']['findings']}")
    except Exception as error:
        print(f"Article intelligence error: {error}")

    print("\n--------------------------------")
    print(f"New articles collected: {len(new_articles)}")
    print(f"Total articles stored: {len(all_articles)}")
    print(f"Sources tracked: {len(updated_states)}")
    print(f"Saved to: {NEWS_FILE}")
    print("--------------------------------\n")


if __name__ == "__main__":
    collect_news()
