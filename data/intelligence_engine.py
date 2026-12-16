"""Shared SQLite-backed article intelligence for Market Atlas.

The first extraction layer is deterministic and source-traceable. It records
article excerpts as findings; it does not rewrite claims or treat mentions as facts.
"""
import csv
import hashlib
import re
import sqlite3
from collections import Counter
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
DB_PATH = DATA_DIR / "market_atlas.db"

ALIASES = {
    "C004": ["AWS", "Amazon Web Services"],
    "C006": ["Taiwan Semiconductor Manufacturing Company"],
    "C010": ["ChatGPT maker OpenAI"],
    "C013": ["Samsung"],
    "C019": ["Oracle Cloud"],
    "C022": ["Huawei Technologies"],
    "C034": ["Apple Inc."],
}

TOPIC_TERMS = {
    "Artificial intelligence": ["artificial intelligence", " AI ", "generative AI", "AI model", "AI models", "machine learning"],
    "Semiconductors": ["semiconductor", "semiconductors", "chipmaking", "chip manufacturing", "silicon wafer"],
    "AI accelerators": ["AI accelerator", "AI accelerators", "GPU", "GPUs", "accelerator"],
    "Data centers": ["data center", "data centers", "datacentre", "datacentres"],
    "Cloud computing": ["cloud computing", "cloud infrastructure", "cloud services", "cloud capacity", "AWS", "Azure", "Google Cloud"],
    "High-bandwidth memory": ["high-bandwidth memory", "HBM", "memory stack"],
    "Robotics": ["robot", "robotics", "humanoid"],
    "Cybersecurity": ["cybersecurity", "cyber security", "vulnerability", "ransomware", "security operations"],
    "Telecommunications": ["telecommunications", "5G", "6G", "wireless network", "fiber optic"],
    "Energy and power": ["electricity", "power grid", "energy storage", "renewable energy", "nuclear power"],
    "Autonomous systems": ["autonomous", "self-driving", "driverless"],
    "Advanced manufacturing": ["advanced manufacturing", "fabrication", "manufacturing capacity", "production facility"],
    "Quantum computing": ["quantum computing", "quantum processor", "qubit"],
    "Enterprise software": ["enterprise software", "enterprise platform", "SaaS", "workflow automation"],
    "Aerospace": ["satellite", "spacecraft", "launch vehicle", "aerospace"],
    "Investment and funding": ["investment", "invests", "invested", "funding", "financing", "capital expenditure"],
    "Mergers and acquisitions": ["acquisition", "acquires", "acquired", "merger", "buyout"],
    "Regulation and policy": ["regulation", "regulatory", "export controls", "antitrust", "legislation", "policy"],
    "Partnerships": ["partnership", "partners with", "collaboration", "joint venture", "alliance"],
    "Consumer technology": ["smartphone", "consumer electronics", "wearable", "personal computer"],
    "Networking": ["networking", "switching", "ethernet", "interconnect", "optical networking"],
    "Supply chains": ["supply chain", "supplier", "shortage", "lead time", "logistics"],
    "AI infrastructure": ["AI infrastructure", "inference", "training cluster", "compute infrastructure"],
    "Research and development": ["research and development", "R&D", "research lab", "researchers"],
}

FINDING_TYPES = [
    ("Partnership", re.compile(r"\b(partner(?:ship|ed|s)?|collaborat(?:e|es|ed|ion)|joint venture|alliance)\b", re.I)),
    ("Investment", re.compile(r"\b(invest(?:s|ed|ment|ing)|funding|financing|capital expenditure|backs?)\b", re.I)),
    ("Product or technology", re.compile(r"\b(launch(?:es|ed)?|introduc(?:es|ed)|develop(?:s|ed|ing)|chip|model|platform|technology)\b", re.I)),
    ("Expansion", re.compile(r"\b(expan(?:d|ds|ded|ding)|build(?:s|ing)?|facility|capacity|data center)\b", re.I)),
    ("Customer or deployment", re.compile(r"\b(customer|adopt(?:s|ed|ing)|deploy(?:s|ed|ing)|uses|selected)\b", re.I)),
    ("Regulation or policy", re.compile(r"\b(regulat(?:ion|ory)|export controls|antitrust|legislation|policy)\b", re.I)),
    ("Risk or challenge", re.compile(r"\b(risk|challenge|shortage|delay|restriction|investigation|lawsuit)\b", re.I)),
]

def read_csv(path):
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle, skipinitialspace=True))

def stable_id(*parts):
    return hashlib.sha256("|".join(str(p or "") for p in parts).encode("utf-8")).hexdigest()[:20].upper()

def entity_patterns(entities):
    patterns = []
    for entity in entities:
        entity_id, name = entity.get("entity_id", ""), entity.get("name", "")
        if not entity_id or not name:
            continue
        for alias in sorted(set([name] + ALIASES.get(entity_id, [])), key=len, reverse=True):
            patterns.append((entity_id, name, re.compile(
                r"(?<![A-Za-z0-9])" + re.escape(alias) + r"(?![A-Za-z0-9])", re.I
            )))
    return patterns

