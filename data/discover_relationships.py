"""Evidence-led and taxonomy-assisted relationship candidate discovery.

Article candidates require an explicit relationship phrase in a sentence
mentioning two known companies. A separate market-overlap algorithm generates
clearly labeled review leads from shared mapped subsegments. Neither co-mentions
nor taxonomy overlap are treated as confirmed relationships.
"""
import csv
import hashlib
import json
import re
from collections import Counter, defaultdict
try:
    from .relationship_algorithms import extract_relationships, score_relationship
    from .relationship_analytics import unique_normalized_aliases, cluster_near_duplicate_evidence
    from .relationship_science import build_subsector_index, competition_scope_decision, discover_co_mention_leads
    from .relationship_link_prediction import rank_investigative_links
    from .entity_registry import compile_alias_patterns, alias_collisions
    from .semantic_relationship_extractor import extract_paragraph_relationships
    from .sec_relationship_discovery import discover_from_sec_sections
    from .relationship_source_acquisition import build_relationship_coverage, write_relationship_coverage
    from .relationship_ontology import direction_schema
    from .ecosystem_relationship_discovery import discover_ecosystem_relationships
except ImportError:  # Support direct execution as a script.
    from relationship_algorithms import extract_relationships, score_relationship
    from relationship_analytics import unique_normalized_aliases, cluster_near_duplicate_evidence
    from relationship_science import build_subsector_index, competition_scope_decision, discover_co_mention_leads
    from relationship_link_prediction import rank_investigative_links
    from entity_registry import compile_alias_patterns, alias_collisions
    from semantic_relationship_extractor import extract_paragraph_relationships
    from sec_relationship_discovery import discover_from_sec_sections
    from relationship_source_acquisition import build_relationship_coverage, write_relationship_coverage
    from relationship_ontology import direction_schema
    from ecosystem_relationship_discovery import discover_ecosystem_relationships

try:
    from .relationship_inference import discover_market_overlap_candidates
except ImportError:  # Support direct execution as a script.
    from relationship_inference import discover_market_overlap_candidates

try:
    from .sec_competitor_discovery import discover_from_sec_filings
except ImportError:  # Support direct execution as a script.
    from sec_competitor_discovery import discover_from_sec_filings
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

try:
    from .article_text import enrich_articles_with_full_text
except ImportError:
    from article_text import enrich_articles_with_full_text

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
ENTITIES_FILE = DATA_DIR / "entities.csv"
NEWS_FILE = DATA_DIR / "news_inbox.csv"
COLLECTED_DOCUMENTS_FILE = DATA_DIR / "collected_documents.csv"
CANDIDATES_FILE = DATA_DIR / "relationship_candidates.csv"
SUBSECTORS_FILE = DATA_DIR / "subsectors.csv"
RELATIONSHIPS_FILE = DATA_DIR / "relationships.csv"
SEC_FILINGS_FILE = DATA_DIR / "sec_filings.csv"
CO_MENTION_LEADS_FILE = DATA_DIR / "co_mention_leads.csv"
COMPETITION_REJECTIONS_FILE = DATA_DIR / "competition_scope_rejections.csv"
LINK_PREDICTION_LEADS_FILE = DATA_DIR / "relationship_link_prediction_leads.csv"
ANONYMOUS_SEC_DISCLOSURES_FILE = DATA_DIR / "anonymous_sec_relationship_disclosures.csv"
RELATIONSHIP_COVERAGE_FILE = DATA_DIR / "relationship_coverage.csv"
ECOSYSTEM_CANDIDATES_FILE = DATA_DIR / "ecosystem_relationship_candidates.csv"

FIELDS = [
    "candidate_id", "source_id", "target_id", "source_name", "target_name",
    "relationship_type", "confidence", "review_status", "article_title",
    "article_url", "published", "source_name_publication", "matched_entities",
    "discovery_reason", "claim_status", "relationship_scope", "direction",
    "evidence_excerpt", "evidence_count", "independent_source_count",
    "source_domain", "score_components", "evidence_items",
    "relationship_context", "extraction_method", "extraction_confidence",
    "evidence_quality", "corroboration_count", "current_validity",
    "valid_from", "valid_to", "first_observed", "last_confirmed", "source_ids", "direction_semantics",
    "source_entity_type", "target_entity_type",
]

# Additional aliases are intentionally conservative. Add aliases only when
# they unambiguously identify the entity.
ALIASES = {
    "C004": ["AWS", "Amazon Web Services"],
    "C006": ["Taiwan Semiconductor Manufacturing Company", "Taiwan Semiconductor"],
    "C010": ["ChatGPT maker OpenAI"],
    "C013": ["Samsung Electronics"],
    "C019": ["Oracle Cloud"],
    "C022": ["Huawei Technologies"],
    "C034": ["Apple Inc."],
}

