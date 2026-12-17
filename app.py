import base64
import csv
import json
import math
import sys
from pathlib import Path

import plotly.graph_objects as go
import streamlit as st

st.set_page_config(page_title="Market Atlas", page_icon="🧭", layout="wide")

st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=DM+Sans:wght@400;500;600;700&family=Space+Grotesk:wght@400;500;600;700&display=swap');
:root {
  --abyss:#071A22; --deep:#0B252D; --ocean:#123942; --kelp:#72958A;
  --seafoam:#A5C0B4; --mineral:#C6D6CF; --pearl:#E8EFEB; --ivory:#F2F3EE;
}
html, body, [class*="css"] { font-family:'DM Sans',sans-serif !important; }
.stApp, [data-testid="stAppViewContainer"] {
  background:#0A2028 !important;
  background-image:
    radial-gradient(ellipse at 16% 0%, rgba(61,111,105,.25) 0%, transparent 42%),
    radial-gradient(ellipse at 92% 14%, rgba(39,91,104,.23) 0%, transparent 38%),
    linear-gradient(132deg,#123640 0%,#0C2932 42%,#071A22 100%) !important;
  color:var(--ivory);
}
[data-testid="stAppViewContainer"] > .main { background:transparent !important; }
.stApp::before {
  content:""; position:fixed; inset:0; pointer-events:none; z-index:1; opacity:.12;
  background-image:repeating-linear-gradient(0deg,rgba(230,241,235,.045) 0px,rgba(230,241,235,.045) 1px,transparent 1px,transparent 4px);
  mix-blend-mode:soft-light;
}
[data-testid="stHeader"], header[data-testid="stHeader"] {
  background:transparent !important; box-shadow:none !important;
}
[data-testid="stToolbar"], [data-testid="stDecoration"] {
  background:transparent !important; border:0 !important; box-shadow:none !important;
}
[data-testid="stSidebar"] { display:none; }
.block-container {
  max-width:1720px !important;
  padding:2.6rem 3.4rem 4rem !important;
}
[data-testid="stVerticalBlock"] { gap:1.35rem; }
[data-testid="stHorizontalBlock"] { gap:1.4rem; }
h1,h2,h3,.atlas-serif,
[data-testid="stMarkdownContainer"] h1,
[data-testid="stMarkdownContainer"] h2,
[data-testid="stMarkdownContainer"] h3 {
  font-family:'Space Grotesk',sans-serif !important;
  letter-spacing:-.035em; color:var(--pearl) !important; font-weight:600 !important;
}
h1 { font-size:clamp(2.6rem,5vw,4.4rem) !important; line-height:1.05 !important; }
h2 { font-size:2.1rem !important; }
h3 { font-size:1.5rem !important; letter-spacing:-.025em; }
p, label, [data-testid="stCaptionContainer"] { color:#C0D0CA; }
[data-testid="stMetric"] {
  background:rgba(21,57,64,.78); border:1px solid rgba(165,192,180,.22);
  padding:22px 24px; border-radius:16px; min-height:112px;
}
[data-testid="stMetricLabel"] { color:#AFC8BD !important; letter-spacing:.09em; }
[data-testid="stMetricValue"] { color:#F2F3EE !important; font-family:'Space Grotesk',sans-serif !important; font-weight:600; }
div[data-testid="stSelectbox"] > label, div[data-testid="stTextInput"] > label { color:#DCE7E1; font-weight:600; }
div[data-baseweb="select"] > div, div[data-baseweb="input"] > div {
  background:rgba(16,49,58,.96); border:1px solid rgba(165,192,180,.26);
  border-radius:11px; color:#F2F3EE;
}
.stButton button, [data-testid="stPopover"] > button, .stLinkButton a {
  border-radius:999px; border:1px solid rgba(165,192,180,.34);
  background:rgba(32,76,77,.96); color:#F2F3EE; transition:all .2s ease;
  padding:.58rem 1.1rem;
}
.stButton button:hover, [data-testid="stPopover"] > button:hover, .stLinkButton a:hover {
  border-color:#A5C0B4; color:#fff; transform:translateY(-1px);
  box-shadow:0 0 20px rgba(132,177,160,.15);
}
[data-testid="stExpander"] {
  border:1px solid rgba(165,192,180,.2); border-radius:14px;
  background:rgba(17,49,57,.72); padding:.25rem .5rem;
}
[data-testid="stExpander"] summary { color:#F2F3EE; }
hr { border-color:rgba(165,192,180,.22); margin:1.8rem 0 !important; }
.atlas-kicker { color:#A5C0B4; text-transform:uppercase; letter-spacing:.18em; font-size:.7rem; font-weight:700; }
.atlas-subtitle { color:#C0D0CA; font-size:1.05rem; max-width:760px; line-height:1.7; }
.atlas-compass { width:74px; height:74px; }
.atlas-brandline { border-bottom:1px solid rgba(165,192,180,.24); padding-bottom:1.8rem; margin-bottom:2rem; }
.atlas-panel {
  background:rgba(18,53,61,.78); border:1px solid rgba(165,192,180,.22);
  border-radius:17px; padding:24px 26px; margin:12px 0 18px;
}
[data-testid="stPlotlyChart"] {
  border:1px solid rgba(165,192,180,.2); border-radius:17px; overflow:hidden;
  box-shadow:0 16px 44px rgba(0,0,0,.18);
}
::selection { background:rgba(165,192,180,.32); color:#fff; }
</style>
""", unsafe_allow_html=True)


DATA_DIR = Path(__file__).parent / "data"
ENTITIES_FILE = DATA_DIR / "entities.csv"
RELATIONSHIPS_FILE = DATA_DIR / "relationships.csv"
NEWS_FILE = DATA_DIR / "collected_documents.csv"
SOURCES_FILE = DATA_DIR / "source_registry.csv"
EVIDENCE_FILE = DATA_DIR / "relationship_evidence.csv"
CANDIDATES_FILE = DATA_DIR / "relationship_candidates.csv"
CO_MENTION_LEADS_FILE = DATA_DIR / "co_mention_leads.csv"
LINK_PREDICTION_LEADS_FILE = DATA_DIR / "relationship_link_prediction_leads.csv"
COMPETITION_REJECTIONS_FILE = DATA_DIR / "competition_scope_rejections.csv"
RELATIONSHIP_COVERAGE_FILE = DATA_DIR / "relationship_coverage.csv"
REVIEW_DECISIONS_FILE = DATA_DIR / "relationship_review_decisions.csv"
RELATIONSHIP_BENCHMARK_FILE = DATA_DIR / "relationship_benchmark.csv"
RELATIONSHIP_HISTORY_FILE = DATA_DIR / "relationship_history.csv"
sys.path.insert(0, str(DATA_DIR))
from relationship_lifecycle import build_relationship_lifecycle
from event_intelligence import build_events
from market_views import build_sector_view, build_company_view
from financial_analysis import build_financial_profile
from dcf_app import render_dcf_page
from methodology_app import render_methodology_page
from data_quality import build_data_quality_report
from relationship_taxonomy import normalize_relationship_record
from map_visualization import company_ecosystem_positions, sector_graph_data, sector_node_positions, relationship_color
from network_analysis import analyze_company_network
from relationship_analytics import rank_entity_matches
from relationship_explanations import build_relationship_explanations
from stock_similarity import PERIODS as STOCK_SIMILARITY_PERIODS, rank_similar_companies
from relationship_promotion import apply_review_decision, persist_review_decision, validate_candidate_for_acceptance
from relationship_verification import evaluate_candidate
from relationship_ontology import direction_schema
from relationship_taxonomy import CANONICAL_RELATIONSHIP_TYPES, STRUCTURAL_RELATIONSHIP_TYPES
from ecosystem_graph import build_ecosystem_graph, graph_coverage_summary
from graph_embeddings import build_random_walk_embeddings, rank_embedding_similarity
from bipartite_analysis import analyze_company_technology_bipartite
from relationship_evaluation import evaluate_benchmark

COLORS = {
    "Company": "#27B89A",
    "Industry": "#70B6C8",
    "Technology": "#B7C9D9",
    "Market Driver": "#83CFC1",
    "Event": "#A6B99F",
}


def load_csv(path):
    """Load a CSV safely; return an empty list when an optional file is absent."""
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file, skipinitialspace=True)
        records = []
        for row in reader:
            record = {}
            for key, value in row.items():
                # DictReader stores overflow columns under a None key as a list.
                if key is None:
                    continue
                if isinstance(value, list):
                    value = ", ".join(str(part) for part in value if part is not None)
                record[key] = str(value or "").strip()
            records.append(record)
        return records


def force_layout(nodes, relationships):
    """Create a deterministic force-directed layout from recorded relationships."""
    if not nodes:
        return {}

    ids = [node["entity_id"] for node in nodes]
    index = {entity_id: i for i, entity_id in enumerate(ids)}
    count = len(nodes)
    positions = []
    for i in range(count):
        angle = (2 * math.pi * i / max(count, 1)) - math.pi / 2
        positions.append([3.8 * math.cos(angle), 3.8 * math.sin(angle)])

    edges = []
    for relationship in relationships:
        source = relationship.get("source_id", "")
        target = relationship.get("target_id", "")
        if source in index and target in index and source != target:
            if relationship.get("candidate_id"):
                try:
                    weight = 0.25 * max(0.0, min(1.0, float(relationship.get("confidence", 0) or 0) / 100.0))
                except (TypeError, ValueError):
                    weight = 0.05
            else:
                status = (relationship.get("evidence_status") or "").casefold()
                weight = 1.0 if status in {"documented", "verified"} else 0.20
            edges.append((index[source], index[target], weight))

    # Repulsion separates every pair; recorded edges pull their endpoints together.
    for step in range(180):
        forces = [[0.0, 0.0] for _ in range(count)]
        for i in range(count):
            for j in range(i + 1, count):
                dx = positions[i][0] - positions[j][0]
                dy = positions[i][1] - positions[j][1]
                distance_sq = max(dx * dx + dy * dy, 0.04)
                distance = math.sqrt(distance_sq)
                force = 1.15 / distance_sq
                fx, fy = (dx / distance) * force, (dy / distance) * force
                forces[i][0] += fx
                forces[i][1] += fy
                forces[j][0] -= fx
                forces[j][1] -= fy

        for source, target, weight in edges:
            dx = positions[target][0] - positions[source][0]
            dy = positions[target][1] - positions[source][1]
            distance = max(math.sqrt(dx * dx + dy * dy), 0.01)
            # Confirmed relationships shape the layout most strongly; inferred
            # leads and illustrative links provide only a restrained visual pull.
            force = 0.035 * weight * (distance - 2.0)
            fx, fy = (dx / distance) * force, (dy / distance) * force
            forces[source][0] += fx
            forces[source][1] += fy
            forces[target][0] -= fx
            forces[target][1] -= fy

        cooling = 0.12 * (1 - step / 200) + 0.015
        for i in range(count):
            positions[i][0] += max(-0.18, min(0.18, forces[i][0] * cooling))
            positions[i][1] += max(-0.18, min(0.18, forces[i][1] * cooling))

    return {entity_id: tuple(positions[i]) for i, entity_id in enumerate(ids)}


def safe_text(value, fallback="Not provided"):
    return value if value else fallback


def match_company_search(query, companies, ticker_rows):
    """Match canonical names, aliases, descriptions, and enabled ticker symbols."""
    term = str(query or "").strip().casefold()
    if not term:
        return []
    tickers = {
        row.get("entity_id", ""): row.get("ticker", "").strip().casefold()
        for row in ticker_rows
        if row.get("enabled", "").strip().casefold() in {"true", "1", "yes"}
    }
    matches = []
    for company in companies:
        searchable = " ".join((
            company.get("name", ""), company.get("description", ""),
            company.get("aliases", ""), tickers.get(company.get("entity_id", ""), "")
        )).casefold()
        if term in searchable:
            matches.append(company)
    return matches


def relationship_direction_label(record):
    raw = record.get("direction_semantics", "")
    try:
        schema = json.loads(raw) if isinstance(raw, str) else raw
    except (TypeError, json.JSONDecodeError):
        schema = {}
    if isinstance(schema, dict) and schema.get("source_role") and schema.get("target_role"):
        if schema.get("direction") == "undirected":
            return schema["source_role"] + " ↔ " + schema["target_role"] + " (undirected)"
        return schema["source_role"] + " → " + schema["target_role"]
    return record.get("direction", "Unspecified")


try:
    nodes = load_csv(ENTITIES_FILE)
    relationships = [normalize_relationship_record(row) for row in load_csv(RELATIONSHIPS_FILE)]
except (OSError, csv.Error) as error:
    st.error(f"Market Atlas could not read its database: {error}")
    st.stop()

if not nodes:
    st.error("No entities were found. Check data/entities.csv.")
    st.stop()

required_entity_fields = {"entity_id", "name", "entity_type", "description"}
required_relationship_fields = {
    "relationship_id", "source_id", "target_id",
    "relationship_type", "description", "evidence_status",
}
if not required_entity_fields.issubset(nodes[0]):
    st.error("entities.csv is missing one or more required columns.")
    st.stop()
if relationships and not required_relationship_fields.issubset(relationships[0]):
    st.error("relationships.csv is missing one or more required columns.")
    st.stop()

node_lookup = {node["entity_id"]: node for node in nodes}
invalid_relationships = [
    r for r in relationships
    if r.get("source_id") not in node_lookup or r.get("target_id") not in node_lookup
]
valid_relationships = [
    r for r in relationships
    if r.get("source_id") in node_lookup and r.get("target_id") in node_lookup
]
documented_relationships = [r for r in valid_relationships if r.get("evidence_status", "").casefold() in {"documented", "verified"}]
current_verified_relationships = [
    r for r in documented_relationships
    if (r.get("claim_status") or "asserted").casefold() not in {"planned", "uncertain", "ended", "disputed", "rejected", "not_established"}
    and not r.get("valid_to")
]

# Optional data files.
articles = load_csv(NEWS_FILE)
sources = load_csv(SOURCES_FILE)
relationship_evidence = load_csv(EVIDENCE_FILE)
# Candidate discovery is an offline data-pipeline task, not a page-render task.
# The pipeline writes relationship_candidates.csv; loading that persisted output
# keeps Streamlit startup responsive and avoids rescanning the full article/SEC
# corpus on every widget interaction or browser refresh.
discovered_candidates = load_csv(CANDIDATES_FILE)
discovered_candidates = [normalize_relationship_record(row) for row in discovered_candidates]
co_mention_leads = load_csv(CO_MENTION_LEADS_FILE)
link_prediction_leads = load_csv(LINK_PREDICTION_LEADS_FILE)
competition_rejections = load_csv(COMPETITION_REJECTIONS_FILE)
ecosystem_candidates = load_csv(DATA_DIR / "ecosystem_relationship_candidates.csv")
def intelligence_fingerprint():
    watched_files = [
        ENTITIES_FILE, NEWS_FILE, RELATIONSHIPS_FILE, EVIDENCE_FILE
    ]
    return tuple(
        (str(path), path.stat().st_mtime_ns, path.stat().st_size)
        for path in watched_files if path.exists()
    )


@st.cache_data(show_spinner=False)
def load_article_intelligence(fingerprint):
    from intelligence_engine import build_intelligence
    return build_intelligence()


# Article-level NLP scans the full collected-document corpus. It is only
# needed on Source Intelligence, so do not run it while opening the map or
# other pages. Streamlit reruns this script for every widget interaction.
active_page_for_intelligence = st.session_state.get("atlas_navigation", "Market Map")
if active_page_for_intelligence in {"Source Intelligence", "Trend Explorer", "Company Explorer"}:
    try:
        intelligence = load_article_intelligence(intelligence_fingerprint())
    except Exception as intelligence_error:
        intelligence = {"findings": [], "topics": [], "entity_topics": [], "summary": {}}
        st.warning(f"Article intelligence is temporarily unavailable: {intelligence_error}")
else:
    intelligence = {"findings": [], "topics": [], "entity_topics": [], "summary": {}}

findings_by_entity = {}
for finding in intelligence.get("findings", []):
    findings_by_entity.setdefault(finding.get("entity_id", ""), []).append(finding)

entity_topic_rows = intelligence.get("entity_topics", [])


evidence_by_relationship = {}
for item in relationship_evidence:
    evidence_by_relationship.setdefault(item.get("relationship_id", ""), []).append(item)
relationship_explanation_records = build_relationship_explanations(valid_relationships, discovered_candidates, relationship_evidence, nodes)
relationship_explanation_lookup = {row["record_id"]: row for row in relationship_explanation_records}


# Atlas identity and illustrated compass navigation.
# The compass is a real Streamlit button; opening it reveals the page destinations.
if "atlas_nav_open" not in st.session_state:
    st.session_state.atlas_nav_open = False
if "atlas_navigation" not in st.session_state:
    st.session_state.atlas_navigation = "Market Map"
if st.session_state.atlas_navigation == "Relationship Review":
    st.session_state.atlas_navigation = "Relationship Research Queue"
if st.session_state.atlas_navigation == "Sector View":
    st.session_state.atlas_navigation = "Market Map"

compass_svg = """
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 120 120">
  <g fill="none" stroke="#A5C0B4" stroke-width="4.5" stroke-linecap="round">
    <path d="M22 36 H98"/>
    <path d="M22 60 H98"/>
    <path d="M22 84 H98"/>
  </g>
</svg>"""
compass_data = base64.b64encode(compass_svg.encode("utf-8")).decode("ascii")
compass_rotation = "scale(1.04)" if st.session_state.atlas_nav_open else "scale(1)"
st.markdown(f"""
<style>
.st-key-atlas_nav_toggle button {{
  width:108px !important; height:108px !important; min-height:108px !important;
  padding:0 !important; border:0 !important; border-radius:50% !important;
  background-color:transparent !important;
  background-image:url("data:image/svg+xml;base64,{compass_data}") !important;
  background-position:center !important; background-repeat:no-repeat !important;
  background-size:contain !important; box-shadow:none !important;
  color:transparent !important; font-size:0 !important;
  transform:{compass_rotation}; transition:transform .25s ease, filter .25s ease !important;
}}
.st-key-atlas_nav_toggle button:hover {{
  border:0 !important; box-shadow:0 0 22px rgba(132,195,181,.13) !important;
  filter:brightness(1.12); transform:scale(1.06);
}}
.atlas-nav-unfold {{ animation:atlasUnfold .42s cubic-bezier(.2,.8,.2,1) both; }}
@keyframes atlasUnfold {{
  from {{opacity:0; transform:translateY(-8px) scale(.96);}}
  to {{opacity:1; transform:translateY(0) scale(1);}}
}}
.st-key-atlas_navigation {{ animation:atlasUnfold .42s cubic-bezier(.2,.8,.2,1) both; }}
.st-key-atlas_navigation [role="radiogroup"] {{ gap:.55rem; }}
.st-key-atlas_navigation label {{
  border:1px solid rgba(164,213,200,.19); border-radius:999px;
  padding:.45rem .9rem; background:rgba(16,61,80,.48);
}}
.st-key-atlas_navigation label:hover {{ border-color:#83CFC1; }}
</style>
""", unsafe_allow_html=True)

brand_col, title_col = st.columns([1, 8], vertical_alignment="center")
with brand_col:
    if st.button(" ", key="atlas_nav_toggle", help="Open the atlas navigation"):
        st.session_state.atlas_nav_open = not st.session_state.atlas_nav_open
with title_col:
    st.markdown("""
    <div class="atlas-brandline">
      <div class="atlas-kicker">A global technology ecosystem intelligence platform</div>
      <div style="font-family:'Space Grotesk',sans-serif;font-weight:700;font-size:clamp(3rem,6.5vw,5.5rem);line-height:1.02;color:#E8EFEB;letter-spacing:-.055em;">MARKET ATLAS</div>
      <div class="atlas-subtitle" style="margin-top:10px;">Mapping the forces shaping the global technology economy.</div>
    </div>
    """, unsafe_allow_html=True)

NAVIGATION_GROUPS = {
    "Explore": ["Market Map", "Company Explorer", "News Monitor"],
    "Analyze": ["Stock Similarity", "DCF Valuation"],
    "Additional Structure": ["Relationship Tracker", "Ecosystem Graph", "Relationship Evaluation", "About"],
    "Methodology": ["Methodology"],
}
LEGACY_PAGE_ALIASES = {
    "Company View": "Company Explorer",
    "Entity Directory": "Company Explorer",
    "Source Intelligence": "Company Explorer",
    "Trend Explorer": "Company Explorer",
    "Verified Relationships": "Relationship Tracker",
    "Relationship Coverage": "Relationship Tracker",
    "Temporal Network Analysis": "Relationship Tracker",
}
if st.session_state.atlas_navigation in LEGACY_PAGE_ALIASES:
    st.session_state.atlas_navigation = LEGACY_PAGE_ALIASES[st.session_state.atlas_navigation]
if st.session_state.atlas_navigation == "Relationship Research Queue":
    st.session_state.atlas_nav_group = "Additional Structure"
    st.session_state["open_relationship_queue"] = True
if "atlas_nav_group" not in st.session_state:
    st.session_state.atlas_nav_group = next(
        (group for group, pages in NAVIGATION_GROUPS.items()
         if st.session_state.atlas_navigation in pages), "Explore"
    )

if st.session_state.atlas_nav_open:
    st.radio("Atlas section", list(NAVIGATION_GROUPS), horizontal=True,
             key="atlas_nav_group", label_visibility="collapsed")
    available_pages = list(NAVIGATION_GROUPS[st.session_state.atlas_nav_group])
    if st.session_state.atlas_nav_group == "Additional Structure" and st.session_state.get("open_relationship_queue"):
        available_pages.append("Relationship Research Queue")
    if st.session_state.atlas_navigation not in available_pages:
        st.session_state.atlas_navigation = available_pages[0]
    st.radio("Navigate this section", available_pages, horizontal=True,
             key="atlas_navigation", label_visibility="collapsed")

page = st.session_state.atlas_navigation

# Build the two analytical views from the same source-backed data contracts.
subsector_rows = load_csv(DATA_DIR / "subsectors.csv")
collected_documents = load_csv(DATA_DIR / "collected_documents.csv")
# Focal-company research is a separate acquisition corpus, but its documents
# are also surfaced in company profiles and explicitly remain Needs review.
company_research_documents = load_csv(DATA_DIR / "company_research_documents.csv")
known_company_document_keys = {
    (entity_id, row.get("url", ""))
    for row in collected_documents if row.get("url")
    for entity_id in (row.get("entity_ids", "") or "").split("|")
}
for research_doc in company_research_documents:
    research_key = (research_doc.get("focal_entity_id", ""), research_doc.get("url", ""))
    if research_doc.get("url") and research_key in known_company_document_keys:
        continue
    collected_documents.append({
        "document_id": research_doc.get("document_id", ""),
        "entity_ids": research_doc.get("focal_entity_id", ""),
        "entity_names": research_doc.get("focal_company", ""),
        "title": research_doc.get("title", ""),
        "published": research_doc.get("published", ""),
        "url": research_doc.get("url", ""),
        "domain": research_doc.get("domain", ""),
        "source_name": research_doc.get("source_name", ""),
        "source_type": research_doc.get("source_type", "independent_discovery"),
        "trust_tier": research_doc.get("trust_tier", "medium"),
        "summary": research_doc.get("summary") or research_doc.get("full_text", "")[:1200],
        "filter_status": "needs_review",
        "filter_reasons": "company_specific_research_requires_review",
        "quality_score": "",
        "relevance_score": "",
    })
    if research_doc.get("url"):
        known_company_document_keys.add(research_key)
normalized_financials = load_csv(DATA_DIR / "financial_facts_normalized.csv")
relationship_lifecycle_candidates = [
    row for row in discovered_candidates + ecosystem_candidates
    if row.get("relationship_type") != "market_overlap"
]
lifecycle_records = build_relationship_lifecycle(
    relationship_lifecycle_candidates,
    recorded_relationships=valid_relationships,
    evidence=relationship_evidence,
)
lifecycle_candidates = [row for row in lifecycle_records if row.get("record_kind") == "candidate"]
lifecycle_recorded = [row for row in lifecycle_records if row.get("record_kind") == "recorded_relationship"]
lifecycle_status_by_id = {
    row.get("relationship_id"): row.get("lifecycle_status")
    for row in lifecycle_recorded if row.get("relationship_id")
}
current_verified_relationships = [
    row for row in documented_relationships
    if lifecycle_status_by_id.get(row.get("relationship_id")) == "active_evidence"
]
signal_rows = load_csv(DATA_DIR / "intelligence_signals.csv")
source_state_rows = load_csv(DATA_DIR / "source_state.csv")
collection_run_rows = load_csv(DATA_DIR / "collection_runs.csv")
data_quality = build_data_quality_report(
    collected_documents, nodes, source_state_rows, collection_run_rows,
    normalized_financials, relationships=valid_relationships,
    relationship_candidates=discovered_candidates,
    relationship_evidence=relationship_evidence,
)
event_documents = list(collected_documents)
for signal in signal_rows:
    event_documents.append({
        "filter_status": "accepted",
        "entity_ids": signal.get("entity_id", ""),
        "title": signal.get("title", ""),
        "published": signal.get("published", ""),
        "url": signal.get("source_url", ""),
        "source_name": signal.get("source_name", ""),
        "summary": signal.get("excerpt", ""),
        "signal_type": signal.get("signal_type", ""),
    })
event_rows = build_events(event_documents, nodes, subsector_rows, valid_relationships,
                          output_path=DATA_DIR / "events.csv")
sector_views = build_sector_view(nodes, subsector_rows, valid_relationships,
                                  event_rows, normalized_financials)

metric_cols = st.columns(3)
for column, label, value in zip(
    metric_cols,
    ["ENTITIES MAPPED", "DOCUMENTED CONNECTIONS", "DISCOVERED CANDIDATES"],
    [len(nodes), len(documented_relationships), len(discovered_candidates)],
):
    with column:
        st.metric(label, value)
if invalid_relationships:
    st.warning(f"{len(invalid_relationships)} relationships have invalid entity IDs.")
st.divider()

if page == "Market Map":
    st.markdown('<div class="atlas-kicker">Explore the technology ecosystem</div>', unsafe_allow_html=True)
    st.title("The Market Atlas")
    st.markdown('<div class="atlas-subtitle">Company relationships and sector structure are explored in separate maps. The underlying data remains connected, but different entity types are never mixed on one canvas.</div>', unsafe_allow_html=True)

    mode = st.radio("Map perspective", ["Company ecosystem", "Sector ecosystem"],
                    horizontal=True, key="map_view_mode", label_visibility="collapsed")
    filter_cols = st.columns([1.5, 1.2, 1.2, 1.2])
    with filter_cols[0]:
        search = st.text_input("Find a company or sector", placeholder="Search...", key="map_search")
    with filter_cols[1]:
        statuses = ["All evidence states"] + sorted({r.get("evidence_status", "Unspecified") for r in valid_relationships})
        selected_status = st.selectbox("Evidence", statuses, key="map_evidence_filter")
    with filter_cols[2]:
        company_ids = {n["entity_id"] for n in nodes if n.get("entity_type") == "Company"}
        company_relationships = [r for r in current_verified_relationships if r.get("source_id") in company_ids and r.get("target_id") in company_ids]
        relationship_types = ["All relationship types"] + sorted({r.get("relationship_type", "Other") for r in company_relationships})
        selected_relationship_type = st.selectbox("Relationship", relationship_types, key="map_relationship_filter")
    with filter_cols[3]:
        include_candidates = st.checkbox("Show inferred leads", value=True, key="map_show_candidates")

    company_nodes = sorted([n for n in nodes if n.get("entity_type") == "Company"], key=lambda n: n.get("name", "").casefold())
    company_ids = {n["entity_id"] for n in company_nodes}
    company_relationships = [r for r in current_verified_relationships if r.get("source_id") in company_ids and r.get("target_id") in company_ids]
    network_summary = analyze_company_network(company_nodes, company_relationships)
    network_metrics = network_summary["metrics"]
    candidate_rows = []
    for candidate in discovered_candidates:
        try:
            score = float(candidate.get("confidence", 0) or 0)
        except (TypeError, ValueError):
            score = 0
        # Taxonomy adjacency is a research lead, not a direct relationship.
        # Keep it out of the company relationship graph and its explanation list.
        if (
            candidate.get("relationship_type") != "market_overlap"
            and candidate.get("source_id") in company_ids
            and candidate.get("target_id") in company_ids
            and score >= 55
        ):
            candidate_rows.append(candidate)
    event_counts = {}
    for event in event_rows:
        for entity_id in (event.get("company_ids") or "").split("|"):
            if entity_id:
                event_counts[entity_id] = event_counts.get(entity_id, 0) + 1

    sector_nodes, sector_edges = sector_graph_data(company_nodes, subsector_rows, company_relationships)
    fig = go.Figure()
    visible_nodes, visible_positions, visible_relationships, visible_candidates = [], {}, [], []
    visible_sector_nodes = []
    node_trace_index = None
    connection_trace_lookup = {}
    selected_connection_ids = []
    sector_relationship_ids_in_view = set()
    selected_node = None
    selected_sector = None

    if mode == "Company ecosystem":
        names = [n["name"] for n in company_nodes]
        if not names:
            st.info("No companies are registered in the entity directory.")
            st.stop()

        ticker_search_rows = load_csv(DATA_DIR / "company_tickers.csv")
        search_matches = match_company_search(search, company_nodes, ticker_search_rows) if search else []
        if search:
            if len(search_matches) == 1:
                st.session_state["company_map_scope"] = "View by company"
                st.session_state["map_company_selector"] = search_matches[0]["name"]
            else:
                st.session_state["company_map_scope"] = "Entire ecosystem"
        scope = st.radio(
            "Company map",
            ["Entire ecosystem", "View by company"],
            horizontal=True,
            key="company_map_scope",
            label_visibility="collapsed",
        )
        if search and not search_matches:
            st.info("No registered company matches that name or ticker.")

        graph_candidates = candidate_rows if include_candidates else []
        # Historical documented links remain visible when investigating a
        # company, but are styled separately and never enter network analytics.
        active_relationship_ids = {row.get("relationship_id") for row in company_relationships}
        historical_company_relationships = [
            {**row, "map_lifecycle_status": lifecycle_status_by_id.get(row.get("relationship_id"), "unknown")}
            for row in documented_relationships
            if row.get("source_id") in company_ids and row.get("target_id") in company_ids
            and row.get("relationship_id") not in active_relationship_ids
            and lifecycle_status_by_id.get(row.get("relationship_id")) in {"stale", "review_due"}
            and evidence_by_relationship.get(row.get("relationship_id"))
        ]
        search_map_relationships = list(company_relationships)
        if search_matches:
            matched_company_ids = {row["entity_id"] for row in search_matches}
            search_map_relationships += [
                row for row in historical_company_relationships
                if row.get("source_id") in matched_company_ids or row.get("target_id") in matched_company_ids
            ]
        focal_id = None
        selected_name = None
        if scope == "View by company":
            default_name = st.session_state.get("map_company_selector", names[0])
            if default_name not in names:
                default_name = names[0]
            selected_name = st.selectbox(
                "View ecosystem around",
                names,
                index=names.index(default_name),
                key="map_company_selector",
            )
            focal = next(n for n in company_nodes if n["name"] == selected_name)
            focal_id = focal["entity_id"]
            focal_relationships = list(company_relationships) + [
                row for row in historical_company_relationships
                if focal_id in {row.get("source_id"), row.get("target_id")}
            ]
            visible_positions, hop_distance = company_ecosystem_positions(
                focal_id, company_nodes, focal_relationships,
                graph_candidates, max_depth=2,
            )
            st.caption(
                f"{selected_name} is the focal company. Ring 1 shows direct connections; "
                "Ring 2 shows companies reached through one intermediary. A two-hop path "
                "is not presented as a direct relationship."
            )
        else:
            # The full ecosystem is the default map: every mapped company is shown,
            # regardless of whether it currently has a recorded relationship.
            visible_positions = force_layout(company_nodes, company_relationships + graph_candidates)
            hop_distance = {}
            st.caption(
                "Every mapped company is shown, including companies without recorded "
                "connections. Select any node to inspect its profile and evidence."
            )

        # In the full ecosystem, searching for a company should reveal its
        # immediate recorded connections as well as the matching company.
        # Previously the name filter removed every counterparty, leaving an
        # isolated focal node and hiding the very relationships being searched.
        search_context_ids = set()
        if search and scope == "Entire ecosystem":
            matched_ids = {n["entity_id"] for n in search_matches}
            search_context_ids.update(matched_ids)
            for relationship in search_map_relationships:
                if (
                    relationship.get("source_id") in matched_ids
                    or relationship.get("target_id") in matched_ids
                ):
                    search_context_ids.update(
                        [relationship.get("source_id"), relationship.get("target_id")]
                    )
            for candidate in graph_candidates:
                if (
                    candidate.get("source_id") in matched_ids
                    or candidate.get("target_id") in matched_ids
                ):
                    search_context_ids.update(
                        [candidate.get("source_id"), candidate.get("target_id")]
                    )
            search_context_ids.discard(None)

        visible_nodes = [
            n for n in company_nodes
            if n["entity_id"] in visible_positions
            and (
                not search
                or (
                    n["entity_id"] in search_context_ids
                    if scope == "Entire ecosystem"
                    else True
                )
            )
        ]
        visible_ids = {n["entity_id"] for n in visible_nodes}
        map_relationships = (
            focal_relationships if scope == "View by company"
            else search_map_relationships if search and search_matches
            else company_relationships
        )
        visible_relationships = [
            r for r in map_relationships
            if r.get("source_id") in visible_ids and r.get("target_id") in visible_ids
            and (selected_status == "All evidence states" or r.get("evidence_status", "Unspecified") == selected_status)
            and (selected_relationship_type == "All relationship types" or r.get("relationship_type", "Other") == selected_relationship_type)
        ]
        visible_candidates = [
            r for r in graph_candidates
            if r.get("source_id") in visible_ids and r.get("target_id") in visible_ids
            and (selected_relationship_type == "All relationship types" or r.get("relationship_type", "Other") == selected_relationship_type)
        ]

        metrics = st.columns(4)
        metrics[0].metric("Companies in view", len(visible_nodes))
        metrics[1].metric("Connections shown", len(visible_relationships))
        metrics[2].metric("Inferred leads", len(visible_candidates))
        if scope == "View by company":
            metrics[3].metric(
                "Second-degree companies",
                sum(1 for n in visible_nodes if hop_distance.get(n["entity_id"]) == 2),
            )
        else:
            metrics[3].metric(
                "Companies without recorded links",
                sum(
                    1 for n in visible_nodes
                    if not any(
                        r.get("source_id") == n["entity_id"] or r.get("target_id") == n["entity_id"]
                        for r in company_relationships
                    )
                ),
            )

        for rel in visible_relationships:
            sid, tid = rel["source_id"], rel["target_id"]
            if sid not in visible_positions or tid not in visible_positions:
                continue
            x1, y1 = visible_positions[sid]; x2, y2 = visible_positions[tid]
            status = rel.get("evidence_status", "Unspecified")
            is_historical = bool(rel.get("map_lifecycle_status"))
            display_status = (
                f"Historical evidence · {rel.get('map_lifecycle_status')}"
                if is_historical else status
            )
            fig.add_trace(go.Scatter(x=[x1,x2], y=[y1,y2], mode="lines",
                line={"color": "#87949A" if is_historical else relationship_color(rel.get("relationship_type"), status),
                      "width": 1.4 if is_historical else (2.2 if status.casefold() in {"documented","verified"} else 1.2),
                      "dash": "dot" if is_historical else "solid"},
                text=[rel.get("relationship_type","Relationship"), rel.get("description","")],
                customdata=[[display_status],[display_status]],
                hovertemplate="<b>%{text[0]}</b><br>%{text[1]}<br>Evidence: %{customdata[0]}<extra></extra>", showlegend=False))
            edge_key = rel.get("relationship_id", "")
            edge_color = relationship_color(rel.get("relationship_type"), status)
            hit_steps = [step / 10 for step in range(1, 10)]
            fig.add_trace(go.Scatter(
                x=[x1 + (x2-x1)*step for step in hit_steps],
                y=[y1 + (y2-y1)*step for step in hit_steps], mode="markers",
                marker={"size":16,"color":edge_color,"opacity":0.025,
                        "line":{"width":1,"color":edge_color}},
                customdata=[[edge_key] for _ in hit_steps],
                text=["Select connection for explanation"] * len(hit_steps),
                hovertemplate="<b>%{text}</b><extra></extra>", showlegend=False))
            connection_trace_lookup[len(fig.data)-1] = [edge_key]
        for candidate in visible_candidates:
            sid, tid = candidate["source_id"], candidate["target_id"]
            if sid not in visible_positions or tid not in visible_positions:
                continue
            x1,y1=visible_positions[sid]; x2,y2=visible_positions[tid]
            fig.add_trace(go.Scatter(x=[x1,x2],y=[y1,y2],mode="lines",
                line={"color":"#D6A85F","width":1.8,"dash":"dash"},
                text=[candidate.get("relationship_type","Inferred lead"),candidate.get("discovery_reason","Requires review")],
                hovertemplate="<b>Inferred lead · %{text[0]}</b><br>%{text[1]}<extra></extra>",showlegend=False))
            candidate_key = candidate.get("candidate_id", "")
            hit_steps = [step / 10 for step in range(1, 10)]
            fig.add_trace(go.Scatter(
                x=[x1 + (x2-x1)*step for step in hit_steps],
                y=[y1 + (y2-y1)*step for step in hit_steps], mode="markers",
                marker={"size":16,"color":"#D6A85F","opacity":0.025,
                        "line":{"width":1,"color":"#D6A85F"}},
                customdata=[[candidate_key] for _ in hit_steps],
                text=["Select inferred lead for explanation"] * len(hit_steps),
                hovertemplate="<b>%{text}</b><extra></extra>",showlegend=False))
            connection_trace_lookup[len(fig.data)-1] = [candidate_key]

        palette=["#36B89B","#75B8D0","#B49ADB","#D6A85F","#9DBB83","#D58FA4","#7F9FE0","#C0A68B","#8EC5C0"]
        memberships={}
        for row in subsector_rows:
            for entity_id in (row.get("company_ids") or "").split(";"):
                if entity_id.strip(): memberships.setdefault(entity_id.strip(),row.get("sector","Unclassified"))
        sectors=sorted(set(memberships.values()))
        sector_colors={s:palette[i%len(palette)] for i,s in enumerate(sectors)}
        xs=[]; ys=[]; labels=[]; custom=[]; colors=[]; sizes=[]
        for n in visible_nodes:
            eid=n["entity_id"]; x,y=visible_positions[eid]; sector=memberships.get(eid,"Unclassified")
            xs.append(x); ys.append(y); labels.append(n["name"])
            metric = network_metrics.get(eid, {})
            custom.append([
                eid, sector, n.get("description",""), event_counts.get(eid,0),
                hop_distance.get(eid,"Not applicable" if scope == "Entire ecosystem" else 0),
                metric.get("verified_degree", 0), metric.get("eigenvector_centrality", 0),
                metric.get("betweenness_centrality", 0), metric.get("community", "Unconnected"),
            ])
            colors.append(sector_colors.get(sector,"#36B89B"))
            sizes.append(
                (32 if focal_id and eid == focal_id else 18)
                + min(event_counts.get(eid, 0) * 2, 12)
                + min(10, metric.get("eigenvector_centrality", 0) * 10)
            )
        node_trace_index=len(fig.data)
        company_hover = (
            "<b>%{text}</b><br>Sector: %{customdata[1]}<br>"
            + ("Mapped events: %{customdata[3]}<br>" if scope == "Entire ecosystem" else
               "Graph distance: %{customdata[4]} hop(s)<br>Mapped events: %{customdata[3]}<br>")
            + "Verified connections: %{customdata[5]}<br>"
            + "Eigenvector centrality: %{customdata[6]:.2f}<br>"
            + "Betweenness centrality: %{customdata[7]:.3f}<br>"
            + "Network cluster: %{customdata[8]}<br>"
            + "%{customdata[2]}<extra></extra>"
        )
        fig.add_trace(go.Scatter(x=xs,y=ys,mode="markers+text",text=labels,textposition="bottom center",
            textfont={"size":10,"color":"#E8EFEB"},customdata=custom,
            marker={"size":sizes,"color":colors,"opacity":.95,"line":{"width":1.5,"color":"#D8E7DF"}},
            hovertemplate=company_hover,showlegend=False))
        with st.expander("Network analytics · evidence-backed relationships", expanded=False):
            st.caption(
                "Centrality and clustering use documented/verified company relationships only. "
                "Illustrative links, market-overlap leads, and inferred candidates are excluded. "
                "Inbound/outbound counts preserve source-to-target roles; competition is treated as symmetric."
            )
            network_cols = st.columns(4)
            network_cols[0].metric("Companies", network_summary["company_count"])
            network_cols[1].metric("Verified edges", network_summary["verified_edge_count"])
            network_cols[2].metric("Isolated companies", network_summary["isolated_company_count"])
            network_cols[3].metric("Structural clusters", network_summary["community_count"])
            network_rows = []
            for company in company_nodes:
                metric = network_metrics.get(company["entity_id"], {})
                network_rows.append({
                    "Company": company.get("name", company["entity_id"]),
                    "Verified connections": metric.get("verified_degree", 0),
                    "Inbound": metric.get("inbound_degree", 0),
                    "Outbound": metric.get("outbound_degree", 0),
                    "Relationship types": metric.get("relationship_type_count", 0),
                    "Type diversity": metric.get("relationship_type_diversity", 0),
                    "Degree centrality": metric.get("degree_centrality", 0),
                    "Betweenness": metric.get("betweenness_centrality", 0),
                    "Eigenvector": metric.get("eigenvector_centrality", 0),
                    "Clustering": metric.get("clustering_coefficient", 0),
                    "Cluster": metric.get("community", "Unconnected"),
                })
            network_rows.sort(
                key=lambda row: (row["Eigenvector"], row["Betweenness"], row["Verified connections"]),
                reverse=True,
            )
            st.dataframe(network_rows, use_container_width=True, hide_index=True)
        with st.expander("Relationship research queue · not confirmed connections", expanded=False):
            st.caption(
                "These are ranked research leads, not graph edges. Link prediction uses "
                "documented/verified company-company topology, subsector overlap, and "
                "independent co-mentions. No relationship type is inferred from similarity."
            )
            def belongs_to_focal(row):
                return not focal_id or focal_id in {row.get("source_id"), row.get("target_id")}
            visible_link_leads = [row for row in link_prediction_leads if belongs_to_focal(row)]
            visible_mention_leads = [row for row in co_mention_leads if belongs_to_focal(row)]
            visible_rejections = [row for row in competition_rejections if belongs_to_focal(row)]
            queue_cols = st.columns(3)
            queue_cols[0].metric("Ranked leads", len(visible_link_leads))
            queue_cols[1].metric("Repeated co-mentions", len(visible_mention_leads))
            queue_cols[2].metric("Competition claims rejected", len(visible_rejections))
            st.markdown("**Graph link prediction**")
            if visible_link_leads:
                st.dataframe(
                    [{
                        "Company A": row.get("source_name", ""),
                        "Company B": row.get("target_name", ""),
                        "Priority score": row.get("investigative_score", ""),
                        "Shared subsectors": row.get("shared_subsectors", ""),
                        "Common neighbors": row.get("common_neighbors", ""),
                        "Jaccard": row.get("jaccard", ""),
                        "Adamic–Adar": row.get("adamic_adar", ""),
                        "Reason": row.get("reason", ""),
                    } for row in visible_link_leads[:30]],
                    use_container_width=True, hide_index=True,
                )
            else:
                st.info("No graph or taxonomy research leads meet the current criteria.")
            st.markdown("**Repeated company co-mentions**")
            if visible_mention_leads:
                st.dataframe(
                    [{
                        "Company A": row.get("source_name", ""),
                        "Company B": row.get("target_name", ""),
                        "Articles": row.get("distinct_article_count", ""),
                        "Independent domains": row.get("distinct_domain_count", ""),
                        "Domains": row.get("domains", ""),
                    } for row in visible_mention_leads[:30]],
                    use_container_width=True, hide_index=True,
                )
            else:
                st.info("No repeated multi-source co-mention leads meet the current criteria.")
            if visible_rejections:
                st.markdown("**Suppressed competition claims · audit**")
                st.dataframe(
                    [{
                        "Company A": row.get("source_name", ""),
                        "Company B": row.get("target_name", ""),
                        "Reason": row.get("rejection_reason", ""),
                        "Source": row.get("article_url", ""),
                    } for row in visible_rejections[:30]],
                    use_container_width=True, hide_index=True,
                )
        if scope == "Entire ecosystem":
            st.caption("All registered companies are plotted. Solid lines are current evidence-backed relationships; dotted grey lines are older documented links that need revalidation; dashed gold lines are research leads. Node size and network analytics continue to use current evidence-backed relationships only.")
    else:
        st.caption("Sector map contains sector nodes only. Each line summarizes recorded company relationships crossing sector boundaries.")
        visible_sector_nodes=[s for s in sector_nodes if not search or search.casefold() in s["name"].casefold()]
        sector_ids={s["sector_id"] for s in visible_sector_nodes}
        positions=sector_node_positions(sector_nodes)
        for edge in sector_edges:
            if edge["source_sector"] not in sector_ids or edge["target_sector"] not in sector_ids:
                continue
            if selected_status != "All evidence states" and not edge["status_counts"].get(selected_status.casefold()):
                continue
            if selected_relationship_type != "All relationship types" and not edge["relationship_types"].get(selected_relationship_type):
                continue
            x1,y1=positions[edge["source_sector"]]; x2,y2=positions[edge["target_sector"]]
            status_text=", ".join(f"{k}: {v}" for k,v in edge["status_counts"].items())
            fig.add_trace(go.Scatter(x=[x1,x2],y=[y1,y2],mode="lines",
                line={"color":"#83CFC1" if edge["status_counts"].get("documented",0) or edge["status_counts"].get("verified",0) else "#87949A",
                      "width":1.5+min(edge["relationship_count"],5)*.45},
                text=[edge["source_sector"],edge["target_sector"]],
                customdata=[[edge["relationship_count"],status_text],[edge["relationship_count"],status_text]],
                hovertemplate="<b>%{text[0]} ↔ %{text[1]}</b><br>Underlying company relationships: %{customdata[0]}<br>Evidence: %{customdata[1]}<extra></extra>",showlegend=False))
            underlying_ids = list(edge.get("relationship_ids", []))
            sector_relationship_ids_in_view.update(underlying_ids)
            hit_steps = [step / 10 for step in range(1, 10)]
            fig.add_trace(go.Scatter(
                x=[x1 + (x2-x1)*step for step in hit_steps],
                y=[y1 + (y2-y1)*step for step in hit_steps], mode="markers",
                marker={"size":16,"color":"#83CFC1","opacity":0.025,
                        "line":{"width":1,"color":"#83CFC1"}},
                customdata=[["sector:"+"|".join(sorted((edge["source_sector"],edge["target_sector"])))]
                            for _ in hit_steps],
                text=["Select sector connection for underlying relationships"] * len(hit_steps),
                hovertemplate="<b>%{text}</b><extra></extra>",showlegend=False))
            connection_trace_lookup[len(fig.data)-1] = underlying_ids
        sx=[]; sy=[]; slabels=[]; scustom=[]; ssizes=[]
        for item in visible_sector_nodes:
            x,y=positions[item["sector_id"]]; sx.append(x); sy.append(y); slabels.append(item["name"])
            scustom.append([item["company_count"],item["sector_id"]]); ssizes.append(27+min(item["company_count"],15)*1.4)
        node_trace_index=len(fig.data)
        fig.add_trace(go.Scatter(x=sx,y=sy,mode="markers+text",text=slabels,textposition="bottom center",
            textfont={"size":11,"color":"#E8EFEB"},customdata=scustom,
            marker={"size":ssizes,"color":"#75B8D0","opacity":.96,"line":{"width":1.6,"color":"#D8E7DF"}},
            hovertemplate="<b>%{text}</b><br>Companies represented: %{customdata[0]}<extra></extra>",showlegend=False))
        metrics=st.columns(3)
        metrics[0].metric("Sectors in view",len(visible_sector_nodes))
        metrics[1].metric("Cross-sector links",sum(1 for e in sector_edges if e["source_sector"] in sector_ids and e["target_sector"] in sector_ids))
        metrics[2].metric("Companies represented",sum(s["company_count"] for s in visible_sector_nodes))

    fig.update_layout(template="plotly_dark",height=690,margin={"l":25,"r":25,"t":25,"b":25},
        xaxis={"visible":False,"fixedrange":False},yaxis={"visible":False,"fixedrange":False},
        plot_bgcolor="#071D33",paper_bgcolor="#071D33",dragmode="pan",
        hoverlabel={"bgcolor":"#103D50","font":{"color":"#F4F3EC"}})
    st.subheader("Ecosystem map")
    st.caption("Drag to pan · Scroll to zoom · Select a node to inspect it.")
    chart_event=st.plotly_chart(fig,width="stretch",on_select="rerun",selection_mode="points",key="unified_market_atlas_map")
    selected_points=chart_event.selection.points if chart_event is not None and hasattr(chart_event,"selection") else []
    for point in selected_points:
        curve_number = point.get("curve_number")
        if curve_number in connection_trace_lookup:
            selected_connection_ids = connection_trace_lookup[curve_number]
            st.session_state["selected_map_connection_ids"] = selected_connection_ids
            break
    if not selected_connection_ids:
        selected_connection_ids = st.session_state.get("selected_map_connection_ids", [])
    for point in selected_points:
        if point.get("curve_number")==node_trace_index:
            index=point.get("point_index")
            if mode=="Company ecosystem" and index is not None and 0<=index<len(visible_nodes): selected_node=visible_nodes[index]
            if mode=="Sector ecosystem" and index is not None and 0<=index<len(visible_sector_nodes): selected_sector=visible_sector_nodes[index]
            break

    # Unified, source-auditable relationship index directly below the map.
    if mode == "Company ecosystem":
        visible_connection_ids = [r.get("relationship_id", "") for r in visible_relationships]
        visible_connection_ids += [r.get("candidate_id", "") for r in visible_candidates]
    else:
        visible_connection_ids = sorted(sector_relationship_ids_in_view)
    visible_explanations = [relationship_explanation_lookup[rid] for rid in visible_connection_ids
                            if rid in relationship_explanation_lookup]
    st.divider()
    st.subheader("Relationship explanations")
    st.caption(f"{len(visible_explanations)} underlying connection(s) in the current map view. Select a map line or open an entry below. Documented, reported, illustrative, and inferred records remain distinct.")
    if not visible_explanations:
        st.info("No relationships match the current map view and filters.")
    for explanation in visible_explanations:
        rid = explanation["record_id"]
        title_text = (f"{explanation['source_name']} ↔ {explanation['target_name']} · "
                      f"{explanation['relationship_label']} · {explanation['status']}")
        with st.expander(title_text, expanded=rid in selected_connection_ids):
            if explanation["explanation"]:
                st.write(explanation["explanation"])
            else:
                st.info("No analyst-written explanation is recorded. Available evidence and discovery details are shown below.")
            meta = [f"Status: {explanation['status']}", f"Type: {explanation['relationship_label']}"]
            if explanation["direction"]: meta.append(f"Direction: {explanation['direction']}")
            if explanation["last_evidence_date"]: meta.append(f"Latest evidence: {explanation['last_evidence_date']}")
            if explanation["scope"]: meta.append(f"Scope: {explanation['scope']}")
            st.caption(" · ".join(meta))
            if explanation["confidence_label"]: st.caption(explanation["confidence_label"])
            if explanation["review_status"]: st.caption(f"Review: {explanation['review_status']}")
            if explanation["evidence"]:
                st.markdown("**Supporting evidence**")
                for item in explanation["evidence"]:
                    if item["excerpt"]: st.write(f"> {item['excerpt']}")
                    source_meta = " · ".join(v for v in (item["publisher"], item["date"], item["evidence_type"]) if v)
                    if source_meta: st.caption(source_meta)
                    label = item["title"] or item["publisher"] or "Open original source"
                    if item["url"].startswith(("https://", "http://")):
                        st.markdown(f"[{label}]({item['url']})")
            else:
                st.caption("No external source is linked to this record. It must not be interpreted as independently sourced confirmation.")
            if explanation["record_kind"] == "candidate":
                st.caption("Discovery candidate only · not a confirmed relationship.")

    if mode=="Company ecosystem":
        if selected_node is None and scope == "View by company": selected_node=next((n for n in visible_nodes if n["entity_id"]==focal_id),None)
        if selected_node:
            eid=selected_node["entity_id"]; left,right=st.columns([1,1.7])
            with left:
                st.markdown('<div class="atlas-kicker">Selected company</div>',unsafe_allow_html=True)
                st.subheader(selected_node["name"]); st.write(selected_node.get("description",""))
                if scope == "View by company":
                    st.caption(f"Graph distance from {selected_name}: {hop_distance.get(eid,0)} hop(s)")
                else:
                    st.caption("Selected from the entire company ecosystem map.")
                st.caption(f"Sector: {memberships.get(eid,'Unclassified')}")
            with right:
                st.markdown("**Recorded relationships and evidence**")
                connected=[r for r in company_relationships if r.get("source_id")==eid or r.get("target_id")==eid]
                if not connected: st.info("No recorded company-to-company relationships are linked to this company.")
                for rel in connected:
                    other_id=rel["target_id"] if rel["source_id"]==eid else rel["source_id"]
                    other=node_lookup.get(other_id,{"name":other_id})
                    with st.expander(f"{rel.get('relationship_type','Relationship')} · {other['name']} · {rel.get('evidence_status','Unspecified')}"):
                        st.write(rel.get("description",""))
                        evidence_items=evidence_by_relationship.get(rel.get("relationship_id",""),[])
                        if evidence_items:
                            for evidence in evidence_items:
                                st.write(evidence.get("evidence_summary",""))
                                url=evidence.get("source_url","")
                                if url.startswith(("https://","http://")): st.markdown(f"[{evidence.get('source_title','Open source')}]({url})")
                        else: st.caption("No linked source record is available.")
                inferred=[c for c in candidate_rows if c.get("source_id")==eid or c.get("target_id")==eid]
                if inferred:
                    st.markdown("**Inferred leads — require validation**")
                    for item in inferred[:12]:
                        other_id=item["target_id"] if item["source_id"]==eid else item["source_id"]
                        other=node_lookup.get(other_id,{"name":other_id})
                        with st.expander(f"{item.get('relationship_type','Candidate')} · {other['name']} · score {item.get('confidence','—')}"):
                            st.write(item.get("discovery_reason","")); st.write(item.get("evidence_excerpt",""))
                            url=item.get("article_url","")
                            if url.startswith(("https://","http://")): st.markdown(f"[{item.get('article_title','Open evidence')}]({url})")
                # Company-centered claims whose counterparty has not yet
                # resolved to a canonical registry ID are reviewable here, but
                # are intentionally excluded from the ecosystem graph.
                unresolved_claims = [
                    item for item in discovered_candidates
                    if (item.get("source_id") == eid or item.get("target_id") == eid)
                    and any(str(item.get(field, "")).startswith(("UNRESOLVED:", "AMBIGUOUS:"))
                            for field in ("source_id", "target_id"))
                ]
                if unresolved_claims:
                    st.markdown("**Extracted counterparties not yet in the registry**")
                    st.caption("These claims were extracted from company-specific evidence before entity resolution. They are not map connections or verified relationships.")
                    for item in unresolved_claims[:20]:
                        other_name = item.get("target_name", "") if item.get("source_id") == eid else item.get("source_name", "")
                        with st.expander(f"{item.get('relationship_type', 'Candidate')} · {other_name or 'Unresolved organization'}"):
                            st.write(item.get("evidence_excerpt", ""))
                            st.caption(f"{item.get('review_status', 'Needs review')} · score {item.get('confidence', '—')} · {item.get('claim_status', 'status unknown')}")
                            if item.get("article_url", "").startswith(("https://", "http://")):
                                st.markdown(f"[{item.get('article_title', 'Open evidence')}]({item['article_url']})")
                unresolved_rows = [
                    row for row in load_csv(DATA_DIR / "unresolved_organizations.csv")
                    if row.get("focal_entity_id") == eid
                    and row.get("resolution_status") == "unmatched_to_registry"
                ]
                if unresolved_rows:
                    st.markdown("**Organization resolution queue**")
                    for row in unresolved_rows:
                        with st.expander(row.get("organization_name", "Unresolved organization")):
                            st.write(row.get("context", ""))
                            st.caption(f"First observed: {row.get('first_seen_in', '')} · {row.get('published', 'Date unavailable')}")
                            if row.get("source_url", "").startswith(("https://", "http://")):
                                st.markdown(f"[Open source evidence]({row['source_url']})")
                adjacency_leads = [
                    c for c in discovered_candidates
                    if c.get("relationship_type") == "market_overlap"
                    and (c.get("source_id") == eid or c.get("target_id") == eid)
                ]
                if adjacency_leads:
                    st.markdown("**Market adjacency leads — not relationships**")
                    st.caption("Shared taxonomy can suggest which companies to investigate. These are not graph connections and do not imply competition.")
                    for item in adjacency_leads[:12]:
                        other_id=item["target_id"] if item["source_id"]==eid else item["source_id"]
                        other=node_lookup.get(other_id,{"name":other_id})
                        with st.expander(f"Shared market context · {other['name']} · priority {item.get('confidence','—')}"):
                            st.write(item.get("discovery_reason",""))
                            st.caption("Taxonomy-derived lead · no direct relationship asserted.")
            company_events=[e for e in event_rows if eid in (e.get("company_ids") or "").split("|")]
            st.markdown("**Recent events involving this company**")
            for item in company_events[:8]:
                with st.expander(f"{item.get('title','Untitled event')} · {item.get('last_published','')}"):
                    st.caption(f"{item.get('event_type','Event')} · {item.get('impact_direction','Unclassified')}")
                    st.write(item.get("impact_summary",""))
            if not company_events: st.caption("No source-backed events are mapped to this company.")
    else:
        if selected_sector is None and visible_sector_nodes: selected_sector=visible_sector_nodes[0]
        if selected_sector:
            sector_name=selected_sector["name"]
            members=sorted([n["name"] for n in company_nodes if any(
                sector_name==row.get("sector") and n["entity_id"] in (row.get("company_ids") or "").split(";")
                for row in subsector_rows)],key=str.casefold)
            st.subheader(sector_name)
            st.caption(f"{len(members)} companies represented")
            if members: st.write(" · ".join(members))
            links=[e for e in sector_edges if sector_name in {e["source_sector"],e["target_sector"]}]
            st.markdown("**Cross-sector relationships**")
            if not links: st.info("No recorded cross-sector company relationships are currently mapped to this sector.")
            for edge in links:
                other=edge["target_sector"] if edge["source_sector"]==sector_name else edge["source_sector"]
                st.write(f"**{other}** · {edge['relationship_count']} underlying relationship(s) · {edge['status_counts']}")

    with st.expander("Map legend and interpretation"):
        if mode=="Company ecosystem":
            st.markdown("- **Nodes:** companies only. Node color indicates sector membership.\n- **Solid lines:** current evidence-backed company relationships.\n- **Dotted grey lines:** older documented evidence requiring revalidation; these are not counted as active network links.\n- **Dashed gold lines:** inferred leads requiring validation, from article evidence or shared market-segment overlap.\n- **Entire ecosystem:** every mapped company is shown, including isolated companies.\n- **View by company:** shows the selected company and its first- and second-degree ecosystem. A two-hop path is not a direct relationship.")
        else:
            st.markdown("- **Nodes:** sectors only; companies and subsectors are not drawn.\n- **Lines:** aggregates of recorded company-to-company links crossing sector boundaries.\n- A sector-level line does not imply every company in either sector is connected.")
    
elif page == "Entity Directory":
    st.markdown('<div class="atlas-kicker">The registry</div>', unsafe_allow_html=True)
    st.title("Entity Directory")
    st.caption(
        "Browse the persistent registry of companies, industries, technologies, events, and market drivers."
    )
    query = st.text_input(
        "Search entities",
        placeholder="Enter a company, technology, or subsector",
    )
    directory_filter_col, directory_sector_col = st.columns(2)
    with directory_filter_col:
        type_filter = st.selectbox(
            "Entity type",
            ["All types"] + sorted({node["entity_type"] for node in nodes}),
            key="directory_type",
        )
    with directory_sector_col:
        sector_filter = st.selectbox(
            "Technology sector",
            ["All sectors"] + sorted({node.get("subsector", "") for node in nodes if node.get("subsector")}),
            key="directory_sector",
        )
    filtered = [
        node for node in nodes
        if (type_filter == "All types" or node["entity_type"] == type_filter)
        and (sector_filter == "All sectors" or node.get("subsector", "") == sector_filter)
        and (
            not query
            or query.casefold() in node["name"].casefold()
            or query.casefold() in node.get("description", "").casefold()
            or query.casefold() in node.get("subsector", "").casefold()
        )
    ]
    st.caption(f"{len(filtered)} matching entities across {len({node.get('subsector', '') for node in filtered if node.get('subsector')})} sectors")
    for node in sorted(filtered, key=lambda item: (item["entity_type"], item["name"])):
        with st.expander(f"{node['name']} · {node['entity_type']}"):
            st.write(node.get("description", ""))
            st.caption(
                f"ID: {node['entity_id']} · "
                f"Sector: {safe_text(node.get('subsector', ''))}"
            )
            memberships = [
                row for row in load_csv(DATA_DIR / "subsectors.csv")
                if node["entity_id"] in [value for value in row.get("company_ids", "").split(";") if value]
            ] if node["entity_type"] == "Company" else []
            if memberships:
                st.write("**Ecosystem position**")
                st.caption(" · ".join(f"{row['sector']} / {row['subsector']}" for row in memberships))
            connected = [
                relationship for relationship in valid_relationships
                if relationship["source_id"] == node["entity_id"]
                or relationship["target_id"] == node["entity_id"]
            ]
            st.write("**Recorded connections**")
            if not connected:
                st.caption("No relationships have been recorded for this entity yet.")
            else:
                connection_labels = []
                for relationship in connected:
                    other_id = relationship["target_id"] if relationship["source_id"] == node["entity_id"] else relationship["source_id"]
                    other = node_lookup[other_id]
                    connection_labels.append(
                        f"{other['name']} · {relationship['relationship_type']} · {relationship.get('evidence_status', 'Unspecified')}"
                    )
                selected_connection_label = st.selectbox(
                    "Select a connection to inspect",
                    connection_labels,
                    key=f"entity_connection_{node['entity_id']}",
                )
                selected_connection = connected[connection_labels.index(selected_connection_label)]
                other_id = selected_connection["target_id"] if selected_connection["source_id"] == node["entity_id"] else selected_connection["source_id"]
                other = node_lookup[other_id]
                st.markdown(f"**{node['name']} ↔ {other['name']}**")
                st.write(selected_connection.get("description", "No plain-language explanation has been recorded."))
                st.caption(f"Relationship type: {selected_connection.get('relationship_type', 'Unspecified')} · Evidence status: {selected_connection.get('evidence_status', 'Unspecified')}")
                evidence_items = evidence_by_relationship.get(selected_connection["relationship_id"], [])
                if evidence_items:
                    for evidence_item in evidence_items:
                        if not isinstance(evidence_item, dict):
                            continue
                        st.write(evidence_item.get("evidence_summary", "Evidence summary not provided."))
                        source_title = evidence_item.get("source_title", "Open source")
                        source_url = evidence_item.get("source_url", "")
                        if source_url.startswith(("https://", "http://")):
                            st.markdown(f"[{source_title}]({source_url})")
                        st.caption(
                            f"{evidence_item.get('source_name', 'Source')} · "
                            f"{evidence_item.get('publication_date', 'Date unavailable')} · "
                            f"{evidence_item.get('evidence_type', 'Source')}"
                        )
                else:
                    st.caption("No linked source record is available for this relationship.")

elif page == "News Monitor":
    st.markdown('<div class="atlas-kicker">Signals from the world</div>', unsafe_allow_html=True)
    st.title("News Monitor")
    st.caption(
        "Collected source documents and summaries. A collected record is not automatically relevant, "
        "independently verified, or an endorsement of its claims."
    )
    market_context_article_count = sum(
        1 for article in articles
        if article.get("coverage_scope") == "market_context"
    )
    if market_context_article_count:
        st.info(
            f"{market_context_article_count} market-context documents are included. "
            "Documents without a tracked-company mention remain review-only and may appear as sector research leads; "
            "they are not direct company evidence."
        )
    if not articles:
        st.info("No source documents have been collected yet. Use the refresh action in Source Intelligence when a source is due.")
    else:
        source_names = ["All sources"] + sorted({
            article.get("source_name", "Unknown source") for article in articles
        })
        source_filter = st.selectbox("Source", source_names)
        article_query = st.text_input("Search article titles and summaries")
        filtered_articles = [
            article for article in articles
            if (
                source_filter == "All sources"
                or article.get("source_name") == source_filter
            )
            and (
                not article_query
                or article_query.casefold() in article.get("title", "").casefold()
                or article_query.casefold() in article.get("summary", "").casefold()
            )
        ]
        filtered_articles.sort(
            key=lambda item: item.get("published", "") or item.get("collected_at", ""),
            reverse=True,
        )
        st.caption(f"{len(filtered_articles)} matching collected articles")
        for article in filtered_articles[:100]:
            title = safe_text(article.get("title", ""), "Untitled article")
            with st.expander(title):
                st.caption(
                    f"{safe_text(article.get('source_name', ''))} · "
                    f"{safe_text(article.get('published', ''), 'Publication date unavailable')}" + ( " · Market context — sector review only" if article.get("coverage_scope") == "market_context" else "" )
                )
                if article.get("summary"):
                    st.write(article["summary"][:1200])
                url = article.get("url", "")
                if url.startswith(("https://", "http://")):
                    st.link_button("Open original article", url)
        if len(filtered_articles) > 100:
            st.info("Showing the first 100 matches. Narrow your search to see more.")

    if sources:
        with st.expander("Configured collection sources"):
            for source in sources:
                state = (
                    "Enabled"
                    if source.get("enabled", "").lower() == "true"
                    else "Disabled"
                )
                st.write(
                    f"**{source.get('name', source.get('source_id', 'Source'))}** · "
                    f"{state} · {source.get('source_type', 'Unclassified')} · {source.get('coverage_scope', 'company').replace('_', ' ')}"
                )


elif page == "Source Intelligence":
    st.markdown('<div class="atlas-kicker">What the sources are telling us</div>', unsafe_allow_html=True)
    st.title("Source Intelligence")
    st.caption("Company-organized findings extracted from collected source titles and summaries. Every finding links back to its originating article; extracted mentions are not independently verified facts.")

    quality_cols = st.columns(5)
    quality_cols[0].metric("Collected documents", data_quality["document_count"])
    quality_cols[1].metric("Accepted", data_quality["status_counts"].get("accepted", 0))
    quality_cols[2].metric("Needs review", data_quality["status_counts"].get("needs_review", 0))
    quality_cols[3].metric("Companies with financials",
                           f"{data_quality['companies_with_financials']} / {len(data_quality['company_coverage'])}")
    quality_cols[4].metric("Market-context documents", data_quality["market_context_document_count"])
    with st.expander("Document freshness"):
        st.dataframe([{"Publication age": label, "Documents": count}
                      for label, count in data_quality["freshness"].items()],
                     use_container_width=True, hide_index=True)
    with st.expander("Source coverage and diversity"):
        st.dataframe([{"Source": row["source_name"], "Documents": row["documents"],
                       "Accepted": row["accepted"], "Needs review": row["needs_review"],
                       "Distinct domains": row["distinct_domains"],
                       "Latest publication": row["latest_publication"]}
                      for row in data_quality["source_coverage"]],
                     use_container_width=True, hide_index=True)
    coverage = data_quality["coverage_summary"]
    coverage_cols = st.columns(4)
    coverage_cols[0].metric("Strong profiles", coverage["strong"])
    coverage_cols[1].metric("Developing", coverage["developing"])
    coverage_cols[2].metric("Limited", coverage["limited"])
    coverage_cols[3].metric("Average coverage score", f'{coverage["average_score"]}/100')
    with st.expander("Company intelligence coverage and research priorities", expanded=True):
        st.caption(
            "Coverage measures the depth and diversity of available evidence, not company quality. "
            "Profiles are ranked from weakest to strongest so research effort can be directed at the largest gaps."
        )
        st.dataframe([{
            "Company": row["company"],
            "Coverage score": row["coverage_score"],
            "Status": row["coverage_tier"],
            "Accepted docs": row["accepted_documents"],
            "Review-only docs": row["review_documents"],
            "Accepted independent domains": row["accepted_independent_source_domains"],
            "Core financial metrics": f'{len(row["financial_metrics"])}/6',
            "Evidence-backed relationships": row["evidence_backed_relationships"],
            "Depth score": row["coverage_components"]["document_depth"],
            "Diversity score": row["coverage_components"]["source_diversity"],
            "Freshness score": row["coverage_components"]["freshness"],
            "Financial score": row["coverage_components"]["financial_breadth"],
            "Relationship score": row["coverage_components"]["documented_relationships"],
            "Latest accepted source": row["latest_accepted_publication"],
        } for row in data_quality["company_coverage"]],
            use_container_width=True, hide_index=True)
        priority_rows = [row for row in data_quality["company_coverage"] if row["coverage_gaps"]]
        if priority_rows:
            selected_priority = st.selectbox(
                "Inspect a company's missing evidence",
                [row["company"] for row in priority_rows],
                key="coverage_gap_company",
            )
            selected_coverage = next(row for row in priority_rows if row["company"] == selected_priority)
            st.write("**Research gaps for " + selected_priority + "**")
            for gap in selected_coverage["coverage_gaps"]:
                st.markdown("- " + gap)
            with st.expander("How the coverage score is calculated"):
                st.markdown(
                    "- **25% source depth:** accepted documents count fully; review-only documents count at 35%. Target: 8 accepted-equivalent documents.\n"
                    "- **20% source diversity:** distinct independent publisher domains among accepted documents (excluding company-controlled and regulatory sources). Target: 3.\n"
                    "- **15% freshness:** age of the latest accepted document; full credit through 30 days, declining to zero after one year.\n"
                    "- **20% financial breadth:** coverage of six core financial metrics.\n"
                    "- **20% relationship evidence:** documented company-to-company relationships with linked evidence. Target: 3.\n\n"
                    "A missing relationship means the platform lacks qualifying evidence; it does not prove that no relationship exists."
                )
        if data_quality["companies_without_documents"]:
            st.warning("No collected documents currently match: " +
                       ", ".join(data_quality["companies_without_documents"]))

    with st.expander("Canonical entity alias collisions"):
        alias_collisions = load_csv(DATA_DIR / "entity_alias_collisions.csv")
        if alias_collisions:
            st.warning("These normalized aliases belong to more than one company and are excluded from automatic exact-name matching.")
            st.dataframe(alias_collisions, use_container_width=True, hide_index=True)
        else:
            st.caption("No cross-company alias collisions were detected in the current registry.")

    with st.expander("Relationship taxonomy and classification quality"):
        recorded_audit = data_quality["relationship_type_audit"]
        candidate_audit = data_quality["candidate_type_audit"]
        canonical_rows = [
            {"Canonical relationship": kind, "Recorded rows": count}
            for kind, count in recorded_audit["canonical_counts"].items()
        ]
        st.dataframe(canonical_rows, use_container_width=True, hide_index=True)
        st.caption(
            "Structural entity-graph predicates, neutral market-overlap leads, "
            "and unknown labels are counted separately; none are silently treated "
            "as one of the ten direct company relationship types."
        )
        audit_cols = st.columns(4)
        audit_cols[0].metric("Structural predicates", sum(recorded_audit["structural_type_counts"].values()))
        audit_cols[1].metric("Legacy labels", sum(recorded_audit["legacy_alias_counts"].values()))
        audit_cols[2].metric("Unknown recorded labels", sum(recorded_audit["unknown_type_counts"].values()))
        audit_cols[3].metric("Market-overlap leads", sum(candidate_audit["investigative_lead_counts"].values()))
        if recorded_audit["legacy_alias_counts"] or recorded_audit["unknown_type_counts"]:
            st.warning(
                "Relationship registry labels need review: "
                + str({
                    "legacy_aliases": recorded_audit["legacy_alias_counts"],
                    "unknown": recorded_audit["unknown_type_counts"],
                })
            )
        if candidate_audit["unknown_type_counts"]:
            st.warning("Unknown candidate labels: " + str(candidate_audit["unknown_type_counts"]))

    company_nodes = sorted(
        [node for node in nodes if node.get("entity_type") == "Company"],
        key=lambda item: item.get("name", "")
    )
    source_companies = ["All companies"] + [node["name"] for node in company_nodes]
    selected_company = st.selectbox("Company", source_companies, key="source_intel_company")
    if selected_company != "All companies":
        selected_company_node = next(node for node in company_nodes if node["name"] == selected_company)
        research_col, research_info_col = st.columns([1, 2])
        with research_col:
            if st.button("Search this company now", key="run_company_specific_research"):
                try:
                    from company_research import research_company
                    with st.spinner(f"Searching sources specifically for {selected_company} and extracting its organization relationships..."):
                        research_result = research_company(selected_company_node, company_nodes, max_records=100)
                    st.session_state["company_research_result"] = {
                        "company": selected_company,
                        "searched": research_result["searched"],
                        "stored": research_result["stored"],
                        "claims": research_result["claims"],
                        "unresolved": research_result["unresolved_organizations"],
                    }
                    from discover_relationships import discover_relationships
                    discover_relationships()
                    st.rerun()
                except Exception as research_error:
                    st.error(f"Company-specific research failed: {research_error}")
        with research_info_col:
            st.caption("Runs a targeted one-company news search, enriches the resulting documents, extracts explicit relationship claims, and keeps organizations missing from the registry in a separate resolution queue.")
    previous_company_research = st.session_state.get("company_research_result")
    if previous_company_research and previous_company_research.get("company") == selected_company:
        st.success(
            f"Company search completed: {previous_company_research['searched']} results found, "
            f"{previous_company_research['stored']} documents retained, "
            f"{previous_company_research['claims']} relationship claims extracted, "
            f"{previous_company_research['unresolved']} organizations awaiting registry resolution."
        )
    source_names = ["All sources"] + sorted({f.get("source_name", "") for f in intelligence.get("findings", []) if f.get("source_name")})
    selected_source = st.selectbox("Publication", source_names, key="source_intel_source")
    finding_types = ["All finding types"] + sorted({f.get("finding_type", "") for f in intelligence.get("findings", []) if f.get("finding_type")})
    selected_finding_type = st.selectbox("Finding type", finding_types, key="source_intel_type")
    finding_query = st.text_input("Search findings", placeholder="Try data centers, investment, memory...", key="source_intel_query")

    selected_entity_ids = {
        node["entity_id"] for node in company_nodes
        if selected_company == "All companies" or node["name"] == selected_company
    }
    visible_findings = [
        finding for finding in intelligence.get("findings", [])
        if finding.get("entity_id") in selected_entity_ids
        and (selected_source == "All sources" or finding.get("source_name") == selected_source)
        and (selected_finding_type == "All finding types" or finding.get("finding_type") == selected_finding_type)
        and (not finding_query or finding_query.casefold() in finding.get("excerpt", "").casefold() or finding_query.casefold() in finding.get("article_title", "").casefold())
    ]
    st.caption(f"{len(visible_findings)} extracted findings · {len({f.get('article_id') for f in visible_findings})} source articles")
    if not visible_findings:
        st.info("No findings match these filters yet. Collect more articles or broaden the filters.")
    else:
        grouped_findings = {}
        for finding in visible_findings:
            grouped_findings.setdefault(finding.get("entity_name", "Unknown company"), []).append(finding)
        for company_name, company_findings in grouped_findings.items():
            with st.expander(f"{company_name} · {len(company_findings)} findings", expanded=(selected_company != "All companies")):
                for finding in company_findings:
                    st.markdown(f"- **{finding.get('finding_type', 'Finding')}:** {finding.get('excerpt', '')}")
                    article_url = finding.get("url", "")
                    article_title = finding.get("article_title", "Open source article")
                    publication = finding.get("source_name", "Unknown source")
                    published = finding.get("published", "")
                    metadata = " · ".join(part for part in [publication, published] if part)
                    if article_url.startswith(("https://", "http://")):
                        st.markdown(f"  [{article_title}]({article_url})")
                    if metadata:
                        st.caption(metadata)
                    st.divider()

    if source_state_rows:
        with st.expander("Source refresh health"):
            state_by_id = {row.get("source_id"): row for row in source_state_rows}
            st.dataframe([
                {"Source": source.get("name", source.get("source_id", "")),
                 "Status": state_by_id.get(source.get("source_id"), {}).get("last_status",
                          state_by_id.get(source.get("source_id"), {}).get("status", "Not yet run")),
                 "Last success": state_by_id.get(source.get("source_id"), {}).get("last_success_at",
                               state_by_id.get(source.get("source_id"), {}).get("last_checked", "—")),
                 "Next due": state_by_id.get(source.get("source_id"), {}).get("next_due_at", "Calculated from refresh interval"),
                 "Cooldown until": state_by_id.get(source.get("source_id"), {}).get("cooldown_until", "—")}
                for source in sources
            ], use_container_width=True, hide_index=True)

    st.divider()
    st.subheader("Refresh source data")
    st.caption("Runs only sources whose configured refresh interval is due, while respecting failure cooldowns. Collection may take several minutes depending on SEC and news-provider availability.")
    if st.session_state.get("last_collection_result"):
        previous_run = st.session_state.pop("last_collection_result")
        st.success(f"Collection finished: {previous_run['accepted_this_run']} new documents, {previous_run.get('needs_review_this_run', 0)} needing review, {previous_run.get('refreshed_this_run', 0)} refreshed, {previous_run['rejected_this_run']} rejected.")
        st.json(previous_run["runs"])
    if st.button("Collect sources due for refresh", key="run_due_collection"):
        try:
            from market_data_pipeline import run_pipeline
            with st.spinner("Collecting and filtering source data..."):
                st.session_state["last_collection_result"] = run_pipeline(due_only=True)
            st.rerun()
        except Exception as refresh_error:
            st.error(f"Collection could not complete: {refresh_error}")

    with st.expander("Extraction methodology"):
        st.write("The current engine matches known company names and aliases in article titles and RSS summaries, then stores sentence-level excerpts as findings. Topic categories are matched using a maintained vocabulary. This is a transparent first-pass extraction system, not semantic verification or full-article analysis.")


elif page == "Trend Explorer":
    st.markdown('<div class="atlas-kicker">Patterns across the ecosystem</div>', unsafe_allow_html=True)
    st.title("Trend Explorer")
    st.caption("Explore normalized topics appearing in collected article titles and summaries. Counts represent distinct articles, not raw repeated keyword mentions.")
    trend_mode = st.radio("Explore", ["Global trends", "Company trends"], horizontal=True, key="trend_mode")
    if trend_mode == "Global trends":
        topic_rows = intelligence.get("topics", [])
        populated_topics = [row for row in topic_rows if row.get("article_count", 0)]
        if populated_topics:
            import pandas as pd
            trend_df = pd.DataFrame(populated_topics).head(20).set_index("name")
            st.bar_chart(trend_df["article_count"], horizontal=True)
            st.dataframe(
                [{"Topic": row["name"], "Articles": row["article_count"]} for row in populated_topics],
                use_container_width=True,
                hide_index=True,
            )
        else:
            st.info("No topics have been identified yet. Collect articles to populate trend data.")
    else:
        trend_companies = sorted([node for node in nodes if node.get("entity_type") == "Company"], key=lambda item: item.get("name", ""))
        selected_trend_company = st.selectbox("Company", [node["name"] for node in trend_companies], key="trend_company")
        selected_trend_id = next((node["entity_id"] for node in trend_companies if node["name"] == selected_trend_company), "")
        company_topics = [row for row in entity_topic_rows if row.get("entity_id") == selected_trend_id]
        if company_topics:
            import pandas as pd
            trend_df = pd.DataFrame(company_topics).sort_values("article_count", ascending=True).tail(20).set_index("topic")
            st.bar_chart(trend_df["article_count"], horizontal=True)
            st.dataframe(
                [{"Topic": row["topic"], "Articles": row["article_count"]} for row in sorted(company_topics, key=lambda item: item["article_count"], reverse=True)],
                use_container_width=True,
                hide_index=True,
            )
        else:
            st.info("No topic associations have been found for this company in the currently collected articles.")

    # Shared-topic signals surface companies worth investigating together.
    topic_sets = {}
    topic_counts = {}
    for row in entity_topic_rows:
        entity_id = row.get("entity_id")
        if entity_id:
            topic_sets.setdefault(entity_id, set()).add(row.get("topic"))
            topic_counts[(entity_id, row.get("topic"))] = row.get("article_count", 0)
    company_entities = [node for node in nodes if node.get("entity_type") == "Company"]
    shared_signals = []
    for index, first in enumerate(company_entities):
        for second in company_entities[index + 1:]:
            common = sorted(topic_sets.get(first["entity_id"], set()) & topic_sets.get(second["entity_id"], set()))
            if common:
                shared_signals.append({
                    "Company A": first["name"],
                    "Company B": second["name"],
                    "Shared topics": ", ".join(common[:5]),
                    "Topic overlap": len(common),
                })
    shared_signals.sort(key=lambda row: (row["Topic overlap"], row["Company A"]), reverse=True)
    st.divider()
    st.subheader("Shared-topic connection signals")
    st.caption("Companies appearing in articles about overlapping topics. These are research leads, not evidence of a direct business relationship.")
    if shared_signals:
        st.dataframe(shared_signals[:30], use_container_width=True, hide_index=True)
    else:
        st.info("Shared-topic signals will appear as more companies and articles are covered.")

    st.divider()
    st.subheader("How to interpret these trends")
    st.write("Topics are assigned using a transparent keyword vocabulary. A company-topic association means that the company and topic appeared in the same collected article; it does not prove a business relationship. Shared topics can help prioritize articles for further investigation, but they do not create confirmed connections.")

elif page == "Sector View":
    st.markdown('<div class="atlas-kicker">Structure of the technology economy</div>', unsafe_allow_html=True)
    st.title("Sector View")
    st.caption("A sector is assembled from the maintained company-to-subsector registry, recorded relationships, normalized financial observations, and source-backed events. Missing coverage is shown as missing, not inferred.")
    if not sector_views:
        st.info("No sector memberships are available. Populate data/subsectors.csv to build this view.")
    else:
        sector_names = [row["sector"] for row in sector_views]
        selected_sector_name = st.selectbox("Explore a sector", sector_names, key="sector_view_selector")
        selected_sector = next(row for row in sector_views if row["sector"] == selected_sector_name)
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Mapped companies", selected_sector["company_count"])
        c2.metric("Subsectors", len(selected_sector["subsectors"]))
        c3.metric("Recorded connections", sum(selected_sector["relationship_counts"].values()))
        c4.metric("Events and context leads", len(selected_sector["events"]))
        st.subheader("Sector structure")
        for sub in selected_sector["subsectors"]:
            with st.expander(f"{sub['name']} · {len(sub['company_ids'])} mapped companies"):
                st.write(sub.get("description", ""))
                st.write(" · ".join(sub["company_names"]) or "No company memberships recorded.")
        st.subheader("Companies in this sector")
        for company in selected_sector["companies"]:
            st.markdown(f"**{company['name']}** · {company.get('subsector', 'Sector membership recorded')}")
            st.caption(company.get("description", ""))
        st.subheader("Relationship composition")
        if selected_sector["relationship_counts"]:
            st.dataframe([{"Relationship type": k, "Recorded edges": v}
                          for k, v in sorted(selected_sector["relationship_counts"].items(),
                                             key=lambda x: x[1], reverse=True)],
                         use_container_width=True, hide_index=True)
        else:
            st.info("No recorded company-to-company relationships currently intersect this sector.")
        st.subheader("Sector events and context leads")
        if selected_sector["events"]:
            for event in selected_sector["events"][:20]:
                with st.expander(f"{event['title']} · {event['last_published']}"):
                    if event.get("event_status") == "context_only_review":
                        st.caption(f"Context-only review lead · {event['event_type']} · keyword-tagged sector relevance")
                    else:
                        st.caption(f"Company-linked source event · {event['event_type']} · {event['impact_direction']} · {event['evidence_count']} evidence record(s)")
                    st.write(event["impact_summary"])
                    if event.get("company_names"):
                        st.write("Companies: " + event["company_names"])
                    else:
                        st.caption("No tracked company is identified in this context-only source.")
                    try:
                        evidence_items = json.loads(event.get("evidence_items", "[]"))
                    except (TypeError, ValueError):
                        evidence_items = []
                    for evidence_item in evidence_items:
                        source_url = evidence_item.get("url", "")
                        if source_url.startswith(("https://", "http://")):
                            st.markdown(f"[Open source: {evidence_item.get('source', 'Publisher')}]({source_url})")
        else:
            st.info("No source-backed events have been mapped to this sector yet.")
        st.caption("Sector membership is curated taxonomy. Relationship counts are recorded links, not a measure of economic dependence. Event pathways are hypotheses unless supported by explicit relationship evidence.")

elif page == "Company Explorer":
    st.markdown('<div class="atlas-kicker">Search, explore and understand a company</div>', unsafe_allow_html=True)
    st.title("Company Explorer")
    st.caption("A unified company profile combining registry information, documented connections, financial observations, company news, extracted source findings and topic trends. Extracted mentions and shared topics are research signals, not verified facts.")
    company_options = sorted([n for n in nodes if n.get("entity_type") == "Company"],
                             key=lambda n: n.get("name", ""))
    if not company_options:
        st.info("No companies are registered.")
    else:
        explorer_query = st.text_input(
            "Search companies",
            placeholder="Type a company name or ticker (for example, AMD)",
            key="company_explorer_search",
        )
        explorer_tickers = load_csv(DATA_DIR / "company_tickers.csv")
        matching_companies = match_company_search(explorer_query, company_options, explorer_tickers)
        explorer_options = matching_companies if explorer_query else company_options
        if explorer_query and not explorer_options:
            st.info("No registered company matches that name or ticker.")
            explorer_options = company_options
        selected_company_name = st.selectbox(
            "Company profile",
            [n["name"] for n in explorer_options],
            key="company_view_selector",
        )
        selected_company_node = next(n for n in company_options if n["name"] == selected_company_name)
        profile = build_company_view(selected_company_node["entity_id"], nodes, subsector_rows,
                                     valid_relationships, lifecycle_candidates, event_rows,
                                     normalized_financials, collected_documents)
        st.subheader(profile["entity"]["name"])
        st.write(profile["entity"].get("description", ""))
        st.caption(" · ".join(f"{m['sector']} / {m['subsector']}" for m in profile["memberships"])
                   or "No sector membership recorded.")
        m1, m2, m3, m4 = st.columns(4)
        m1.metric("Recorded relationships", len(profile["relationships"]))
        m2.metric("Candidates for review", len(profile["candidates"]))
        m3.metric("Observed events", len(profile["events"]))
        m4.metric("Financial observations", len(profile["financial_facts"]))
        st.divider()
        st.subheader("Financial profile")
        financial_profile = build_financial_profile(profile["financial_facts"])
        if financial_profile["metrics"]:
            st.caption(f"Comparable standalone {financial_profile['period_class']} period ending {financial_profile['period_end']} · USD observations only")
            metric_labels = [("revenue", "Revenue"), ("operating_income", "Operating income"),
                             ("net_income", "Net income"), ("research_and_development", "R&D")]
            financial_cols = st.columns(4)
            for column, (metric, label) in zip(financial_cols, metric_labels):
                value = financial_profile["metrics"].get(metric)
                if value is not None:
                    growth = financial_profile["growth"].get(metric, {}).get("yoy")
                    delta = f"{growth:+.1f}% YoY" if growth is not None else None
                    column.metric(label, f"${value:,.0f}", delta=delta)
            ratio_rows = [{"Ratio": label, "Value": f"{value:.1f}%"}
                          for key, label in [
                              ("operating_margin", "Operating margin"),
                              ("net_margin", "Net margin"),
                              ("research_and_development_intensity", "R&D / revenue"),
                              ("cash_to_assets", "Cash / assets")]
                          if (value := financial_profile["ratios"].get(key)) is not None]
            if ratio_rows:
                st.caption("Margins and balance-sheet ratios use values from the same comparable period.")
                st.dataframe(ratio_rows, use_container_width=True, hide_index=True)
            growth_rows = [{"Metric": metric.replace("_", " ").title(),
                            "Quarter-over-quarter": (f"{values['qoq']:+.1f}%" if values["qoq"] is not None else "—"),
                            "Year-over-year": (f"{values['yoy']:+.1f}%" if values["yoy"] is not None else "—")}
                           for metric, values in financial_profile["growth"].items()]
            if growth_rows:
                st.dataframe(growth_rows, use_container_width=True, hide_index=True)
            latest_rows = [{"Metric": metric.replace("_", " ").title(),
                            "Latest value": f"${item['value']:,.0f}",
                            "Period end": item["period_end"],
                            "Period type": item["period_class"]}
                           for metric, item in financial_profile["latest_by_metric"].items()]
            st.caption("Latest eligible observation by metric; dates can differ when issuers report on different schedules.")
            st.dataframe(latest_rows, use_container_width=True, hide_index=True)
        else:
            st.info("No eligible standalone quarterly or annual USD observations are available for this company yet. YTD and point-in-time facts are intentionally excluded from flow ratios.")
        st.subheader("Recorded relationships")
        if profile["relationships"]:
            for rel in profile["relationships"]:
                other_id = rel["target_id"] if rel["source_id"] == selected_company_node["entity_id"] else rel["source_id"]
                other = node_lookup.get(other_id, {"name": other_id})
                with st.expander(f"{rel.get('relationship_type', 'Relationship')} · {other['name']} · {rel.get('evidence_status', 'Unspecified')}"):
                    st.write(rel.get("description", ""))
                    lifecycle = next((x for x in lifecycle_recorded if x.get("relationship_id") == rel.get("relationship_id")), None)
                    if lifecycle:
                        st.caption(f"Evidence lifecycle: {lifecycle['lifecycle_status']} · {lifecycle['lifecycle_reason']}")
                    evidence = evidence_by_relationship.get(rel.get("relationship_id", ""), [])
                    if evidence:
                        for item in evidence:
                            st.write(item.get("evidence_summary", ""))
                            if item.get("source_url", "").startswith(("https://", "http://")):
                                st.markdown(f"[{item.get('source_title', 'Open evidence')}]({item['source_url']})")
                    else:
                        st.caption("No linked evidence record is available.")
        else:
            st.info("No recorded relationships are linked to this company.")
        st.subheader("Discovered relationship candidates")
        if profile["candidates"]:
            for candidate in profile["candidates"]:
                with st.expander(f"{candidate.get('relationship_type', 'Candidate')} · {candidate.get('target_name', candidate.get('source_name', 'Company'))} · {candidate.get('lifecycle_status', 'unknown')}"):
                    st.write(candidate.get("evidence_excerpt", ""))
                    st.caption(candidate.get("lifecycle_reason", ""))
                    if candidate.get("article_url", "").startswith(("https://", "http://")):
                        st.markdown(f"[Read original evidence]({candidate['article_url']})")
        else:
            st.info("No relationship candidates currently involve this company.")
        st.subheader("Organizations awaiting registry resolution")
        unresolved_for_company = [
            row for row in load_csv(DATA_DIR / "unresolved_organizations.csv")
            if row.get("focal_entity_id") == selected_company_node["entity_id"]
        ]
        if unresolved_for_company:
            st.caption("These organizations were extracted from company-specific evidence before registry matching. They are not yet registered companies or confirmed graph nodes.")
            for unresolved in unresolved_for_company:
                with st.expander(unresolved.get("organization_name", "Unresolved organization")):
                    st.write(unresolved.get("context", ""))
                    st.caption(f"First observed in: {unresolved.get('first_seen_in', 'Source unavailable')} · {unresolved.get('published', 'Date unavailable')}")
                    possible_matches = rank_entity_matches(
                        unresolved.get("organization_name", ""), nodes, limit=3
                    )
                    if possible_matches:
                        st.caption(
                            "Possible registry matches · fuzzy matches are suggestions only "
                            "and do not create or merge graph nodes."
                        )
                        st.dataframe([{
                            "Possible company": item["entity_name"],
                            "Similarity": f"{item['similarity']:.1%}",
                            "Matched alias": item["matched_alias"],
                        } for item in possible_matches], use_container_width=True, hide_index=True)
                    if unresolved.get("source_url", "").startswith(("https://", "http://")):
                        st.markdown(f"[Open source evidence]({unresolved['source_url']})")
        else:
            st.info("No unmatched organizations have been extracted for this company yet. Run company-specific research from Source Intelligence.")
        st.subheader("Company events")
        if profile["events"]:
            for event in profile["events"][:20]:
                with st.expander(f"{event['title']} · {event['last_published']}"):
                    st.caption(f"{event['event_type']} · {event['impact_direction']}")
                    st.write(event["impact_summary"])
        else:
            st.info("No source-backed events are currently mapped to this company.")
        st.subheader("Recent source documents")
        for doc in profile["documents"][:15]:
            with st.expander(f"{doc.get('title', 'Untitled')} · {doc.get('published', 'Date unavailable')}"):
                st.caption(f"{doc.get('source_name', 'Source')} · quality {doc.get('quality_score', 'n/a')} · relevance {doc.get('relevance_score', 'n/a')}")
                st.write(doc.get("summary", ""))
                if doc.get("url", "").startswith(("https://", "http://")):
                    st.markdown(f"[Open source]({doc['url']})")


        st.divider()
        st.subheader("Source intelligence")
        company_findings = findings_by_entity.get(selected_company_node["entity_id"], [])
        st.caption("Sentence-level findings extracted from collected article titles and summaries. These are discovery signals, not independently verified claims.")
        if company_findings:
            for finding in company_findings[:30]:
                with st.expander(f"{finding.get('finding_type', 'Finding')} · {finding.get('article_title', 'Source article')}"):
                    st.write(finding.get("excerpt", ""))
                    st.caption(" · ".join(part for part in (finding.get("source_name", ""), finding.get("published", "")) if part))
                    if finding.get("url", "").startswith(("https://", "http://")):
                        st.markdown(f"[Open original article]({finding['url']})")
        else:
            st.info("No extracted findings are currently associated with this company.")

        st.divider()
        st.subheader("Topic and trend signals")
        company_topics = [row for row in entity_topic_rows if row.get("entity_id") == selected_company_node["entity_id"]]
        if company_topics:
            import pandas as pd
            topic_frame = pd.DataFrame(company_topics).sort_values("article_count", ascending=True).tail(15).set_index("topic")
            st.bar_chart(topic_frame["article_count"], horizontal=True)
            st.dataframe([{"Topic": row.get("topic", ""), "Articles": row.get("article_count", 0)}
                          for row in sorted(company_topics, key=lambda item: item.get("article_count", 0), reverse=True)],
                         use_container_width=True, hide_index=True)
        else:
            st.info("No topic associations are currently available for this company.")

        company_coverage = next((row for row in data_quality.get("company_coverage", [])
                                 if row.get("company") == selected_company_node.get("name")), None)
        if company_coverage:
            with st.expander("Source coverage and research gaps"):
                st.metric("Evidence coverage score", company_coverage.get("coverage_score", 0))
                st.caption(f"Coverage tier: {company_coverage.get('coverage_tier', 'unclassified')}")
                for gap in company_coverage.get("coverage_gaps", []):
                    st.write("• " + gap)

        with st.expander("Browse the wider entity registry"):
            registry_query = st.text_input("Search companies, technologies and industries", key="company_explorer_registry_query")
            registry_types = ["All types"] + sorted({node.get("entity_type", "Unknown") for node in nodes})
            registry_type = st.selectbox("Registry type", registry_types, key="company_explorer_registry_type")
            registry_rows = [
                node for node in nodes
                if (registry_type == "All types" or node.get("entity_type") == registry_type)
                and (not registry_query or registry_query.casefold() in node.get("name", "").casefold()
                     or registry_query.casefold() in node.get("description", "").casefold())
            ]
            st.dataframe([{
                "Entity": node.get("name", ""),
                "Type": node.get("entity_type", ""),
                "Description": node.get("description", ""),
            } for node in registry_rows], use_container_width=True, hide_index=True)

elif page == "Stock Similarity":
    st.markdown('<div class="atlas-kicker">Market behavior, measured</div>', unsafe_allow_html=True)
    st.title("Stock Performance Similarity")
    st.caption(
        "Search a tracked public company and compare its price-return pattern with other "
        "tracked companies over the same dates. This measures historical co-movement, "
        "not business similarity or a prediction of future performance."
    )

    ticker_rows = load_csv(DATA_DIR / "company_tickers.csv")
    enabled_tickers = {
        row.get("entity_id"): row.get("ticker", "").strip().upper()
        for row in ticker_rows
        if row.get("ticker", "").strip()
        and row.get("enabled", "").strip().casefold() in {"true", "1", "yes"}
    }
    listed_companies = sorted(
        [node for node in nodes
         if node.get("entity_type") == "Company"
         and node.get("entity_id") in enabled_tickers],
        key=lambda node: node.get("name", "").casefold(),
    )
    if len(listed_companies) < 2:
        st.info("At least two companies with enabled ticker mappings are required.")
    else:
        company_by_name = {node["name"]: node for node in listed_companies}
        selected_stock_company = st.selectbox(
            "Search a company",
            list(company_by_name),
            key="stock_similarity_company",
        )
        selected_period = st.radio(
            "Comparison period",
            list(STOCK_SIMILARITY_PERIODS),
            horizontal=True,
            key="stock_similarity_period",
        )
        if st.button("Find most similar stocks", key="run_stock_similarity"):
            try:
                with st.spinner(
                    f"Retrieving Nasdaq price history and comparing {selected_stock_company} "
                    f"against the tracked ticker universe..."
                ):
                    stock_result = rank_similar_companies(
                        company_by_name[selected_stock_company]["entity_id"],
                        nodes,
                        ticker_rows,
                        selected_period,
                    )
                st.session_state["stock_similarity_result"] = stock_result
                st.session_state["stock_similarity_selection"] = {
                    "company": selected_stock_company,
                    "period": selected_period,
                }
            except Exception as stock_error:
                st.error(f"Stock comparison could not be completed: {stock_error}")

        stock_result = st.session_state.get("stock_similarity_result")
        stock_selection = st.session_state.get("stock_similarity_selection", {})
        if stock_result and stock_selection == {
            "company": selected_stock_company,
            "period": selected_period,
        }:
            matches = stock_result.get("matches", [])
            st.caption(
                f"Source: {stock_result.get('provider', 'Nasdaq')} · "
                f"Method: {stock_result.get('method', '')}"
            )
            if matches:
                best = matches[0]
                if best["similarity_score"] <= 0:
                    st.warning(
                        "No positively similar return pattern was found in the available ticker universe "
                        "for this period. The highest-ranked result is only the least dissimilar available match."
                    )
                metric_cols = st.columns(4)
                metric_cols[0].metric("Closest match", best["company"])
                metric_cols[1].metric("Ticker", best["ticker"])
                metric_cols[2].metric("Performance similarity", f"{best['similarity_score']:.1f}/100")
                metric_cols[3].metric("Return correlation", f"{best['correlation'] * 100:+.1f}%")
                st.caption(
                    f"Matched trading history: {best['overlap_start']} to {best['overlap_end']}. "
                    "The similarity score rewards positive return correlation and penalizes large volatility differences. "
                    "Negative correlation indicates opposite movement."
                )

                match_options = {
                    f"{row['company']} ({row['ticker']}) · {row['similarity_score']:+.1f}": row
                    for row in matches[:10]
                }
                selected_match_label = st.selectbox(
                    "Compare against another highly ranked match",
                    list(match_options),
                    key="stock_similarity_match",
                )
                selected_match = match_options[selected_match_label]
                figure = go.Figure()
                for series, label in [
                    (selected_match["target_normalized"], stock_result["target"]["company"]),
                    (selected_match["candidate_normalized"], selected_match["company"]),
                ]:
                    figure.add_trace(go.Scatter(
                        x=[point[0] for point in series],
                        y=[point[1] for point in series],
                        mode="lines",
                        name=label,
                        line={"width": 2.5},
                        hovertemplate="%{x}<br>Indexed value: %{y:.2f}<extra>%{fullData.name}</extra>",
                    ))
                figure.update_layout(
                    title=f"Normalized performance · {selected_period}",
                    xaxis_title="Trading date",
                    yaxis_title="Indexed price (first common observation = 100)",
                    template="plotly_dark",
                    paper_bgcolor="rgba(0,0,0,0)",
                    plot_bgcolor="rgba(7,26,34,.55)",
                    legend={"orientation": "h", "y": 1.08},
                    margin={"l": 20, "r": 20, "t": 70, "b": 20},
                    hovermode="x unified",
                )
                st.plotly_chart(figure, use_container_width=True)
                st.subheader("Closest historical performance matches")
                st.dataframe(
                    [{
                        "Rank": index + 1,
                        "Company": row["company"],
                        "Ticker": row["ticker"],
                        "Performance similarity": f"{row['similarity_score']:.1f}/100",
                        "Return correlation": f"{row['correlation'] * 100:+.1f}%",
                        "Relative volatility": f"{row['volatility_ratio']:.2f}x",
                        "Shared observations": row["observations"],
                        "Overlapping from": row["overlap_start"],
                        "Through": row["overlap_end"],
                    } for index, row in enumerate(matches[:10])],
                    use_container_width=True,
                    hide_index=True,
                )
            else:
                st.warning(
                    "No comparable matches met the minimum overlapping-history requirement "
                    "for this period. This is not evidence that no similar stocks exist; "
                    "the available Nasdaq observations may be incomplete."
                )
            errors = stock_result.get("errors", [])
            if errors:
                with st.expander(f"Symbols unavailable from Nasdaq ({len(errors)})"):
                    st.dataframe(errors, use_container_width=True, hide_index=True)
            st.caption(
                "Data note: this feature currently uses Nasdaq's public quote-page endpoints, "
                "which are not a licensed or contractually supported market-data feed and may "
                "change or rate-limit. Historical correlations describe the selected period only; "
                "they do not establish company similarity or forecast future returns."
            )
        elif stock_result:
            st.info("Change the company or period and run the comparison again.")

elif page == "DCF Valuation":
    render_dcf_page(st, nodes, normalized_financials, DATA_DIR)

elif page == "Relationship Research Queue":
    if st.button("Return to Relationship Tracker", key="close_relationship_queue"):
        st.session_state["open_relationship_queue"] = False
        st.session_state["atlas_nav_group"] = "Additional Structure"
        st.session_state["atlas_navigation"] = "Relationship Tracker"
        st.rerun()
    st.markdown('<div class="atlas-kicker">Evidence triage · classification · human verification</div>', unsafe_allow_html=True)
    st.title("Relationship Research Queue")
    st.caption(
        "The verifier checks source traceability, entity resolution, predicate wording, "
        "source quality, claim status and recency. Its score is a review-priority index, "
        "not a probability. Nothing is promoted automatically."
    )
    decisions = {row.get("candidate_id"): row for row in load_csv(REVIEW_DECISIONS_FILE)}
    all_candidates = discovered_candidates + ecosystem_candidates
    pending = [
        row for row in all_candidates
        if decisions.get(row.get("candidate_id", ""), {}).get("decision")
        not in {"accepted", "rejected", "superseded"}
    ]
    evaluated = [(row, evaluate_candidate(row, nodes)) for row in pending]
    evaluated.sort(key=lambda pair: pair[1]["triage_score"], reverse=True)
    strong_count = sum(result["recommendation"] == "strong_candidate_for_human_review" for _, result in evaluated)
    lead_count = sum(result["recommendation"] == "investigative_lead" for _, result in evaluated)
    blocked_count = sum(result["recommendation"] == "blocked" for _, result in evaluated)
    review_cols = st.columns(4)
    review_cols[0].metric("Awaiting review", len(pending))
    review_cols[1].metric("Strong review candidates", strong_count)
    review_cols[2].metric("Investigative leads", lead_count)
    review_cols[3].metric("Blocked / incomplete", blocked_count)

    if not pending:
        st.info("No unreviewed relationship candidates are currently available.")
    else:
        search_term = st.text_input("Search companies or candidate IDs", key="relationship_queue_search").casefold().strip()
        type_options = ["All types"] + sorted({str(row.get("relationship_type", "unclassified")) for row in pending})
        selected_filter = st.selectbox("Filter by discovered type", type_options, key="relationship_queue_type")
        filtered = [
            (row, result) for row, result in evaluated
            if (selected_filter == "All types" or row.get("relationship_type") == selected_filter)
            and (not search_term or search_term in " ".join([
                row.get("source_name", ""), row.get("target_name", ""),
                row.get("candidate_id", ""), row.get("relationship_type", "")
            ]).casefold())
        ]
        st.subheader("Candidate triage")
        st.dataframe([{
            "Candidate": row.get("candidate_id", ""),
            "From": row.get("source_name", row.get("source_id", "")),
            "To": row.get("target_name", row.get("target_id", "")),
            "Discovered type": row.get("relationship_type", ""),
            "Suggested type": result["suggested_type"],
            "Triage index": result["triage_score"],
            "Recommendation": result["recommendation"].replace("_", " "),
        } for row, result in filtered], use_container_width=True, hide_index=True)
        if not filtered:
            st.info("No candidates match these filters.")
        else:
            options = {
                f"{row.get('source_name', row.get('source_id'))} → {row.get('target_name', row.get('target_id'))} · {row.get('relationship_type')} · {row.get('candidate_id')}": (row, result)
                for row, result in filtered
            }
            selected_label = st.selectbox("Inspect a candidate", list(options), key="relationship_review_candidate")
            candidate, verification = options[selected_label]
            st.divider()
            st.subheader(f"{candidate.get('source_name', candidate.get('source_id'))} → {candidate.get('target_name', candidate.get('target_id'))}")
            st.write(
                f"**Discovered type:** {candidate.get('relationship_type', 'Unclassified')}  "
                f"· **Suggested classification:** {verification['suggested_type']}"
            )
            st.caption(verification["classification_reason"])
            st.write(
                f"**Claim status:** {candidate.get('claim_status', 'Unknown')} "
                f"· **Extracted endpoint roles:** {relationship_direction_label(candidate)}"
            )
            st.write(candidate.get("discovery_reason", "No discovery explanation supplied."))
            if candidate.get("evidence_excerpt"):
                st.markdown("**Evidence excerpt**")
                st.write("> " + candidate["evidence_excerpt"])
            evidence_items = []
            try:
                evidence_items = json.loads(candidate.get("evidence_items") or "[]")
            except (TypeError, ValueError):
                evidence_items = []
            if not evidence_items and candidate.get("article_url"):
                evidence_items = [{
                    "url": candidate.get("article_url", ""),
                    "title": candidate.get("article_title", ""),
                    "publisher": candidate.get("source_name_publication", ""),
                    "published": candidate.get("published", ""),
                    "excerpt": candidate.get("evidence_excerpt", ""),
                }]
            for index, item in enumerate(evidence_items):
                with st.expander(f"Evidence source {index + 1} · {item.get('title') or item.get('publisher') or 'Open source'}"):
                    st.caption(f"{item.get('publisher', item.get('source_name', 'Source'))} · {item.get('published', item.get('publication_date', 'Date unavailable'))}")
                    st.write(item.get("excerpt", item.get("evidence_summary", "No excerpt recorded.")))
                    url = item.get("url", item.get("source_url", ""))
                    if url.startswith(("https://", "http://")):
                        st.markdown(f"[Open original source]({url})")
            st.markdown("**Verification checklist**")
            st.dataframe([{
                "Check": item["check"],
                "Passed": "Yes" if item["passed"] else "Review",
                "Finding": item["detail"],
            } for item in verification["checks"]], use_container_width=True, hide_index=True)
            st.metric("Evidence-completeness triage index", f"{verification['triage_score']}/100")
            st.caption(
                f"Source tier: {verification['source_tier']} · "
                f"Distinct corroborating domains: {verification['corroborating_domains']}. "
                "This index prioritizes inspection; it does not prove a relationship."
            )
            if verification["hard_failures"]:
                st.error("Acceptance is blocked: " + " ".join(verification["hard_failures"]))
            if verification["recommendation"] == "investigative_lead":
                st.info(
                    "This is a sector/subsector overlap lead. It is useful for directing research, "
                    "but it is not a direct relationship and cannot be promoted to the company graph."
                )

            source_node = node_lookup.get(candidate.get("source_id"), {})
            target_node = node_lookup.get(candidate.get("target_id"), {})
            source_type = str(source_node.get("entity_type", "")).casefold()
            target_type = str(target_node.get("entity_type", "")).casefold()
            if source_type == "company" and target_type == "company":
                classification_choices = list(CANONICAL_RELATIONSHIP_TYPES)
            else:
                classification_choices = sorted(STRUCTURAL_RELATIONSHIP_TYPES)
            suggested = verification["suggested_type"]
            current = verification["current_type"]
            default_type = suggested if suggested in classification_choices else (
                current if current in classification_choices else None
            )
            if default_type is None:
                selected_type = ""
                st.info(
                    "No supported relationship classification is established by the excerpt. "
                    "This remains a research lead until explicit relationship wording is available."
                )
            else:
                selected_type = st.selectbox(
                    "Classify relationship",
                    classification_choices,
                    index=classification_choices.index(default_type),
                    key=f"relationship_queue_classification_{candidate.get('candidate_id', 'selected')}",
                )

            if selected_type in CANONICAL_RELATIONSHIP_TYPES:
                direction_info = direction_schema(selected_type)
            elif selected_type in STRUCTURAL_RELATIONSHIP_TYPES:
                raw_direction = candidate.get("direction_semantics", "")
                if isinstance(raw_direction, str):
                    try:
                        raw_direction = json.loads(raw_direction)
                    except (TypeError, ValueError):
                        raw_direction = {}
                direction_info = dict(raw_direction) if isinstance(raw_direction, dict) else {}
                direction_info.setdefault("direction", candidate.get("direction") or "unknown")
                direction_info.setdefault("source_role", "source entity")
                direction_info.setdefault("target_role", "target entity")
            else:
                direction_info = {"direction": "unknown", "source_role": "unknown", "target_role": "unknown"}

            direction_choice = "Direction not resolved"
            if direction_info["direction"] == "directed" and selected_type in CANONICAL_RELATIONSHIP_TYPES:
                direction_choice = st.radio(
                    "Confirm endpoint direction",
                    [
                        f"{candidate.get('source_name', candidate.get('source_id'))} → {candidate.get('target_name', candidate.get('target_id'))}",
                        f"{candidate.get('target_name', candidate.get('target_id'))} → {candidate.get('source_name', candidate.get('source_id'))}",
                    ],
                    horizontal=True,
                    key=f"relationship_queue_direction_{candidate.get('candidate_id', 'selected')}",
                )
            elif direction_info["direction"] == "directed":
                direction_choice = f"{candidate.get('source_name', candidate.get('source_id'))} → {candidate.get('target_name', candidate.get('target_id'))}"
                st.caption(f"Extracted structural direction: {direction_choice} · {direction_info.get('source_role')} → {direction_info.get('target_role')}")
            elif direction_info["direction"] == "undirected":
                direction_choice = "Undirected relationship"
                st.caption("This relationship type is undirected; neither endpoint is treated as the provider or recipient.")
            else:
                st.warning("Endpoint direction is unresolved. This candidate cannot be promoted until direction is established.")

            confirmed = st.checkbox(
                "I inspected the source and confirm that it supports this relationship, classification, and endpoint direction.",
                key=f"relationship_queue_human_confirmation_{candidate.get('candidate_id', 'selected')}",
            )
            reason = st.text_area("Review note (optional)", key=f"relationship_review_note_{candidate.get('candidate_id', 'selected')}")
            candidate_for_review = dict(candidate)
            if selected_type:
                candidate_for_review["relationship_type"] = selected_type
                candidate_for_review["direction"] = direction_info["direction"]
                candidate_for_review["direction_semantics"] = direction_info
            if source_type == "company" and target_type == "company":
                candidate_for_review["relationship_scope"] = "direct"
            elif (source_type == "company") != (target_type == "company"):
                candidate_for_review["relationship_scope"] = "ecosystem_structural"
            if (
                direction_info["direction"] == "directed"
                and selected_type in CANONICAL_RELATIONSHIP_TYPES
                and direction_choice.startswith(f"{candidate.get('target_name', candidate.get('target_id'))} →")
            ):
                candidate_for_review["source_id"], candidate_for_review["target_id"] = candidate.get("target_id"), candidate.get("source_id")
                candidate_for_review["source_name"], candidate_for_review["target_name"] = candidate.get("target_name"), candidate.get("source_name")
            validation_errors = validate_candidate_for_acceptance(candidate_for_review, nodes)
            has_predicate = bool(verification["detected_predicates"])
            if not has_predicate:
                validation_errors.append("The excerpt does not contain a recognized relationship predicate; keep this as a research lead.")
            if direction_info["direction"] not in {"directed", "undirected"}:
                validation_errors.append("Endpoint direction is unresolved.")
            if not selected_type:
                validation_errors.append("No supported classification is available for this candidate.")
            if verification["recommendation"] == "investigative_lead":
                validation_errors.append("Taxonomy overlap alone cannot be promoted to a direct relationship.")
            if validation_errors:
                st.warning("This candidate cannot be accepted yet:")
                for error in dict.fromkeys(validation_errors):
                    st.write("• " + error)
            accept_col, reject_col = st.columns(2)
            with accept_col:
                if st.button(
                    "Verify and add to graph",
                    type="primary",
                    disabled=bool(validation_errors) or not confirmed,
                    key="accept_relationship_candidate",
                ):
                    try:
                        result = apply_review_decision(
                            candidate_for_review, "accepted", nodes,
                            relationships, relationship_evidence, reason=reason,
                        )
                        persist_review_decision(result, DATA_DIR)
                        st.success("Human-verified relationship and evidence saved to the canonical graph.")
                        st.rerun()
                    except Exception as error:
                        st.error(f"Could not accept candidate: {error}")
            with reject_col:
                if st.button("Reject candidate", key="reject_relationship_candidate"):
                    result = apply_review_decision(
                        candidate, "rejected", nodes,
                        relationships, relationship_evidence, reason=reason,
                    )
                    persist_review_decision(result, DATA_DIR)
                    st.success("Candidate rejection recorded. No graph edge was created.")
                    st.rerun()

elif page in {"Relationship Tracker", "Verified Relationships"}:
    st.markdown('<div class="atlas-kicker">Evidence-backed connections and research coverage</div>', unsafe_allow_html=True)
    st.title("Relationship Tracker")
    if st.button("Review pending relationship evidence", key="open_relationship_queue_from_tracker"):
        st.session_state["open_relationship_queue"] = True
        st.session_state["atlas_nav_group"] = "Additional Structure"
        st.session_state["atlas_navigation"] = "Relationship Research Queue"
        st.rerun()
    st.caption(
        "Only documented relationships with linked source evidence are shown. Lifecycle status distinguishes "
        "currently active evidence from stale, ended, disputed or unknown records. Research leads and unreviewed "
        "candidates are excluded; non-current records remain visible here for audit but are not drawn in the current graph."
    )
    verified = [
        row for row in documented_relationships
        if any(item.get("relationship_id") == row.get("relationship_id") for item in relationship_evidence)
    ]
    verified_cols = st.columns(4)
    verified_cols[0].metric("Evidence-backed relationships", len(verified))
    verified_cols[1].metric("Currently active", sum(lifecycle_status_by_id.get(row.get("relationship_id")) == "active_evidence" for row in verified))
    verified_cols[2].metric("Relationship types represented", len({row.get("relationship_type") for row in verified}))
    verified_cols[3].metric("Linked evidence records", sum(
        len([item for item in relationship_evidence if item.get("relationship_id") == row.get("relationship_id")])
        for row in verified
    ))
    if not verified:
        st.info("No currently verified relationships are available. Review and accept candidates in the Relationship Research Queue.")
    else:
        type_filter = st.selectbox(
            "Relationship type",
            ["All types"] + sorted({row.get("relationship_type", "") for row in verified}),
            key="verified_relationship_type_filter",
        )
        entity_names = {row.get("entity_id"): row.get("name", row.get("entity_id")) for row in nodes}
        filtered_verified = [
            row for row in verified
            if type_filter == "All types" or row.get("relationship_type") == type_filter
        ]
        st.dataframe([{
            "From": entity_names.get(row.get("source_id"), row.get("source_id")),
            "Relationship": row.get("relationship_type", "").replace("_", " "),
            "To": entity_names.get(row.get("target_id"), row.get("target_id")),
            "Direction": relationship_direction_label(row),
            "Evidence status": row.get("evidence_status", ""),
            "Lifecycle status": lifecycle_status_by_id.get(row.get("relationship_id"), "unknown"),
            "Last confirmed": row.get("last_confirmed", ""),
            "Sources": len([item for item in relationship_evidence if item.get("relationship_id") == row.get("relationship_id")]),
        } for row in filtered_verified], use_container_width=True, hide_index=True)
        st.subheader("Relationship evidence and explanations")
        for row in filtered_verified:
            source_name = entity_names.get(row.get("source_id"), row.get("source_id"))
            target_name = entity_names.get(row.get("target_id"), row.get("target_id"))
            linked = [item for item in relationship_evidence if item.get("relationship_id") == row.get("relationship_id")]
            with st.expander(f"{source_name} · {row.get('relationship_type', '').replace('_', ' ')} · {target_name}"):
                st.write(row.get("description", "No explanation recorded."))
                st.caption(f"{relationship_direction_label(row)} · Lifecycle: {row.get('current_validity', 'active evidence')}")
                if linked:
                    for item in linked:
                        st.markdown(f"**{item.get('source_name', 'Source')}** · {item.get('publication_date', 'Date unavailable')}")
                        st.write(item.get("evidence_summary", "No evidence excerpt stored."))
                        if item.get("source_url", "").startswith(("https://", "http://")):
                            st.markdown(f"[Open source]({item['source_url']})")
                elif row.get("source_url", "").startswith(("https://", "http://")):
                    st.markdown(f"[Open source]({row['source_url']})")

    st.divider()
    st.subheader("Research coverage")
    st.caption("Shows where relationship research has been completed, found no candidate, or remains incomplete. An empty result is not proof that no relationship exists.")
    coverage_rows = load_csv(RELATIONSHIP_COVERAGE_FILE)
    if not coverage_rows:
        st.info("No relationship coverage report has been generated yet.")
    else:
        coverage_counts = {status: sum(row.get("search_status") == status for row in coverage_rows)
                           for status in ("evidence_found", "searched_no_candidate", "search_failed", "not_searched")}
        coverage_cols = st.columns(4)
        coverage_cols[0].metric("Evidence found", coverage_counts["evidence_found"])
        coverage_cols[1].metric("Searched · no candidate", coverage_counts["searched_no_candidate"])
        coverage_cols[2].metric("Search failed", coverage_counts["search_failed"])
        coverage_cols[3].metric("Not searched", coverage_counts["not_searched"])
        coverage_company = st.selectbox("Coverage company",
            ["All companies"] + sorted({row.get("company", "") for row in coverage_rows if row.get("company")}),
            key="tracker_coverage_company")
        filtered_coverage = coverage_rows if coverage_company == "All companies" else [
            row for row in coverage_rows if row.get("company") == coverage_company]
        st.dataframe(filtered_coverage, use_container_width=True, hide_index=True)

elif page == "Ecosystem Graph":
    st.markdown('<div class="atlas-kicker">Companies, technologies and infrastructure</div>', unsafe_allow_html=True)
    st.title("Ecosystem Graph")
    st.caption("This is the structural map of the wider technology ecosystem: companies, technologies, products, industries, market drivers and events appear together when a documented relationship connects them. Unlike the Market Map, which separates company and sector views, this graph shows cross-entity structure. Only documented or verified relationships are drawn; similarity signals below remain research leads.")
    ecosystem = build_ecosystem_graph(nodes, current_verified_relationships)
    summary = graph_coverage_summary(ecosystem)
    graph_cols = st.columns(3)
    graph_cols[0].metric("Registered entities", summary["nodes"])
    graph_cols[1].metric("Evidence-backed edges", summary["edges"])
    graph_cols[2].metric("Isolated entities", len(ecosystem["isolated_entity_ids"]))
    if not ecosystem["edges"]:
        st.info("No evidence-backed multi-entity edges are currently available. This is a coverage gap, not proof that the entities have no real-world relationships.")
    else:
        positions = {}
        type_order = ["Company", "Technology", "Product", "Industry", "Market Driver", "Event"]
        for entity_type in type_order:
            group = [node for node in ecosystem["nodes"] if node.get("entity_type") == entity_type]
            for index, node in enumerate(group):
                positions[node["id"]] = (type_order.index(entity_type) * 2.4,
                    index - (len(group) - 1) / 2)
        edge_x, edge_y = [], []
        for edge in ecosystem["edges"]:
            x1, y1 = positions[edge["source_id"]]
            x2, y2 = positions[edge["target_id"]]
            edge_x.extend([x1, x2, None]); edge_y.extend([y1, y2, None])
        figure = go.Figure()
        figure.add_trace(go.Scatter(x=edge_x, y=edge_y, mode="lines",
            line={"width": 1.5}, hoverinfo="skip", name="Verified relationships"))
        for entity_type in type_order:
            group = [node for node in ecosystem["nodes"] if node.get("entity_type") == entity_type]
            if not group:
                continue
            figure.add_trace(go.Scatter(
                x=[positions[node["id"]][0] for node in group],
                y=[positions[node["id"]][1] for node in group],
                mode="markers+text", text=[node["label"] for node in group],
                textposition="top center", name=entity_type,
                customdata=[[node["id"], node.get("subsector", ""), node.get("degree", 0)] for node in group],
                hovertemplate="%{text}<br>ID: %{customdata[0]}<br>Subsector: %{customdata[1]}<br>Verified degree: %{customdata[2]}<extra></extra>",
                marker={"size": 16},
            ))
        figure.update_layout(template="plotly_dark", paper_bgcolor="rgba(0,0,0,0)",
            plot_bgcolor="rgba(7,26,34,.55)", xaxis={"visible": False}, yaxis={"visible": False},
            legend={"orientation": "h"}, margin={"l": 20, "r": 20, "t": 35, "b": 20},
            height=650, hovermode="closest")
        st.plotly_chart(figure, use_container_width=True)
        st.dataframe([{
            "From": next(node["label"] for node in ecosystem["nodes"] if node["id"] == edge["source_id"]),
            "Relationship": edge["relationship_type"],
            "To": next(node["label"] for node in ecosystem["nodes"] if node["id"] == edge["target_id"]),
            "Scope": edge["relationship_scope"], "Evidence": edge["evidence_status"],
            "Source": edge["source_url"],
        } for edge in ecosystem["edges"]], use_container_width=True, hide_index=True)
    st.caption("The graph does not manufacture product nodes. A product or technology appears as a connected node only after it is registered and an evidence-backed edge is accepted.")
    st.subheader("Structural similarity research leads")
    embeddings = build_random_walk_embeddings(nodes, current_verified_relationships)
    embedding_leads = rank_embedding_similarity(embeddings, top_n=20)
    lead_names = {node["entity_id"]: node["name"] for node in nodes}
    if embedding_leads:
        st.caption("Random-walk co-occurrence embeddings use documented/verified edges only. These scores identify structural similarity, not direct relationships.")
        st.dataframe([{
            "Company / entity A": lead_names.get(row["source_id"], row["source_id"]),
            "Company / entity B": lead_names.get(row["target_id"], row["target_id"]),
            "Cosine similarity": row["embedding_similarity"],
            "Status": "Research lead only",
        } for row in embedding_leads], use_container_width=True, hide_index=True)
    else:
        st.info("The verified graph is currently too sparse to produce positive embedding-similarity leads.")
    bipartite = analyze_company_technology_bipartite(nodes, current_verified_relationships)
    st.subheader("Company ↔ technology structure")
    st.metric("Verified company–technology links", bipartite["verified_bipartite_edge_count"])
    if bipartite["shared_technology_leads"]:
        st.dataframe([{
            "Company A": lead_names.get(row["company_a"], row["company_a"]),
            "Company B": lead_names.get(row["company_b"], row["company_b"]),
            "Shared technologies": "; ".join(lead_names.get(value, value) for value in row["shared_technology_ids"]),
            "Count": row["shared_technology_count"],
        } for row in bipartite["shared_technology_leads"]], use_container_width=True, hide_index=True)
    else:
        st.caption("No verified company-to-technology edges are recorded yet. Illustrative sector links are deliberately excluded.")

elif page == "Relationship Coverage":
    st.markdown('<div class="atlas-kicker">Where evidence exists — and where it does not</div>', unsafe_allow_html=True)
    st.title("Relationship Coverage")
    st.caption("Coverage describes what Market Atlas has searched and extracted. An empty category is not evidence that no real-world relationship exists.")
    coverage_rows = load_csv(RELATIONSHIP_COVERAGE_FILE)
    if not coverage_rows:
        st.info("No relationship coverage report has been generated yet. Run relationship discovery after company-specific research searches.")
    else:
        counts = {status: sum(row.get("search_status") == status for row in coverage_rows)
                  for status in ("evidence_found", "searched_no_candidate", "search_failed", "not_searched")}
        coverage_cols = st.columns(4)
        coverage_cols[0].metric("Categories with candidates", counts["evidence_found"])
        coverage_cols[1].metric("Searched, no candidate", counts["searched_no_candidate"])
        coverage_cols[2].metric("Search failed", counts["search_failed"])
        coverage_cols[3].metric("Not searched", counts["not_searched"])
        selected_company = st.selectbox("Company", ["All companies"] + sorted({row.get("company", "") for row in coverage_rows}), key="relationship_coverage_company")
        filtered_coverage = coverage_rows if selected_company == "All companies" else [row for row in coverage_rows if row.get("company") == selected_company]
        st.dataframe(filtered_coverage, use_container_width=True, hide_index=True)

elif page == "Relationship Evaluation":
    st.markdown('<div class="atlas-kicker">Measured algorithm performance</div>', unsafe_allow_html=True)
    st.title("Relationship Evaluation")
    st.caption("Precision, recall and F1 are calculated only against manually reviewed benchmark labels. No accuracy is claimed from the number of candidates discovered.")
    benchmark_rows = load_csv(RELATIONSHIP_BENCHMARK_FILE)
    if not benchmark_rows:
        st.info("The benchmark template is ready, but it has no reviewed examples yet. Add manually labelled positive and negative examples before interpreting performance metrics.")
        st.caption("Template: data/relationship_benchmark_template.csv. Copy reviewed rows into data/relationship_benchmark.csv.")
    else:
        metrics = evaluate_benchmark(benchmark_rows)
        st.write("One-vs-rest metrics by relationship type")
        st.dataframe([{"Relationship type": kind, **values} for kind, values in sorted(metrics.items())],
                     use_container_width=True, hide_index=True)
        st.caption("Support is the number of human-labelled examples for each type. Small samples produce unstable metrics; review false positives and false negatives before adjusting thresholds.")

elif page == "Methodology":
    render_methodology_page()

elif page == "About":
    st.markdown('<div class="atlas-kicker">Our cartography</div>', unsafe_allow_html=True)
    st.title("About Market Atlas")
    st.write(
        "Market Atlas is an independent technology ecosystem intelligence project. "
        "It organizes public information about companies, technologies, industries, "
        "infrastructure, and policy developments."
    )
    st.write(
        "The project separates collected information from interpretation. "
        "Article mentions are discovery signals, and relationships remain hypotheses "
        "until their evidence and source context are recorded."
    )
    st.write("**Current data limitations**")
    st.markdown(
        "- The current RSS source list is mostly company-controlled publishing.\\n"
        "- Article collection stores feed metadata and summaries, not full article text.\\n"
        "- Entity matching is a discovery aid, not a relevance or fact-checking system.\\n"
        "- The network distinguishes documented relationships from illustrative hypotheses. Documented edges link to their supporting sources."
    )