def find_entities(text, patterns):
    found = {}
    for entity_id, name, pattern in patterns:
        match = pattern.search(text or "")
        if match:
            found[entity_id] = name
    return found

def extract_topics(text):
    padded = " " + (text or "").casefold() + " "
    found = []
    for topic, terms in TOPIC_TERMS.items():
        if any(term.casefold() in padded for term in terms):
            found.append(topic)
    return found

def classify_finding(sentence):
    for label, pattern in FINDING_TYPES:
        if pattern.search(sentence):
            return label
    return "Company mention"

def initialize_database(connection):
    connection.executescript("""
    PRAGMA foreign_keys = ON;
    CREATE TABLE IF NOT EXISTS entities (
        entity_id TEXT PRIMARY KEY, name TEXT NOT NULL, entity_type TEXT,
        description TEXT, subsector TEXT
    );
    CREATE TABLE IF NOT EXISTS articles (
        article_id TEXT PRIMARY KEY, source_id TEXT, source_name TEXT,
        title TEXT, published TEXT, url TEXT UNIQUE, summary TEXT, collected_at TEXT
    );
    CREATE TABLE IF NOT EXISTS topics (
        topic_id TEXT PRIMARY KEY, name TEXT NOT NULL UNIQUE
    );
    CREATE TABLE IF NOT EXISTS findings (
        finding_id TEXT PRIMARY KEY, article_id TEXT NOT NULL, entity_id TEXT NOT NULL,
        finding_type TEXT, excerpt TEXT NOT NULL,
        FOREIGN KEY(article_id) REFERENCES articles(article_id),
        FOREIGN KEY(entity_id) REFERENCES entities(entity_id)
    );
    CREATE TABLE IF NOT EXISTS article_topics (
        article_id TEXT NOT NULL, topic_id TEXT NOT NULL,
        PRIMARY KEY(article_id, topic_id),
        FOREIGN KEY(article_id) REFERENCES articles(article_id),
        FOREIGN KEY(topic_id) REFERENCES topics(topic_id)
    );
    CREATE TABLE IF NOT EXISTS entity_topics (
        entity_id TEXT NOT NULL, topic_id TEXT NOT NULL, article_count INTEGER NOT NULL,
        PRIMARY KEY(entity_id, topic_id),
        FOREIGN KEY(entity_id) REFERENCES entities(entity_id),
        FOREIGN KEY(topic_id) REFERENCES topics(topic_id)
    );
    CREATE TABLE IF NOT EXISTS relationships (
        relationship_id TEXT PRIMARY KEY, source_id TEXT, target_id TEXT,
        relationship_type TEXT, description TEXT, evidence_status TEXT
    );
    CREATE TABLE IF NOT EXISTS evidence (
        evidence_id TEXT PRIMARY KEY, relationship_id TEXT, source_name TEXT,
        source_title TEXT, source_url TEXT, publication_date TEXT, evidence_type TEXT
    );
    CREATE TABLE IF NOT EXISTS relationship_candidates (
        candidate_id TEXT PRIMARY KEY, source_id TEXT, target_id TEXT,
        relationship_type TEXT, confidence REAL, review_status TEXT,
        article_title TEXT, article_url TEXT, published TEXT, source_name TEXT,
        discovery_reason TEXT
    );
    CREATE INDEX IF NOT EXISTS idx_findings_entity ON findings(entity_id);
    CREATE INDEX IF NOT EXISTS idx_findings_article ON findings(article_id);
    CREATE INDEX IF NOT EXISTS idx_articles_source ON articles(source_name);
    """)
    connection.commit()