# Patterns describe explicit claims, not general topic words. The first group
# captures a useful actor phrase where possible; role direction is still
# marked "uncertain" unless the wording gives a defensible order.
RELATION_PATTERNS = [
    ("acquisition", re.compile(r"\b(acquir(?:e|es|ed|ing)|acquisition of|bought|buyout of|merg(?:e|es|ed|er|ing) with)\b", re.I), 1.00),
    ("strategic_partnership", re.compile(r"\b(partner(?:s|ed|ing|ship)? with|strategic alliance with|joint venture with|collaborat(?:e|es|ed|ing) with|agreement with)\b", re.I), 0.96),
    ("investment", re.compile(r"\b(invest(?:s|ed|ing) in|investment in|funding round in|takes? a stake in|backs?|backed)\b", re.I), 0.94),
    ("manufacturing_or_supply", re.compile(r"\b(suppl(?:y|ies|ied) .{0,45} to|supplier to|manufactur(?:e|es|ed|ing) for|fabricat(?:e|es|ed) for|produces? .{0,45} for)\b", re.I), 0.91),
    ("compute_or_cloud", re.compile(r"\b(host(?:s|ed|ing) .{0,45} on|runs? on|powered by|provid(?:e|es|ed) .{0,45} compute to|cloud provider for)\b", re.I), 0.89),
    ("customer_or_deployment", re.compile(r"\b(customer of|becomes? a customer of|selected .{0,45} as|deploy(?:s|ed|ing) .{0,45} from|adopt(?:s|ed|ing) .{0,45} from)\b", re.I), 0.87),
    ("technology_integration", re.compile(r"\b(integrat(?:e|es|ed|ing) with|built with|works? with|incorporat(?:e|es|ed|ing) .{0,45} into)\b", re.I), 0.82),
    ("research_collaboration", re.compile(r"\b(research collaboration with|jointly develop(?:s|ed|ing) with|co-develop(?:s|ed|ing))\b", re.I), 0.90),
]

NEGATION_RE = re.compile(
    r"\b(den(?:y|ies|ied)|disput(?:e|es|ed)|not|never|no longer|did not|has not|"
    r"hasn't|isn't|wasn't|without|reject(?:s|ed))\b", re.I
)
UNCERTAINTY_RE = re.compile(
    r"\b(report(?:edly|s?)|rumou?red|rumou?rs?|alleg(?:e|es|ed|edly)|"
    r"may|might|could|would|planned to|propos(?:e|es|ed)|"
    r"consider(?:s|ed|ing)|explor(?:e|es|ed|ing)|talks? to|in talks? with|"
    r"subject to|if approved|potential(?:ly)?)\b", re.I
)
FUTURE_RE = re.compile(r"\b(plans? to|will |set to |intends? to|announced plans? to)\b", re.I)
ENDED_RELATIONSHIP_RE = re.compile(r"\b(terminated|ended|expired|cancelled|canceled|dissolved|wound down|discontinued|no longer)\b", re.I)

# Publisher classes are deliberately broad and transparent. Company-owned
# announcements are useful primary evidence but do not count as independent
# journalism when repeated by syndicated outlets.
HIGH_CREDIBILITY_DOMAINS = {
    "reuters.com", "apnews.com", "bloomberg.com", "ft.com",
    "wsj.com", "cnbc.com", "theverge.com", "techcrunch.com",
    "nytimes.com", "bbc.com", "theinformation.com",
}
PRIMARY_SOURCE_DOMAINS = {
    "openai.com", "microsoft.com", "about.google", "blog.google",
    "amazon.com", "aboutamazon.com", "nvidia.com", "amd.com",
    "apple.com", "oracle.com", "samsung.com", "tsmc.com",
}


def read_csv(path):
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle, skipinitialspace=True))


def write_csv(path, rows):
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def compile_entity_patterns(entities):
    """Compile the shared collision-safe canonical alias registry."""
    return compile_alias_patterns(entities)


def detect_mentions(text, patterns):
    """Return all non-overlapping company mentions, preferring longest aliases."""
    matches = []
    for entity_id, name, pattern, _ in patterns:
        for match in pattern.finditer(text or ""):
            matches.append({
                "entity_id": entity_id, "name": name,
                "start": match.start(), "end": match.end(),
                "surface": match.group(0),
            })
    matches.sort(key=lambda item: (item["start"], -(item["end"] - item["start"])))
    accepted = []
    for mention in matches:
        if any(mention["start"] < old["end"] and mention["end"] > old["start"] for old in accepted):
            continue
        accepted.append(mention)
    # Repeated mentions of one company do not create extra endpoints.
    return accepted


def find_explicit_relationship(text):
    matches = []
    for relation_type, pattern, strength in RELATION_PATTERNS:
        for match in pattern.finditer(text or ""):
            matches.append({
                "start": match.start(), "end": match.end(),
                "type": relation_type, "strength": strength,
                "trigger": match.group(0),
            })
    if not matches:
        return None
    return min(matches, key=lambda item: (item["start"], -(item["end"] - item["start"])))


def select_pair(mentions, trigger):
    """Choose the closest pair around the trigger; never create all-to-all edges."""
    best = None
    for i, first in enumerate(mentions):
        for second in mentions[i + 1:]:
            # Prefer one mention on each side of the relationship phrase.
            if first["end"] <= trigger["start"] and second["start"] >= trigger["end"]:
                side_penalty = 0
                distance = (trigger["start"] - first["end"]) + (second["start"] - trigger["end"])
                direction = "left_to_right"
            else:
                side_penalty = 1
                distance = min(
                    abs(first["end"] - trigger["start"]),
                    abs(second["end"] - trigger["start"]),
                ) + abs(second["start"] - first["end"]) * 0.25
                direction = "uncertain"
            candidate = (side_penalty, distance, first["start"], second["start"], first, second, direction)
            if best is None or candidate[:4] < best[:4]:
                best = candidate
    return best


