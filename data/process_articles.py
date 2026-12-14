import csv
import re
from pathlib import Path

BASE_DIR = Path(__file__).parent.parent
DATA_DIR = BASE_DIR / "data"

NEWS_FILE = DATA_DIR / "news_inbox.csv"
ENTITIES_FILE = DATA_DIR / "entities.csv"
OUTPUT_FILE = DATA_DIR / "article_entities.csv"

OUTPUT_FIELDS = [
    "article_id",
    "entity_id",
    "entity_name",
    "entity_type",
    "article_title",
    "article_url",
    "published",
    "match_location",
    "match_strength",
    "review_status",
]


def read_csv(file_path):
    if not file_path.exists():
        raise FileNotFoundError(f"Required file not found: {file_path}")
    with file_path.open("r", encoding="utf-8-sig", newline="") as file:
        return list(csv.DictReader(file, skipinitialspace=True))


def write_csv(file_path, fields, rows):
    # Write to a temporary file first so an interrupted run does not leave
    # the existing output half-written.
    temporary_path = file_path.with_suffix(file_path.suffix + ".tmp")
    with temporary_path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
    temporary_path.replace(file_path)


def make_pattern(name):
    """Match a complete entity name, not a substring inside another word."""
    escaped = re.escape(name.strip())
    return re.compile(r"(?<!\w)" + escaped + r"(?!\w)", re.IGNORECASE)


def find_entity_mentions(title, summary, entities):
    matches = []

    for entity in entities:
        name = (entity.get("name") or "").strip()
        if not name:
            continue

        pattern = make_pattern(name)
        title_match = bool(pattern.search(title or ""))
        summary_match = bool(pattern.search(summary or ""))

        if not title_match and not summary_match:
            continue

        if title_match and summary_match:
            location = "Title and summary"
            strength = "Title mention"
        elif title_match:
            location = "Title"
            strength = "Title mention"
        else:
            location = "Summary"
            strength = "Summary-only mention"

        matches.append({
            "entity": entity,
            "match_location": location,
            "match_strength": strength,
        })

    return matches


def process_articles():
    print("\nMARKET ATLAS — ARTICLE ENTITY DISCOVERY\n")

    articles = read_csv(NEWS_FILE)
    entities = read_csv(ENTITIES_FILE)

    required_entity_columns = {"entity_id", "name", "entity_type"}
    if entities and not required_entity_columns.issubset(entities[0]):
        raise ValueError("entities.csv must include entity_id, name, and entity_type.")

    results = []
    for article in articles:
        title = article.get("title") or ""
        summary = article.get("summary") or ""
        mentions = find_entity_mentions(title, summary, entities)

        for mention in mentions:
            entity = mention["entity"]
            results.append({
                "article_id": article.get("article_id", ""),
                "entity_id": entity.get("entity_id", ""),
                "entity_name": entity.get("name", ""),
                "entity_type": entity.get("entity_type", ""),
                "article_title": title,
                "article_url": article.get("url", ""),
                "published": article.get("published", ""),
                "match_location": mention["match_location"],
                "match_strength": mention["match_strength"],
                "review_status": "Needs relevance review",
            })

    write_csv(OUTPUT_FILE, OUTPUT_FIELDS, results)

    matched_articles = len({row["article_id"] for row in results})
    matched_entities = len({row["entity_id"] for row in results})

    print("--------------------------------")
    print(f"Articles scanned: {len(articles)}")
    print(f"Articles with possible entity mentions: {matched_articles}")
    print(f"Potential entity mentions: {len(results)}")
    print(f"Unique entities mentioned: {matched_entities}")
    print("All matches are flagged for relevance review.")
    print(f"Saved to: {OUTPUT_FILE}")
    print("--------------------------------")


if __name__ == "__main__":
    process_articles()
