"""Conservative relationship-candidate discovery from article metadata.

Only explicit relationship language creates a candidate. A sentence that merely
mentions two companies is retained as context in Source Intelligence, not drawn
as a relationship edge. When several companies occur in one sentence, the pair
closest to the relationship trigger is selected rather than connecting every pair.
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
        for alias in sorted(set([name] + ALIASES.get(entity_id, [])), key=len, reverse=True):
            patterns.append((
                entity_id, name,
                re.compile(r"(?<![A-Za-z0-9])" + re.escape(alias) + r"(?![A-Za-z0-9])", re.I),
            ))
    return patterns


def detect_mentions(text, patterns):
    found = {}
    for entity_id, name, pattern in patterns:
        match = pattern.search(text or "")
        if match:
            found[entity_id] = {"name": name, "start": match.start(), "end": match.end()}
    return found


def find_explicit_relationship(text):
    matches = []
    for relation_type, pattern, confidence in RELATION_PATTERNS:
        match = pattern.search(text)
        if match:
            matches.append((match.start(), match.end(), relation_type, confidence, match.group(0)))
    if not matches:
        return None
    # The earliest explicit relationship trigger is the most reproducible signal.
    start, end, relation_type, confidence, trigger = min(matches, key=lambda item: item[0])
    return {"start": start, "end": end, "type": relation_type, "confidence": confidence, "trigger": trigger}


def select_pair(mentions, trigger):
    """Choose the pair whose mention span is closest to the explicit trigger."""
    ordered = sorted(mentions.items(), key=lambda item: item[1]["start"])
    best = None
    for index, (first_id, first) in enumerate(ordered):
        for second_id, second in ordered[index + 1:]:
            left, right = sorted([first_id, second_id])
            gap_start, gap_end = first["end"], second["start"]
            if trigger["end"] < gap_start:
                distance = gap_start - trigger["end"]
            elif trigger["start"] > gap_end:
                distance = trigger["start"] - gap_end
            else:
                distance = 0
            candidate = (distance, first["start"], left, right, first, second)
            if best is None or candidate[:4] < best[:4]:
                best = candidate
    return best


def discover_from_records(entities, articles):
    patterns = compile_entity_patterns(entities)
    entity_lookup = {entity["entity_id"]: entity for entity in entities}
    candidates = []
    for article in articles:
        # A headline and RSS summary are separate evidence regions; do not let a company mentioned only in the summary become paired with a headline relationship.\n        text = ". ".join(part.strip().rstrip(".!?") for part in [article.get("title", ""), article.get("summary", "")] if part and part.strip())
        sentences = [part.strip() for part in re.split(r"(?<=[.!?])\s+", text) if part.strip()]
        article_key = article.get("article_id") or article.get("url", "")
        for sentence in sentences:
            mentions = detect_mentions(sentence, patterns)
            if len(mentions) < 2:
                continue
            trigger = find_explicit_relationship(sentence)
            if trigger is None:
                continue
            selected = select_pair(mentions, trigger)
            if selected is None:
                continue
            _, _, left_id, right_id, _, _ = selected
            left, right = entity_lookup[left_id], entity_lookup[right_id]
            candidate_id = hashlib.sha256(
                (article_key + "|" + left_id + "|" + right_id + "|" + trigger["type"]).encode("utf-8")
            ).hexdigest()[:14].upper()
            candidates.append({
                "candidate_id": "D" + candidate_id,
                "source_id": left_id,
                "target_id": right_id,
                "source_name": left.get("name", ""),
                "target_name": right.get("name", ""),
                "relationship_type": trigger["type"],
                "confidence": f"{trigger['confidence']:.2f}",
                "review_status": "Needs review",
                "article_title": article.get("title", ""),
                "article_url": article.get("url", ""),
                "published": article.get("published", ""),
                "source_name_publication": article.get("source_name", ""),
                "matched_entities": left.get("name", "") + "; " + right.get("name", ""),
                "discovery_reason": (
                    f"Explicit '{trigger['trigger']}' language; selected the company pair "
                    "closest to that phrase. Requires human source review."
                ),
            })
    unique = {candidate["candidate_id"]: candidate for candidate in candidates}
    return sorted(unique.values(), key=lambda item: (float(item["confidence"]), item["published"]), reverse=True)


def discover_relationships():
    result = discover_from_records(read_csv(ENTITIES_FILE), read_csv(NEWS_FILE))
    write_csv(CANDIDATES_FILE, result)
    return result


if __name__ == "__main__":
    found = discover_relationships()
    print("Relationship candidates discovered:", len(found))
    print("Saved to:", CANDIDATES_FILE)