def classify_claim(sentence, trigger):
    # Keep lifecycle and negation cues local to the relationship predicate.
    # A sentence may contain multiple clauses; a "not" in an unrelated clause
    # must not erase an otherwise asserted company relationship.
    before = sentence[max(0, trigger["start"] - 100):trigger["start"]]
    after = sentence[trigger["end"]:trigger["end"] + 100]
    # Coordinating contrastive clauses establish a hard scope boundary:
    # "did not change X, but partnered with Y" contains an asserted partnership.
    before = re.split(r"[,;:]?\s+\b(?:but|however|although|whereas)\b\s+", before, flags=re.I)[-1]
    after = re.split(r"[,;:]?\s+\b(?:but|however|although|whereas)\b\s+", after, flags=re.I)[0]
    before_tokens = before.split()
    after_tokens = after.split()
    local_before = " ".join(before_tokens[-10:])
    local_after = " ".join(after_tokens[:10])
    local_context = local_before + " " + trigger.get("trigger", "") + " " + local_after
    ended = ENDED_RELATIONSHIP_RE.search(local_context)
    negated_ending = re.search(
        r"\b(?:not|never|denied|did not)\s+(?:\w+\s+){0,2}(?:end|terminate|expire|cancel|dissolve)\b",
        local_context, re.I,
    )
    if ended and not negated_ending:
        return "ended"
    if NEGATION_RE.search(local_before) or re.match(r"\s*(?:not|never|no longer)\b", local_after, re.I):
        return "negated"
    if UNCERTAINTY_RE.search(local_context):
        return "uncertain"
    if FUTURE_RE.search(local_context):
        return "planned"
    return "asserted"


def source_domain(url):
    try:
        host = (urlparse(url or "").hostname or "").lower()
        return host[4:] if host.startswith("www.") else host
    except ValueError:
        return ""


def source_quality(domain):
    if domain == "sec.gov" or domain.endswith(".sec.gov"):
        return 1.0, "regulatory_primary"
    if any(domain == item or domain.endswith("." + item) for item in HIGH_CREDIBILITY_DOMAINS):
        return 1.0, "independent_publisher"
    if any(domain == item or domain.endswith("." + item) for item in PRIMARY_SOURCE_DOMAINS):
        return 0.82, "primary_source"
    return 0.65, "other_source"


def sec_filing_records(filings):
    """Adapt annual filing text into provenance-preserving relationship inputs.

    The ordinary relationship-specific detectors then scan filing sentences
    using the same pair-selection and type-specific role logic as news sources.
    """
    records = []
    for filing in filings or []:
        text = filing.get("text") or filing.get("content") or filing.get("filing_text") or ""
        if not text.strip():
            continue
        form = (filing.get("form") or filing.get("form_type") or "").upper().strip()
        if form and form not in {"10-K", "20-F", "10-K/A", "20-F/A", "40-F", "10-Q", "10-Q/A", "6-K", "8-K", "8-K/A"}:
            continue
        issuer = (filing.get("company_name") or filing.get("issuer_name") or filing.get("entity_id") or "").strip()
        url = filing.get("filing_url") or filing.get("url") or ""
        records.append({
            "article_id": filing.get("accession") or url or filing.get("entity_id", ""),
            "title": f"{issuer} {form or 'annual'} filing relationship disclosures".strip(),
            "summary": text,
            "url": url,
            "published": filing.get("filing_date") or filing.get("published") or "",
            "source_name": f"SEC EDGAR — {issuer}" if issuer else "SEC EDGAR",
            "entity_id": filing.get("entity_id") or filing.get("company_entity_id") or "",
            "issuer_entity_id": filing.get("entity_id") or filing.get("company_entity_id") or "",
            "issuer_name": issuer,
            "source_type": "regulatory",
            "collection_method": "sec_issuer_filing",
            "form": form,
        })
    return records


def discover_semantic_from_records(entities, documents):
    """Run the hybrid role-aware extractor over article and issuer-filing text."""
    entity_by_id = {row.get("entity_id"): row for row in entities or []}
    output = []
    for document in documents or []:
        text = "\\n\\n".join(str(document.get(field) or "") for field in
                           ("title", "summary", "full_text", "text", "content"))
        if not text.strip():
            continue
        issuer_id = document.get("issuer_entity_id") or document.get("entity_id") or ""
        issuer = entity_by_id.get(issuer_id) if document.get("collection_method") == "sec_issuer_filing" else None
        for claim in extract_paragraph_relationships(text, entities, issuer=issuer):
            source_id, target_id = claim.get("source_id", ""), claim.get("target_id", "")
            if not source_id or not target_id or source_id == target_id:
                continue
            source = entity_by_id.get(source_id, {})
            target = entity_by_id.get(target_id, {})
            excerpt = claim.get("evidence_excerpt", "")
            url = document.get("url") or document.get("filing_url") or ""
            domain = source_domain(url)
            source_score, source_kind = source_quality(domain)
            score, score_parts = score_relationship(
                claim["relationship_type"], 1.0,
                claim.get("extraction_confidence", 0.7), 0.9,
                source_score, 0.0, recency_score(document.get("published", "")), excerpt,
            )
            candidate_key = (source_id, target_id, claim["relationship_type"], url, excerpt)
            candidate_id = "SEM" + hashlib.sha256("|".join(candidate_key).encode("utf-8")).hexdigest()[:14].upper()
            evidence_item = {
                "title": document.get("title", ""), "url": url,
                "published": document.get("published", ""),
                "publisher": document.get("source_name", ""),
                "excerpt": excerpt, "domain": domain, "source_kind": source_kind,
            }
            output.append({
                "candidate_id": candidate_id, "source_id": source_id, "target_id": target_id,
                "source_name": source.get("name", claim.get("source_name", source_id)),
                "target_name": target.get("name", claim.get("target_name", target_id)),
                "relationship_type": claim["relationship_type"], "confidence": str(score),
                "review_status": "Needs review - hybrid semantic extraction",
                "article_title": document.get("title", ""), "article_url": url,
                "published": document.get("published", ""),
                "source_name_publication": document.get("source_name", ""),
                "matched_entities": claim.get("source_name", source_id) + "; " + claim.get("target_name", target_id),
                "discovery_reason": "Role-aware semantic predicate extracted from a source passage; human verification required.",
                "claim_status": claim.get("claim_status", "asserted"),
                "relationship_scope": claim.get("relationship_scope", "direct"),
                "direction": claim.get("direction", "undetermined"),
                "direction_semantics": json.dumps(direction_schema(claim["relationship_type"]), sort_keys=True),
                "evidence_excerpt": excerpt, "evidence_count": "1",
                "independent_source_count": "0", "source_domain": domain,
                "score_components": json.dumps(score_parts, sort_keys=True),
                "evidence_items": json.dumps([evidence_item], ensure_ascii=False),
                "relationship_context": claim.get("relationship_context", ""),
                "product_context": claim.get("product_context", ""),
                "extraction_method": claim.get("extraction_method", "hybrid_rules_v1"),
                "extraction_confidence": str(claim.get("extraction_confidence", 0.7)),
                "evidence_quality": str(source_score), "corroboration_count": "0",
                "current_validity": ("unverified" if claim.get("claim_status") == "asserted" else claim.get("claim_status", "unknown")),
                "valid_from": "", "valid_to": "", "first_observed": "",
                "last_confirmed": document.get("published", "") if claim.get("claim_status") == "asserted" else "",
                "source_ids": json.dumps([url] if url else []),
            })
    return output


