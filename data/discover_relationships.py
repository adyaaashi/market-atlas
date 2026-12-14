"""Discover evidence-linked relationship candidates from collected article metadata.

This is a conservative rule-based discovery layer, not an automatic fact checker.
Every result remains a candidate until a person reviews the linked source.
"""
import csv
import hashlib
import re
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
ENTITIES_FILE = DATA_DIR / "entities.csv"
NEWS_FILE = DATA_DIR / "news_inbox.csv"
CANDIDATES_FILE = DATA_DIR / "relationship_candidates.csv"

FIELDS = [
    "candidate_id", "source_id", "target_id", "source_name", "target_name",
    "relationship_type", "confidence", "review_status", "article_title",
    "article_url", "published", "source_name_publication", "matched_entities",
    "discovery_reason",
]

# Aliases help the matcher recognize common names used in reporting.
ALIASES = {
    "C004": ["AWS", "Amazon Web Services"],
    "C006": ["Taiwan Semiconductor Manufacturing Company"],
    "C010": ["ChatGPT maker OpenAI"],
    "C013": ["Samsung"],
    "C019": ["Oracle Cloud"],
    "C022": ["Huawei Technologies"],
    "C034": ["Apple Inc."],
}

RELATION_PATTERNS = [
    ("acquisition", re.compile(r"\b(acquir(?:e|es|ed|ing)|acquisition|bought|buyout|merger|merg(?:e|ed|er))\b", re.I), 0.91),
    ("strategic_partnership", re.compile(r"\b(partner(?:s|ed|ing|ship)?|collaborat(?:e|es|ed|ion)|joint venture|strategic alliance|agreement with)\b", re.I), 0.86),
    ("investment", re.compile(r"\b(invest(?:s|ed|ment|ing)|funding round|stake in|backs|backed)\b", re.I), 0.84),
    ("manufacturing_or_supply", re.compile(r"\b(suppl(?:y|ies|ied|ier)|manufactur(?:e|es|ed|ing) for|fabricat(?:e|es|ed) for|wafer production|component supplier)\b", re.I), 0.82),
    ("compute_or_cloud", re.compile(r"\b(compute capacity|cloud capacity|cloud provider|host(?:s|ed|ing) on|powered by|runs on|cloud infrastructure)\b", re.I), 0.80),
    ("customer_or_deployment", re.compile(r"\b(customer of|adopt(?:s|ed|ing)|deploy(?:s|ed|ing)|uses [^.;]{0,70} platform|selected [^.;]{0,70} as)\b", re.I), 0.76),
    ("technology_integration", re.compile(r"\b(integrat(?:e|es|ed|ion)|interoperab(?:le|ility)|built with|works with)\b", re.I), 0.73),
]


def read_csv(path):
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def write_csv(path, rows):
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)


def compile_entity_patterns(entities):
    patterns = []
    for entity in entities:
        entity_id = entity.get("entity_id", "")
        name = entity.get("name", "")
        if not entity_id or not name:
            continue
        names = [name] + ALIASES.get(entity_id, [])
        # Longer aliases first; boundaries avoid matching short names inside words.
        for alias in sorted(set(names), key=len, reverse=True):
            patterns.append((
                entity_id,
                name,
                re.compile(r"(?<![A-Za-z0-9])" + re.escape(alias) + r"(?![A-Za-z0-9])", re.I),
            ))
    return patterns


def detect_mentions(text, patterns):
    found = {}
    for entity_id, name, pattern in patterns:
        match = pattern.search(text)
        if match:
            found[entity_id] = {"name": name, "position": match.start()}
    return found


def classify_relationship(text):
    for relation_type, pattern, confidence in RELATION_PATTERNS:
        match = pattern.search(text)
        if match:
            return relation_type, confidence, match.group(0)
    return "co_mentioned", 0.35, "Both entities appear in the same article"


def discover_relationships():
    entities = read_csv(ENTITIES_FILE)
    articles = read_csv(NEWS_FILE)
    patterns = compile_entity_patterns(entities)
    candidates = []

    for article in articles:
        text = " ".join([
            article.get("title", ""),
            article.get("summary", ""),
        ]).strip()
        # Require both entities to appear in the same sentence. This avoids
        # connecting companies merely because a long article mentions both.
        sentences = [part.strip() for part in re.split(r"(?<=[.!?])\\s+", text) if part.strip()]
        article_key = article.get("article_id") or article.get("url", "")

        for sentence in sentences:
            mentions = detect_mentions(sentence, patterns)
            if len(mentions) < 2:
                continue

            relation_type, confidence, trigger = classify_relationship(sentence)
            ordered = sorted(mentions.items(), key=lambda item: item[1]["position"])
            for index, (first_id, first) in enumerate(ordered):
                for second_id, second in ordered[index + 1:]:
                    left_id, right_id = sorted([first_id, second_id])
                    left = next(item for item in entities if item["entity_id"] == left_id)
                    right = next(item for item in entities if item["entity_id"] == right_id)
                    candidate_id = hashlib.sha256(
                        (article_key + "|" + left_id + "|" + right_id + "|" + relation_type).encode("utf-8")
                    ).hexdigest()[:14].upper()
                    candidates.append({
                        "candidate_id": "D" + candidate_id,
                        "source_id": left_id,
                        "target_id": right_id,
                        "source_name": left.get("name", ""),
                        "target_name": right.get("name", ""),
                        "relationship_type": relation_type,
                        "confidence": f"{confidence:.2f}",
                        "review_status": "Needs review",
                        "article_title": article.get("title", ""),
                        "article_url": article.get("url", ""),
                        "published": article.get("published", ""),
                        "source_name_publication": article.get("source_name", ""),
                        "matched_entities": left.get("name", "") + "; " + right.get("name", ""),
                        "discovery_reason": "Same-sentence signal: " + trigger,
                    })

    # Stable de-duplication; the same article/pair/type is represented once.
    unique = {}
    for candidate in candidates:
        unique[candidate["candidate_id"]] = candidate
    result = sorted(
        unique.values(),
        key=lambda item: (float(item["confidence"]), item["published"]),
        reverse=True,
    )
    write_csv(CANDIDATES_FILE, result)
    return result


if __name__ == "__main__":
    found = discover_relationships()
    print("Relationship candidates discovered:", len(found))
    print("Saved to:", CANDIDATES_FILE)
