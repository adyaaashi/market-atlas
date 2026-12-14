
import csv
import re
from pathlib import Path
from datetime import datetime, timezone

BASE_DIR = Path(__file__).parent.parent
DATA_DIR = BASE_DIR / "data"

NEWS_FILE = DATA_DIR / "news_inbox.csv"
ENTITIES_FILE = DATA_DIR / "entities.csv"
OUTPUT_FILE = DATA_DIR / "article_entities.csv"


def read_csv(file_path):
    with open(file_path, "r", encoding="utf-8-sig", newline="") as file:
        return list(csv.DictReader(file))


def write_csv(file_path, fields, rows):
    with open(file_path, "w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def find_entity_mentions(text, entities):
    matches = []

    for entity in entities:
        name = entity["name"].strip()

        if not name:
            continue

        pattern = r"(?<!\w)" + re.escape(name) + r"(?!\w)"

        if re.search(pattern, text, re.IGNORECASE):
            matches.append(entity)

    return matches


def process_articles():
    print("\nMARKET ATLAS — ARTICLE PROCESSING\n")

    articles = read_csv(NEWS_FILE)
    entities = read_csv(ENTITIES_FILE)

    results = []
    processed_count = 0

    for article in articles:
        title = article.get("title", "")
        summary = article.get("summary", "")
        text = title + " " + summary

        matches = find_entity_mentions(text, entities)

        for entity in matches:
            results.append({
                "article_id": article["article_id"],
                "entity_id": entity["entity_id"],
                "entity_name": entity["name"],
                "entity_type": entity["entity_type"],
                "article_title": title,
                "article_url": article["url"],
                "published": article.get("published", ""),
                "match_location": "Title or summary"
            })

        processed_count += 1

    fields = [
        "article_id",
        "entity_id",
        "entity_name",
        "entity_type",
        "article_title",
        "article_url",
        "published",
        "match_location"
    ]

    write_csv(OUTPUT_FILE, fields, results)

    print("--------------------------------")
    print(f"Articles processed: {processed_count}")
    print(f"Entity mentions found: {len(results)}")
    print(f"Unique entities identified: {len(set(row['entity_id'] for row in results))}")
    print(f"Saved to: {OUTPUT_FILE}")
    print("--------------------------------")


if __name__ == "__main__":
    process_articles()