def recency_score(published):
    if not published:
        return 0.45
    parsed = None
    try:
        parsed = datetime.fromisoformat(published.replace("Z", "+00:00"))
    except (ValueError, TypeError):
        try:
            from email.utils import parsedate_to_datetime
            parsed = parsedate_to_datetime(published)
        except (TypeError, ValueError, OverflowError):
            return 0.45
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    age_days = max(0, (datetime.now(timezone.utc) - parsed.astimezone(timezone.utc)).days)
    return max(0.2, 1.0 - min(age_days, 1460) / 1825)


def score_candidate(language_strength, role_clarity, context_quality, source_score, corroboration, recency, relationship_type="strategic_partnership", evidence_text=""):
    """Relationship-specific review-priority score, not a probability."""
    return score_relationship(
        relationship_type, language_strength, role_clarity, context_quality,
        source_score, corroboration, recency, evidence_text,
    )


def discover_from_records(entities, articles):
    patterns = compile_entity_patterns(entities)
    entity_lookup = {entity["entity_id"]: entity for entity in entities}
    raw = []

    for article in articles:
        # Keep headline and summary as separate evidence regions. This prevents
        # an unrelated company in the RSS summary being paired with the headline.
        regions = [
            ("headline", (article.get("title") or "").strip()),
            ("summary", (article.get("summary") or "").strip()),
            ("full_text", (article.get("full_text") or article.get("article_text") or article.get("content") or "").strip()),
        ]
        article_key = article.get("article_id") or article.get("url", "")
        for region_name, region_text in regions:
            if not region_text:
                continue
            sentences = [part.strip() for part in re.split(r"(?<=[.!?])\s+", region_text) if part.strip()]
            previous_company_ids = set()
            for sentence in sentences:
                mentions = detect_mentions(sentence, patterns)
                explicit_ids = {mention["entity_id"] for mention in mentions}
                # Resolve limited cross-sentence references only when the
                # immediately preceding sentence identifies exactly one
                # tracked company and the current sentence contains exactly
                # one different company plus a genuine anaphoric reference.
                # Ambiguous two-company antecedents are deliberately skipped.
                if len(explicit_ids) == 1 and len(previous_company_ids) == 1:
                    current_id = next(iter(explicit_ids))
                    antecedent_id = next(iter(previous_company_ids))
                    anaphor = re.search(r"\b(?:it|its|they|their|the company|the group|the issuer|the provider|the customer)\b", sentence, re.I)
                    if antecedent_id != current_id and anaphor:
                        mentions.append({
                            "entity_id": antecedent_id,
                            "name": entity_lookup.get(antecedent_id, {}).get("name", antecedent_id),
                            "start": anaphor.start(), "end": anaphor.end(),
                            "surface": anaphor.group(0), "contextual_reference": True,
                        })
                        mentions.sort(key=lambda item: (item["start"], -(item["end"]-item["start"])))
                # SEC filing prose routinely uses first-person issuer language
                # ("we", "our", "us") instead of repeating the legal company
                # name. Add a position-aware implicit issuer mention while
                # keeping the evidence excerpt itself completely verbatim.
                issuer_id = article.get("issuer_entity_id", "")
                issuer_name = article.get("issuer_name", "")
                distinct = {m["entity_id"] for m in mentions}
                if issuer_id in entity_lookup and issuer_id not in distinct:
                    pronoun = re.search(r"\b(?:we|us|our|ourselves)\b", sentence, re.I)
                    if pronoun:
                        mentions.append({
                            "entity_id": issuer_id, "name": issuer_name or entity_lookup[issuer_id].get("name", issuer_id),
                            "start": pronoun.start(), "end": pronoun.end(),
                            "surface": pronoun.group(0), "implicit_issuer": True,
                        })
                        mentions.sort(key=lambda item: (item["start"], -(item["end"]-item["start"])))
                        distinct.add(issuer_id)
                if len(distinct) < 2:
                    previous_company_ids = explicit_ids
                    continue
                claims = extract_relationships(sentence, mentions)
                # Preserve all possible antecedents. If two companies occur
                # in this sentence, the next sentence's "it/they" is ambiguous
                # and must not be assigned to only the explicitly named one.
                previous_company_ids = distinct
                if not claims:
                    continue
                for claim in claims:
                    trigger = {
                        "start": claim["trigger"]["start"],
                        "end": claim["trigger"]["end"],
                        "strength": 1.0,
                        "trigger": claim["trigger"]["text"],
                    }
                    claim_status = classify_claim(sentence, trigger)
                    if claim_status == "negated":
                        continue
                    source_entity, target_entity = claim["source"], claim["target"]
                    source_id, target_id = source_entity["entity_id"], target_entity["entity_id"]
                    if claim.get("direction_type") == "undirected" and source_id > target_id:
                        source_entity, target_entity = target_entity, source_entity
                        source_id, target_id = target_id, source_id
                    if source_id == target_id:
                        continue
                    source_node, target_node = entity_lookup[source_id], entity_lookup[target_id]
                    domain = source_domain(article.get("url", ""))
                    source_score, source_kind = source_quality(domain)
                    context_quality = {"headline": 1.0, "summary": 0.82, "full_text": 0.88}.get(region_name, 0.75)
                    recency = recency_score(article.get("published", ""))
                    score_inputs = {
                        "language": 1.0,
                        "role_clarity": claim["role_clarity"],
                        "context_quality": context_quality,
                        "source_score": source_score,
                        "corroboration": 0.0,
                        "recency": recency,
                    }
                    score, components = score_candidate(
                        score_inputs["language"], score_inputs["role_clarity"],
                        score_inputs["context_quality"], score_inputs["source_score"],
                        score_inputs["corroboration"], score_inputs["recency"],
                        claim["type"], sentence,
                    )
                    raw.append({
                        "source_id": source_id, "target_id": target_id,
                        "source_name": source_node.get("name", ""),
                        "target_name": target_node.get("name", ""),
                        "relationship_type": claim["type"], "score": score,
                        "components": components, "score_inputs": score_inputs, "claim_status": claim_status,
                        "direction": claim["direction"], "direction_semantics": json.dumps(direction_schema(claim["type"]), sort_keys=True), "domain": domain,
                        "source_kind": source_kind, "article": article,
                        "excerpt": sentence[:900], "trigger": claim["trigger"]["text"],
                        "region": region_name,
                    })

    # Aggregate evidence by directed relationship. One article can contribute
    # only once, and repeated URLs/domains do not inflate corroboration.
    groups = defaultdict(list)
    for item in raw:
        key = (item["source_id"], item["target_id"], item["relationship_type"])
        groups[key].append(item)

    results = []
    for key, items in groups.items():
        items.sort(key=lambda x: (x["score"], x["article"].get("published", "")), reverse=True)
        unique_urls = {}
        for item in items:
            url = item["article"].get("url", "")
            if url:
                unique_urls.setdefault(url, item)
        evidence_items = list(unique_urls.values())
        # Near-duplicate reporting and syndicated copies are grouped before
        # corroboration is counted. Different domains alone do not prove
        # independent confirmation of the underlying claim.
        evidence_clusters = cluster_near_duplicate_evidence(evidence_items)
        independent_domains = {
            next((
                item["domain"] for item in cluster
                if item["source_kind"] == "independent_publisher" and item["domain"]
            ), "")
            for cluster in evidence_clusters
        }
        independent_domains.discard("")
        # Newest claim determines current lifecycle; do not hide termination behind an older, higher score.
        primary = max(items, key=lambda x: (
            x["article"].get("published", ""), x["score"]
        ))
        corroboration = min(1.0, max(0, len(independent_domains) - 1) / 2)
        score_inputs = primary["score_inputs"]
        score, components = score_candidate(
            score_inputs["language"], score_inputs["role_clarity"],
            score_inputs["context_quality"], score_inputs["source_score"],
            corroboration, score_inputs["recency"],
            primary["relationship_type"], primary["excerpt"],
        )
        components["independent_evidence_clusters"] = len(evidence_clusters)
        components["independent_publisher_domains_after_deduplication"] = len(independent_domains)
        if primary["claim_status"] == "uncertain":
            score = round(score * 0.72, 1)
        elif primary["claim_status"] == "planned":
            score = round(score * 0.82, 1)
        if primary["claim_status"] == "ended":
            review_status = "Needs review - reported ended"
        elif primary["claim_status"] == "disputed":
            review_status = "Needs review - disputed claim"
        elif len(independent_domains) >= 2:
            review_status = "Needs review - corroborated"
        elif primary["claim_status"] == "uncertain":
            review_status = "Needs review - uncertain claim"
        elif primary["claim_status"] == "planned":
            review_status = "Needs review - planned relationship"
        else:
            review_status = "Needs review"
        article = primary["article"]
        candidate_id = "D" + hashlib.sha256(
            "|".join(key).encode("utf-8")
        ).hexdigest()[:14].upper()
        evidence_payload = [{
            "title": item["article"].get("title", ""),
            "url": item["article"].get("url", ""),
            "published": item["article"].get("published", ""),
            "publisher": item["article"].get("source_name", ""),
            "excerpt": item["excerpt"],
            "domain": item["domain"],
        } for item in evidence_items]
        results.append({
            "candidate_id": candidate_id,
            "source_id": primary["source_id"], "target_id": primary["target_id"],
            "source_name": primary["source_name"], "target_name": primary["target_name"],
            "relationship_type": primary["relationship_type"],
            "confidence": f"{score:.1f}", "review_status": review_status,
            "article_title": article.get("title", ""), "article_url": article.get("url", ""),
            "published": article.get("published", ""),
            "source_name_publication": article.get("source_name", ""),
            "matched_entities": primary["source_name"] + "; " + primary["target_name"],
            "discovery_reason": (
                f"Detected explicit '{primary['trigger']}' language in the {primary['region']}; "
                f"aggregated {len(evidence_items)} distinct article(s), "
                f"{len(evidence_clusters)} near-duplicate evidence cluster(s), and "
                f"{len(independent_domains)} independent publisher domain(s) after deduplication. "
                "Score is a review-priority signal, not a verified probability."
            ),
            "claim_status": primary["claim_status"], "relationship_scope": "direct",
            "direction": primary["direction"], "direction_semantics": json.dumps(direction_schema(primary["relationship_type"]), sort_keys=True), "evidence_excerpt": primary["excerpt"],
            "evidence_count": str(len(evidence_items)),
            "independent_source_count": str(len(independent_domains)),
            "source_domain": primary["domain"],
            "score_components": json.dumps(components, sort_keys=True),
            "evidence_items": json.dumps(evidence_payload, ensure_ascii=False),
        })
    # Supplement sentence detectors with the hybrid paragraph extractor.
    existing_by_key = {
        (row.get("source_id"), row.get("target_id"), row.get("relationship_type")): row
        for row in results
    }
    for article in articles:
        for region_name, region_text in (
            ("headline", article.get("title", "")),
            ("summary", article.get("summary", "")),
            ("full_text", article.get("full_text") or article.get("article_text") or article.get("content") or ""),
        ):
            if not region_text:
                continue
            for claim in extract_paragraph_relationships(region_text, entities):
                key = (claim["source_id"], claim["target_id"], claim["relationship_type"])
                excerpt = claim.get("evidence_excerpt", "")
                existing = existing_by_key.get(key)
                if existing:
                    context = existing.get("relationship_context", "")
                    if claim.get("relationship_context") and claim["relationship_context"] not in context:
                        existing["relationship_context"] = (context + " " + claim["relationship_context"]).strip()[:2400]
                    continue
                domain = source_domain(article.get("url", ""))
                source_score, source_kind = source_quality(domain)
                recency = recency_score(article.get("published", ""))
                score, components = score_candidate(
                    1.0, claim.get("extraction_confidence", 0.7), 0.85,
                    source_score, 0.0, recency, claim["relationship_type"], excerpt,
                )
                payload = [{
                    "title": article.get("title", ""), "url": article.get("url", ""),
                    "published": article.get("published", ""),
                    "publisher": article.get("source_name", ""),
                    "excerpt": excerpt, "domain": domain,
                }]
                candidate = {
                    "candidate_id": "SEM" + hashlib.sha256("|".join(key).encode("utf-8")).hexdigest()[:14].upper(),
                    "source_id": claim["source_id"], "target_id": claim["target_id"],
                    "source_name": claim["source_name"], "target_name": claim["target_name"],
                    "relationship_type": claim["relationship_type"],
                    "confidence": f"{score:.1f}", "review_status": "Needs review - hybrid semantic extraction",
                    "article_title": article.get("title", ""), "article_url": article.get("url", ""),
                    "published": article.get("published", ""),
                    "source_name_publication": article.get("source_name", ""),
                    "matched_entities": claim["source_name"] + "; " + claim["target_name"],
                    "discovery_reason": "Hybrid role-aware predicate extraction; not automatically accepted.",
                    "claim_status": claim.get("claim_status", "asserted"),
                    "relationship_scope": claim.get("relationship_scope", "direct"),
                    "direction": claim.get("direction", "undetermined"), "direction_semantics": json.dumps(direction_schema(claim["relationship_type"]), sort_keys=True),
                    "evidence_excerpt": excerpt, "evidence_count": "1",
                    "independent_source_count": "0", "source_domain": domain,
                    "score_components": json.dumps(components, sort_keys=True),
                    "evidence_items": json.dumps(payload, ensure_ascii=False),
                    "relationship_context": claim.get("relationship_context", ""),
                    "extraction_method": claim.get("extraction_method", "hybrid_rules_v1"),
                    "extraction_confidence": claim.get("extraction_confidence", ""),
                    "evidence_quality": "unrated_pending_source_assessment",
                    "corroboration_count": "0", "current_validity": claim.get("current_validity", "unknown"),
                    "valid_from": "", "valid_to": "", "first_observed": "",
                    "last_confirmed": article.get("published", "") if claim.get("claim_status") == "asserted" else "", "source_ids": "",
                }
                results.append(candidate)
                existing_by_key[key] = candidate
    return sorted(results, key=lambda item: (float(item["confidence"]), item["published"]), reverse=True)