def build_intelligence():
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    entities = read_csv(DATA_DIR / "entities.csv")
    articles = read_csv(DATA_DIR / "collected_documents.csv")
    if not articles:
        articles = read_csv(DATA_DIR / "news_inbox.csv")
    relationships = read_csv(DATA_DIR / "relationships.csv")
    evidence = read_csv(DATA_DIR / "relationship_evidence.csv")
    candidates = read_csv(DATA_DIR / "relationship_candidates.csv")
    patterns = entity_patterns(entities)

    connection = sqlite3.connect(DB_PATH)
    connection.row_factory = sqlite3.Row
    initialize_database(connection)
    with connection:
        connection.execute("DELETE FROM findings")
        connection.execute("DELETE FROM article_topics")
        connection.execute("DELETE FROM entity_topics")
        connection.execute("DELETE FROM topics")
        connection.execute("DELETE FROM articles")
        connection.execute("DELETE FROM entities")
        connection.execute("DELETE FROM relationships")
        connection.execute("DELETE FROM evidence")
        connection.execute("DELETE FROM relationship_candidates")

        connection.executemany(
            "INSERT INTO entities VALUES (?, ?, ?, ?, ?)",
            [(e.get("entity_id"), e.get("name"), e.get("entity_type"), e.get("description"), e.get("subsector")) for e in entities]
        )
        connection.executemany(
            "INSERT OR IGNORE INTO articles VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            [(a.get("article_id") or stable_id(a.get("url")), a.get("source_id"), a.get("source_name"), a.get("title"), a.get("published"), a.get("url"), a.get("summary"), a.get("collected_at")) for a in articles]
        )
        connection.executemany(
            "INSERT INTO relationships VALUES (?, ?, ?, ?, ?, ?)",
            [(r.get("relationship_id"), r.get("source_id"), r.get("target_id"), r.get("relationship_type"), r.get("description"), r.get("evidence_status")) for r in relationships]
        )
        connection.executemany(
            "INSERT INTO evidence VALUES (?, ?, ?, ?, ?, ?, ?)",
            [(stable_id(e.get("relationship_id"), e.get("source_url")), e.get("relationship_id"), e.get("source_name"), e.get("source_title"), e.get("source_url"), e.get("publication_date"), e.get("evidence_type")) for e in evidence]
        )
        connection.executemany(
            "INSERT INTO relationship_candidates VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [(c.get("candidate_id"), c.get("source_id"), c.get("target_id"), c.get("relationship_type"), float(c.get("confidence") or 0), c.get("review_status"), c.get("article_title"), c.get("article_url"), c.get("published"), c.get("source_name_publication"), c.get("discovery_reason")) for c in candidates]
        )

        topic_ids = {}
        for topic in TOPIC_TERMS:
            topic_id = "T" + stable_id(topic)[:12]
            topic_ids[topic] = topic_id
            connection.execute("INSERT INTO topics VALUES (?, ?)", (topic_id, topic))

        entity_article_counts = Counter()
        article_rows = connection.execute("SELECT * FROM articles").fetchall()
        for article in article_rows:
            text = " ".join([article["title"] or "", article["summary"] or ""]).strip()
            topic_names = extract_topics(text)
            mentioned = find_entities(text, patterns)
            for topic in topic_names:
                connection.execute("INSERT OR IGNORE INTO article_topics VALUES (?, ?)", (article["article_id"], topic_ids[topic]))
                for entity_id in mentioned:
                    entity_article_counts[(entity_id, topic)] += 1

            sentences = [part.strip() for part in re.split(r"(?<=[.!?])\s+", text) if part.strip()]
            for sentence in sentences:
                sentence_entities = find_entities(sentence, patterns)
                for entity_id in sentence_entities:
                    finding_id = stable_id(article["article_id"], entity_id, sentence)
                    connection.execute(
                        "INSERT OR IGNORE INTO findings VALUES (?, ?, ?, ?, ?)",
                        (finding_id, article["article_id"], entity_id, classify_finding(sentence), sentence[:600])
                    )

        for (entity_id, topic), count in entity_article_counts.items():
            connection.execute(
                "INSERT INTO entity_topics VALUES (?, ?, ?)",
                (entity_id, topic_ids[topic], count)
            )

    findings = [dict(row) for row in connection.execute("""
        SELECT f.finding_id, f.entity_id, e.name AS entity_name, f.finding_type,
               f.excerpt, a.article_id, a.title AS article_title, a.source_name,
               a.published, a.url
        FROM findings f JOIN entities e ON e.entity_id=f.entity_id
        JOIN articles a ON a.article_id=f.article_id
        ORDER BY COALESCE(a.published, a.collected_at) DESC
    """)]
    topics = [dict(row) for row in connection.execute("""
        SELECT t.name, COUNT(DISTINCT at.article_id) AS article_count
        FROM topics t LEFT JOIN article_topics at ON at.topic_id=t.topic_id
        GROUP BY t.topic_id ORDER BY article_count DESC, t.name
    """)]
    entity_topics = [dict(row) for row in connection.execute("""
        SELECT e.entity_id, e.name AS entity_name, t.name AS topic,
               et.article_count
        FROM entity_topics et JOIN entities e ON e.entity_id=et.entity_id
        JOIN topics t ON t.topic_id=et.topic_id
        ORDER BY e.name, et.article_count DESC
    """)]
    summary = {
        "entities": connection.execute("SELECT COUNT(*) FROM entities").fetchone()[0],
        "articles": connection.execute("SELECT COUNT(*) FROM articles").fetchone()[0],
        "findings": connection.execute("SELECT COUNT(*) FROM findings").fetchone()[0],
        "topics": connection.execute("SELECT COUNT(DISTINCT topic_id) FROM article_topics").fetchone()[0],
    }
    connection.close()
    return {"findings": findings, "topics": topics, "entity_topics": entity_topics, "summary": summary, "database_path": str(DB_PATH)}