def discover_relationships():
    documents = read_csv(COLLECTED_DOCUMENTS_FILE)
    if documents:
        articles = [{
            "article_id": row.get("document_id") or row.get("url", ""),
            "source_id": row.get("source_id", ""),
            "title": row.get("title", ""),
            "summary": row.get("summary", ""),
            "url": row.get("url", ""),
            "published": row.get("published", ""),
            "source_name": row.get("source_name", ""),
        } for row in documents if row.get("filter_status") in {"accepted", "needs_review"}]
    else:
        articles = read_csv(NEWS_FILE)
    entities = read_csv(ENTITIES_FILE)
    # Surface normalized alias collisions instead of silently assigning an ID.
    by_id = {row.get("entity_id"): row.get("name", row.get("entity_id", "")) for row in entities}
    collision_rows = [
        {"normalized_alias": alias, "entity_ids": ";".join(ids),
         "entity_names": ";".join(by_id.get(entity_id, entity_id) for entity_id in ids),
         "resolution_status": "ambiguous_review_required"}
        for alias, ids in sorted(alias_collisions(entities).items())
    ]
    with (DATA_DIR / "entity_alias_collisions.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["normalized_alias", "entity_ids", "entity_names", "resolution_status"], extrasaction="ignore")
        writer.writeheader()
        writer.writerows(collision_rows)
    # RSS/GDELT summaries are discovery leads, not complete evidence. Enrich
    # recent documents from canonical URLs and cache extracted article bodies.
    articles = enrich_articles_with_full_text(articles, limit=80)
    subsectors = read_csv(SUBSECTORS_FILE)
    article_candidates = discover_from_records(entities, articles)
    filings = read_csv(SEC_FILINGS_FILE)
    # The separate ecosystem extractor can connect registered companies to
    # registered technologies/industries/events, but only through explicit
    # predicates and only as review candidates.
    ecosystem_documents = list(articles)
    ecosystem_documents.extend(read_csv(DATA_DIR / "company_research_documents.csv"))
    ecosystem_documents.extend(sec_filing_records(filings))
    ecosystem_candidates = discover_ecosystem_relationships(entities, ecosystem_documents)
    ecosystem_fields = [
        "candidate_id", "source_id", "target_id", "source_name", "target_name",
        "source_entity_type", "target_entity_type", "relationship_type", "confidence",
        "review_status", "article_title", "article_url", "published",
        "source_name_publication", "matched_entities", "discovery_reason",
        "claim_status", "relationship_scope", "direction", "direction_semantics",
        "evidence_excerpt", "evidence_count", "independent_source_count",
        "source_domain", "score_components", "evidence_items", "relationship_context",
        "extraction_method", "extraction_confidence", "evidence_quality",
        "corroboration_count", "current_validity", "valid_from", "valid_to",
        "first_observed", "last_confirmed", "source_ids",
    ]
    with ECOSYSTEM_CANDIDATES_FILE.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=ecosystem_fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(ecosystem_candidates)
    # SEC annual-report text is a primary-source corpus for every relationship
    # profile, not only competitor extraction. Reuse the independent
    # relationship-specific predicates and retain filing-level provenance.
    sec_records = sec_filing_records(filings)
    sec_narrative_candidates = discover_from_records(entities, sec_records)
    semantic_candidates = discover_semantic_from_records(entities, articles + sec_records)
    sec_patterns = compile_entity_patterns(entities)
    sec_competitor_candidates = discover_from_sec_filings(
        entities,
        filings,
        lambda text, _entities: detect_mentions(text, sec_patterns),
    )
    sec_section_candidates, anonymous_sec_disclosures = discover_from_sec_sections(entities, filings)
    with ANONYMOUS_SEC_DISCLOSURES_FILE.open("w", encoding="utf-8", newline="") as handle:
        fields = ["issuer_entity_id", "issuer", "filing_form", "filing_date", "section", "excerpt", "source_url", "review_status"]
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(anonymous_sec_disclosures)
    # Merge article and issuer-filing evidence for the same symmetric competitor
    # edge rather than emitting duplicate candidate rows.
    merged = {}
    for candidate in article_candidates + semantic_candidates + sec_narrative_candidates + sec_competitor_candidates + sec_section_candidates:
        key = (candidate["source_id"], candidate["target_id"], candidate["relationship_type"])
        if key not in merged:
            merged[key] = candidate
            continue
        existing = merged[key]
        try:
            evidence = json.loads(existing.get("evidence_items") or "[]")
        except (TypeError, json.JSONDecodeError):
            evidence = []
        try:
            incoming = json.loads(candidate.get("evidence_items") or "[]")
        except (TypeError, json.JSONDecodeError):
            incoming = []
        known = {(item.get("url"), item.get("title"), item.get("excerpt")) for item in evidence}
        evidence.extend(
            item for item in incoming
            if (item.get("url"), item.get("title"), item.get("excerpt")) not in known
        )
        # Keep the SEC candidate as the primary record when available because
        # issuer-disclosed evidence is more direct than article extraction.
        primary = candidate if candidate.get("candidate_id", "").startswith(("SEC", "SEM")) else existing
        primary["evidence_items"] = json.dumps(evidence, ensure_ascii=False)
        primary["evidence_count"] = str(len(evidence))
        if candidate.get("extraction_method") == "hybrid_rules_v1":
            primary.setdefault("extraction_method", candidate.get("extraction_method"))
            primary.setdefault("extraction_confidence", candidate.get("extraction_confidence"))
            primary.setdefault("relationship_context", candidate.get("relationship_context"))
        merged[key] = primary
    # Merge claims from independent company-centered searches. These records may
    # retain unresolved endpoints; they remain review-only until entity resolution.
    company_research_candidates = read_csv(DATA_DIR / "company_research_candidates.csv")
    for candidate in company_research_candidates:
        key = (candidate.get("source_id", ""), candidate.get("target_id", ""),
               candidate.get("relationship_type", ""))
        if key not in merged:
            merged[key] = candidate
            continue
        existing = merged[key]
        try:
            evidence = json.loads(existing.get("evidence_items") or "[]")
        except (TypeError, json.JSONDecodeError):
            evidence = []
        try:
            incoming = json.loads(candidate.get("evidence_items") or "[]")
        except (TypeError, json.JSONDecodeError):
            incoming = []
        known = {(item.get("url"), item.get("title"), item.get("excerpt")) for item in evidence}
        evidence.extend(item for item in incoming
                        if (item.get("url"), item.get("title"), item.get("excerpt")) not in known)
        existing["evidence_items"] = json.dumps(evidence, ensure_ascii=False)
        existing["evidence_count"] = str(max(len(evidence), int(existing.get("evidence_count") or 0)))
    # Apply the same market-scope constraint to every source, including SEC
    # competitor disclosures and company-centred research candidates.
    competition_rejections = []
    subsector_index = build_subsector_index(subsectors)
    for key, candidate in list(merged.items()):
        if candidate.get("relationship_type") != "competition":
            continue
        allowed, reason = competition_scope_decision(
            candidate.get("source_id", ""), candidate.get("target_id", ""),
            candidate.get("evidence_excerpt", ""), subsector_index,
        )
        if not allowed:
            competition_rejections.append({
                "source_id": candidate.get("source_id", ""),
                "target_id": candidate.get("target_id", ""),
                "source_name": candidate.get("source_name", ""),
                "target_name": candidate.get("target_name", ""),
                "evidence_excerpt": candidate.get("evidence_excerpt", ""),
                "article_url": candidate.get("article_url", ""),
                "rejection_reason": reason,
            })
            del merged[key]
    with COMPETITION_REJECTIONS_FILE.open("w", encoding="utf-8", newline="") as handle:
        rejection_fields = [
            "source_id", "target_id", "source_name", "target_name",
            "evidence_excerpt", "article_url", "rejection_reason",
        ]
        writer = csv.DictWriter(handle, fieldnames=rejection_fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(competition_rejections)
    evidence_candidates = list(merged.values())
    taxonomy_candidates = discover_market_overlap_candidates(
        entities,
        subsectors,
        recorded_relationships=read_csv(RELATIONSHIPS_FILE),
        evidence_candidates=evidence_candidates,
    )
    result = sorted(
        evidence_candidates + taxonomy_candidates,
        key=lambda item: (float(item.get("confidence") or 0), item.get("published", "")),
        reverse=True,
    )
    entity_type_by_id = {row.get("entity_id"): row.get("entity_type", "") for row in entities}
    for candidate in result:
        candidate.setdefault("source_entity_type", entity_type_by_id.get(candidate.get("source_id", ""), ""))
        candidate.setdefault("target_entity_type", entity_type_by_id.get(candidate.get("target_id", ""), ""))
        if not candidate.get("direction_semantics"):
            candidate["direction_semantics"] = json.dumps(direction_schema(candidate.get("relationship_type", "")), sort_keys=True)
        try:
            components = json.loads(candidate.get("score_components") or "{}")
            features = components.get("feature_values", {})
        except (TypeError, ValueError):
            features = {}
        if not candidate.get("extraction_confidence"):
            candidate["extraction_confidence"] = features.get("role_clarity", "")
        if not candidate.get("evidence_quality"):
            candidate["evidence_quality"] = features.get("source", "")
        candidate["corroboration_count"] = candidate.get("independent_source_count", candidate.get("corroboration_count", "0"))
        if not candidate.get("current_validity"):
            status = (candidate.get("claim_status") or "").casefold()
            candidate["current_validity"] = status if status in {"planned", "uncertain", "ended", "disputed"} else "unverified"
        if not candidate.get("last_confirmed"):
            claim_state = (candidate.get("claim_status") or "").casefold()
            candidate["last_confirmed"] = candidate.get("published", "") if claim_state in {"asserted", "active", "confirmed"} else ""
        if not candidate.get("source_ids"):
            try:
                items = json.loads(candidate.get("evidence_items") or "[]")
            except (TypeError, ValueError):
                items = []
            candidate["source_ids"] = json.dumps(sorted({item.get("url", "") for item in items if item.get("url")}), ensure_ascii=False)
    # Record company-by-relationship-category research coverage. Search logs
    # distinguish a completed search with no candidate from a category never searched.
    search_log = read_csv(DATA_DIR / "company_research_searches.csv")
    searched_categories = defaultdict(dict)
    for row in search_log:
        searched_categories[row.get("entity_id", "")][row.get("category", "")] = row.get("search_status", "not_searched")
    company_documents = read_csv(DATA_DIR / "company_research_documents.csv")
    coverage = build_relationship_coverage(entities, company_documents, result,
        searched_categories={key: dict(value) for key, value in searched_categories.items()})
    write_relationship_coverage(coverage, RELATIONSHIP_COVERAGE_FILE)
    write_csv(CANDIDATES_FILE, result)
    # Repeated co-mentions form a separate research queue. They never enter
    # the relationship graph and never receive a fabricated relationship type.
    co_mention_leads = discover_co_mention_leads(
        entities, articles, min_distinct_articles=2, min_distinct_domains=2,
        pattern_compiler=compile_entity_patterns,
        mention_detector=detect_mentions,
        domain_resolver=source_domain,
    )
    lead_fields = [
        "source_id", "target_id", "source_name", "target_name", "lead_type",
        "relationship_type", "relationship_scope", "distinct_article_count",
        "distinct_domain_count", "domains", "latest_published",
        "evidence_items", "review_note",
    ]
    with CO_MENTION_LEADS_FILE.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=lead_fields, extrasaction="ignore")
        writer.writeheader()
        for lead in co_mention_leads:
            lead["evidence_items"] = json.dumps(lead.get("evidence_items", []), ensure_ascii=False)
            writer.writerow(lead)
    # Graph-theoretic link prediction is a separate analyst queue. It uses
    # documented/verified edges only and cannot create or approve relationships.
    link_prediction_leads = rank_investigative_links(
        entities, read_csv(RELATIONSHIPS_FILE), co_mention_leads, subsectors=subsectors
    )
    link_fields = [
        "source_id", "target_id", "source_name", "target_name",
        "investigative_score", "relationship_type", "relationship_scope",
        "common_neighbors", "shared_subsectors", "taxonomy_support", "jaccard", "adamic_adar", "resource_allocation",
        "preferential_attachment", "co_mention_articles", "co_mention_domains",
        "reason", "method",
    ]
    with LINK_PREDICTION_LEADS_FILE.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=link_fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(link_prediction_leads)
    return result


if __name__ == "__main__":
    found = discover_relationships()
    print("Relationship candidates discovered:", len(found))
    print("Candidate breakdown by relationship type:")
    for relationship_type, count in sorted(Counter(
        row.get("relationship_type", "unclassified") for row in found
    ).items()):
        print(f"  {relationship_type}: {count}")
    print("Saved to:", CANDIDATES_FILE)
