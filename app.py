import base64
import csv
import math
import sys
from pathlib import Path

import plotly.graph_objects as go
import streamlit as st

st.set_page_config(page_title="Market Atlas", page_icon="🧭", layout="wide")

st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Cormorant+Garamond:wght@400;500;600;700&family=DM+Sans:wght@400;500;600;700&display=swap');
:root {
  --abyss:#061725; --deep:#082235; --ocean:#10384A; --kelp:#789B8A;
  --seafoam:#A4D5C8; --glass:#B8D0C8; --pearl:#E8F0EB; --ivory:#F3F3ED;
  --lilac:#B9B0D2; --rose:#CDAEBB;
}
html, body, [class*="css"] { font-family:'DM Sans',sans-serif; }
.stApp {
  background:
    radial-gradient(ellipse at 8% 18%, rgba(77,133,133,.15), transparent 34%),
    radial-gradient(ellipse at 88% 4%, rgba(94,128,145,.20), transparent 31%),
    radial-gradient(ellipse at 72% 82%, rgba(91,121,112,.10), transparent 36%),
    linear-gradient(155deg,#0A293A 0%,#071E30 44%,#051522 100%);
  color:var(--ivory);
}
[data-testid="stHeader"] { background:rgba(5,21,34,.76); }
[data-testid="stSidebar"] { display:none; }
.block-container { max-width:1500px; padding-top:1.5rem; padding-bottom:3rem; }
h1,h2,h3,.atlas-serif {
  font-family:'Cormorant Garamond',Georgia,serif !important;
  letter-spacing:.012em; color:var(--pearl) !important;
}
h1 { font-size:clamp(2.8rem,6vw,5.2rem) !important; line-height:.95 !important; font-weight:500 !important; }
h2 { font-size:2.2rem !important; font-weight:500 !important; }
h3 { font-size:1.65rem !important; font-weight:500 !important; }
p, label, [data-testid="stCaptionContainer"] { color:#B8CBC8; }
[data-testid="stMetric"] {
  background:linear-gradient(145deg,rgba(24,66,77,.62),rgba(8,34,51,.68));
  border:1px solid rgba(164,213,200,.19); padding:14px 18px; border-radius:16px;
  box-shadow:inset 0 1px 0 rgba(232,240,235,.035);
}
[data-testid="stMetricLabel"] { color:#A9C5BE !important; letter-spacing:.08em; }
[data-testid="stMetricValue"] { color:#F3F3ED !important; font-family:'Cormorant Garamond',Georgia,serif; }
div[data-testid="stSelectbox"] > label, div[data-testid="stTextInput"] > label { color:#DCE8E1; font-weight:600; }
div[data-baseweb="select"] > div, div[data-baseweb="input"] > div {
  background:rgba(14,52,68,.88); border:1px solid rgba(164,213,200,.24);
  border-radius:12px; color:#F3F3ED;
}
.stButton button, [data-testid="stPopover"] > button, .stLinkButton a {
  border-radius:999px; border:1px solid rgba(164,213,200,.34);
  background:linear-gradient(135deg,rgba(27,76,85,.96),rgba(10,43,59,.98));
  color:#F3F3ED; transition:all .22s ease;
}
.stButton button:hover, [data-testid="stPopover"] > button:hover, .stLinkButton a:hover {
  border-color:#A4D5C8; color:#fff; transform:translateY(-1px);
  box-shadow:0 0 20px rgba(132,195,181,.13);
}
[data-testid="stExpander"] {
  border:1px solid rgba(164,213,200,.17); border-radius:14px;
  background:linear-gradient(145deg,rgba(18,57,70,.54),rgba(7,29,44,.42));
}
[data-testid="stExpander"] summary { color:#F3F3ED; }
hr { border-color:rgba(164,213,200,.19); }
.atlas-kicker { color:#A4C8BD; text-transform:uppercase; letter-spacing:.19em; font-size:.68rem; font-weight:700; }
.atlas-subtitle { color:#B8CBC8; font-size:1rem; max-width:680px; line-height:1.65; }
.atlas-compass { width:74px; height:74px; filter:drop-shadow(0 5px 18px rgba(88,163,151,.20)); }
.atlas-brandline { border-bottom:1px solid rgba(164,213,200,.22); padding-bottom:1.15rem; margin-bottom:1.6rem; }
.atlas-panel {
  background:linear-gradient(145deg,rgba(22,66,77,.68),rgba(6,27,42,.70));
  border:1px solid rgba(164,213,200,.19); border-radius:18px; padding:18px 20px;
  box-shadow:inset 0 1px 0 rgba(232,240,235,.035);
}
[data-testid="stPlotlyChart"] {
  border:1px solid rgba(164,213,200,.18); border-radius:18px; overflow:hidden;
  box-shadow:0 14px 42px rgba(0,0,0,.12);
}
::selection { background:rgba(164,213,200,.30); color:#fff; }
</style>
""", unsafe_allow_html=True)


DATA_DIR = Path(__file__).parent / "data"
ENTITIES_FILE = DATA_DIR / "entities.csv"
RELATIONSHIPS_FILE = DATA_DIR / "relationships.csv"
NEWS_FILE = DATA_DIR / "news_inbox.csv"
SOURCES_FILE = DATA_DIR / "sources.csv"
EVIDENCE_FILE = DATA_DIR / "relationship_evidence.csv"
CANDIDATES_FILE = DATA_DIR / "relationship_candidates.csv"
sys.path.insert(0, str(DATA_DIR))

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
            edges.append((index[source], index[target]))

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

        for source, target in edges:
            dx = positions[target][0] - positions[source][0]
            dy = positions[target][1] - positions[source][1]
            distance = max(math.sqrt(dx * dx + dy * dy), 0.01)
            force = 0.035 * (distance - 2.0)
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


try:
    nodes = load_csv(ENTITIES_FILE)
    relationships = load_csv(RELATIONSHIPS_FILE)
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
positions = force_layout(nodes, valid_relationships)

# Optional data files.
articles = load_csv(NEWS_FILE)
sources = load_csv(SOURCES_FILE)
relationship_evidence = load_csv(EVIDENCE_FILE)
try:
    from discover_relationships import discover_relationships
    discovered_candidates = discover_relationships()
except Exception as discovery_error:
    discovered_candidates = load_csv(CANDIDATES_FILE)
    st.warning(f"Relationship discovery is temporarily unavailable: {discovery_error}")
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


try:
    intelligence = load_article_intelligence(intelligence_fingerprint())
except Exception as intelligence_error:
    intelligence = {"findings": [], "topics": [], "entity_topics": [], "summary": {}}
    st.warning(f"Article intelligence is temporarily unavailable: {intelligence_error}")

findings_by_entity = {}
for finding in intelligence.get("findings", []):
    findings_by_entity.setdefault(finding.get("entity_id", ""), []).append(finding)

entity_topic_rows = intelligence.get("entity_topics", [])


evidence_by_relationship = {}
for item in relationship_evidence:
    evidence_by_relationship.setdefault(item.get("relationship_id", ""), []).append(item)


# Atlas identity and illustrated compass navigation.
# The compass is a real Streamlit button; opening it reveals the page destinations.
if "atlas_nav_open" not in st.session_state:
    st.session_state.atlas_nav_open = False
if "atlas_navigation" not in st.session_state:
    st.session_state.atlas_navigation = "Market Map"

compass_svg = """
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 120 120">
  <circle cx="60" cy="60" r="51" fill="#0B2B3D" stroke="#83CFC1" stroke-width="1.1" opacity=".98"/>
  <circle cx="60" cy="60" r="44" fill="none" stroke="#B5C9BD" stroke-width=".65" opacity=".42"/>
  <circle cx="60" cy="60" r="35" fill="none" stroke="#83CFC1" stroke-width=".55" opacity=".5"/>
  <g stroke-linejoin="round" stroke-linecap="round">
    <path d="M60 17 C64 31 67 44 60 60 C53 44 56 31 60 17Z" fill="#D8E9D9" stroke="#83CFC1" stroke-width="1"/>
    <path d="M60 103 C56 89 53 76 60 60 C67 76 64 89 60 103Z" fill="#087E78" stroke="#83CFC1" stroke-width="1"/>
    <path d="M17 60 C31 56 44 53 60 60 C44 67 31 64 17 60Z" fill="#16495A" stroke="#B5C9BD" stroke-width=".8"/>
    <path d="M103 60 C89 64 76 67 60 60 C76 53 89 56 103 60Z" fill="#16495A" stroke="#B5C9BD" stroke-width=".8"/>
    <path d="M31 31 L53 53 L60 60 L53 47Z" fill="#83CFC1" opacity=".8"/>
    <path d="M89 31 L67 53 L60 60 L67 47Z" fill="#83CFC1" opacity=".8"/>
    <path d="M89 89 L67 67 L60 60 L67 73Z" fill="#83CFC1" opacity=".8"/>
    <path d="M31 89 L53 67 L60 60 L53 73Z" fill="#83CFC1" opacity=".8"/>
  </g>
  <circle cx="60" cy="60" r="10.5" fill="#087E78" stroke="#B9D9C9" stroke-width="1.4"/>
  <circle cx="60" cy="60" r="5.2" fill="#0B2B3D" stroke="#B5C9BD" stroke-width=".7"/>
  <circle cx="60" cy="60" r="2.1" fill="#F4F3EC"/>
  <path d="M60 7 L62 11 L60 14 L58 11Z" fill="#83CFC1"/>
</svg>"""
compass_data = base64.b64encode(compass_svg.encode("utf-8")).decode("ascii")
compass_rotation = "rotate(45deg)" if st.session_state.atlas_nav_open else "rotate(0deg)"
st.markdown(f"""
<style>
.st-key-atlas_nav_toggle button {{
  width:88px !important; height:88px !important; min-height:88px !important;
  padding:0 !important; border:0 !important; border-radius:50% !important;
  background-color:transparent !important;
  background-image:url("data:image/svg+xml;base64,{compass_data}") !important;
  background-position:center !important; background-repeat:no-repeat !important;
  background-size:contain !important; box-shadow:none !important;
  color:transparent !important; font-size:0 !important;
  transform:{compass_rotation}; transition:transform .7s cubic-bezier(.2,.8,.2,1) !important;
}}
.st-key-atlas_nav_toggle button:hover {{
  border:0 !important; box-shadow:0 0 22px rgba(132,195,181,.13) !important;
  filter:brightness(1.12); transform:{'rotate(58deg) scale(1.035)' if st.session_state.atlas_nav_open else 'rotate(10deg) scale(1.035)'};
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
      <div style="font-family:'Cormorant Garamond',Georgia,serif;font-size:clamp(3rem,7vw,5.8rem);line-height:.92;color:#F4F3EC;letter-spacing:.015em;">MARKET ATLAS</div>
      <div class="atlas-subtitle" style="margin-top:10px;">Mapping the forces shaping the global technology economy.</div>
    </div>
    """, unsafe_allow_html=True)

if st.session_state.atlas_nav_open:
    st.radio(
        "Navigate the atlas",
        ["Market Map", "Entity Directory", "News Monitor", "Source Intelligence", "Trend Explorer", "About"],
        horizontal=True,
        key="atlas_navigation",
        label_visibility="collapsed",
    )

page = st.session_state.atlas_navigation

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
    st.markdown('<div class="atlas-kicker">Explore the ecosystem by subsector</div>', unsafe_allow_html=True)
    st.title("The Market Map")
    st.markdown('<div class="atlas-subtitle">Start with the structure of the technology economy, then drill into specialized subsectors and the companies operating within them.</div>', unsafe_allow_html=True)

    taxonomy_path = DATA_DIR / "subsectors.csv"
    taxonomy = load_csv(taxonomy_path)
    if not taxonomy:
        st.warning("The subsector taxonomy is empty. Check data/subsectors.csv.")
        st.stop()

    sector_names = sorted({row["sector"] for row in taxonomy})
    view_mode = st.radio("Explore level", ["Ecosystem overview", "Company connections", "Subsector detail"], horizontal=True, key="map_explore_level")
    if view_mode == "Ecosystem overview":
        st.caption("Each node represents a specialized subsector, grouped by its parent sector. Company counts reflect the current curated registry, not the total market.")
        sector_colors = {
            "Semiconductors": "#8ABBC5", "AI and Computing": "#82BDAA",
            "Telecommunications and Networks": "#A4D5C8", "Software and Security": "#A8C4D0",
            "Robotics and Industrial Technology": "#A9B8A5", "Energy and Power": "#91B9B0",
            "Consumer Technology": "#C7B8D5", "Aerospace and Space": "#B3B7D0",
        }
        fig = go.Figure()
        sector_positions = {}
        for index, sector in enumerate(sector_names):
            angle = (2 * math.pi * index / max(len(sector_names), 1)) - math.pi / 2
            sector_positions[sector] = (4.0 * math.cos(angle), 4.0 * math.sin(angle))
        for sector in sector_names:
            sx, sy = sector_positions[sector]
            members = [row for row in taxonomy if row["sector"] == sector]
            for index, row in enumerate(members):
                spread = (index - (len(members) - 1) / 2) * 0.48
                x, y = sx + spread * -sy / 4.0, sy + spread * sx / 4.0
                row["_x"], row["_y"] = x, y
                fig.add_trace(go.Scatter(
                    x=[sx, x], y=[sy, y], mode="lines",
                    line={"color": "rgba(164,213,200,.25)", "width": 1.2},
                    hoverinfo="skip", showlegend=False,
                ))
            fig.add_trace(go.Scatter(
                x=[sx], y=[sy], mode="markers+text", text=[sector],
                textposition="top center", textfont={"size": 12, "color": "#F4F3EC"},
                marker={"size": 30, "color": sector_colors.get(sector, "#83CFC1"), "symbol": "hexagon"},
                hovertemplate="<b>%{text}</b><extra>Sector</extra>", showlegend=False,
            ))
        subsector_x, subsector_y, subsector_labels, subsector_meta, subsector_sizes = [], [], [], [], []
        for row in taxonomy:
            company_ids = [value for value in row.get("company_ids", "").split(";") if value]
            subsector_x.append(row["_x"]); subsector_y.append(row["_y"])
            subsector_labels.append(row["subsector"])
            subsector_meta.append([row["subsector_id"], row["sector"], len(company_ids)])
            subsector_sizes.append(15 + min(len(company_ids), 8) * 2)
        fig.add_trace(go.Scatter(
            x=subsector_x, y=subsector_y, mode="markers+text",
            text=subsector_labels, textposition="bottom center",
            textfont={"size": 9, "color": "#F4F3EC"},
            customdata=subsector_meta,
            marker={"size": subsector_sizes, "color": "#9CCFC0", "line": {"width": 1, "color": "#DDEBE4"}},
            hovertemplate="<b>%{text}</b><br>Sector: %{customdata[1]}<br>Registered companies: %{customdata[2]}<extra>Subsector</extra>",
            showlegend=False,
        ))
        fig.update_layout(
            template="plotly_dark", height=760, margin={"l": 25, "r": 25, "t": 35, "b": 25},
            xaxis={"visible": False}, yaxis={"visible": False},
            plot_bgcolor="#071D33", paper_bgcolor="#071D33",
            hoverlabel={"bgcolor": "#123B4A", "font": {"color": "#F4F3EC"}},
        )
        st.plotly_chart(fig, width="stretch", config={"displayModeBar": True})
        st.subheader("Browse subsectors")
        sector_filter = st.selectbox("Sector", ["All sectors"] + sector_names, key="overview_sector_filter")
        visible_taxonomy = [row for row in taxonomy if sector_filter == "All sectors" or row["sector"] == sector_filter]
        columns = st.columns(2)
        for index, row in enumerate(visible_taxonomy):
            company_ids = [value for value in row.get("company_ids", "").split(";") if value]
            company_names = [node_lookup[cid]["name"] for cid in company_ids if cid in node_lookup]
            with columns[index % 2]:
                with st.container(border=True):
                    st.markdown(f"**{row['subsector']}**")
                    st.caption(row["sector"])
                    st.write(row["description"])
                    st.caption(f"{len(company_names)} companies currently registered")
                    if company_names:
                        st.write(", ".join(company_names))
                    else:
                        st.caption("Coverage area established; company registry still needs to be populated.")
    elif view_mode == "Company connections":
        company_nodes = [node for node in nodes if node.get("entity_type") == "Company"]
        company_lookup = {node["entity_id"]: node for node in company_nodes}
        confirmed_connections = [
            relationship for relationship in documented_relationships
            if relationship.get("source_id") in company_lookup
            and relationship.get("target_id") in company_lookup
            and relationship.get("source_id") != relationship.get("target_id")
        ]

        st.caption("A network of company-to-company relationships with recorded evidence. Only relationships marked Documented or Verified appear as solid connections; illustrative taxonomy links are intentionally excluded.")
        if not confirmed_connections:
            st.info("No documented company-to-company relationships are available yet.")
        else:
            network_positions = force_layout(company_nodes, confirmed_connections)
            network = go.Figure()
            edge_x, edge_y = [], []
            for relationship in confirmed_connections:
                x0, y0 = network_positions[relationship["source_id"]]
                x1, y1 = network_positions[relationship["target_id"]]
                edge_x.extend([x0, x1, None])
                edge_y.extend([y0, y1, None])
            network.add_trace(go.Scatter(
                x=edge_x, y=edge_y, mode="lines",
                line={"width": 2.2, "color": "rgba(164,213,200,.72)"},
                hoverinfo="skip", showlegend=False,
            ))
            connected_ids = {
                entity_id
                for relationship in confirmed_connections
                for entity_id in (relationship["source_id"], relationship["target_id"])
            }
            visible_ids = sorted(connected_ids, key=lambda item: company_lookup[item]["name"])
            network.add_trace(go.Scatter(
                x=[network_positions[item][0] for item in visible_ids],
                y=[network_positions[item][1] for item in visible_ids],
                mode="markers+text",
                text=[company_lookup[item]["name"] for item in visible_ids],
                textposition="top center",
                textfont={"size": 12, "color": "#F4F3EC"},
                customdata=[company_lookup[item].get("description", "") for item in visible_ids],
                marker={"size": 25, "color": "#A4D5C8", "line": {"width": 1.5, "color": "#E8F0EB"}},
                hovertemplate="<b>%{text}</b><br>%{customdata}<extra>Company</extra>",
                showlegend=False,
            ))
            network.update_layout(
                template="plotly_dark", height=620,
                margin={"l": 25, "r": 25, "t": 35, "b": 25},
                xaxis={"visible": False}, yaxis={"visible": False},
                plot_bgcolor="#071D33", paper_bgcolor="#071D33",
                hoverlabel={"bgcolor": "#123B4A", "font": {"color": "#F4F3EC"}},
            )
            st.plotly_chart(network, width="stretch", config={"displayModeBar": True})

            st.subheader("Explore a connection")
            st.caption("Select a company pair to read the relationship explanation and open its supporting source.")
            connection_options = {}
            for relationship in confirmed_connections:
                source_name = company_lookup[relationship["source_id"]]["name"]
                target_name = company_lookup[relationship["target_id"]]["name"]
                label = f"{source_name} ↔ {target_name} · {relationship.get('relationship_type', 'Relationship')}"
                connection_options[label] = relationship
            selected_label = st.selectbox(
                "Company relationship", list(connection_options),
                key="market_map_selected_connection",
            )
            selected_connection = connection_options[selected_label]
            st.markdown(f"### {selected_label}")
            st.write(selected_connection.get("description", "No explanation has been recorded."))
            st.caption(f"Evidence status: {selected_connection.get('evidence_status', 'Unspecified')}")
            linked_evidence = evidence_by_relationship.get(selected_connection["relationship_id"], [])
            if linked_evidence:
                for evidence in linked_evidence:
                    st.write(evidence.get("evidence_summary", ""))
                    if evidence.get("source_url", "").startswith(("https://", "http://")):
                        st.markdown(f"[{evidence.get('source_title', 'Open source')}]({evidence['source_url']})")
                    st.caption(f"{evidence.get('source_name', 'Source')} · {evidence.get('publication_date', 'Date unavailable')}")
            else:
                st.caption("No linked source record is available for this relationship.")

            st.divider()
            st.subheader("Unverified discovery leads")
            st.caption("Automatically surfaced research leads are kept separate from documented connections.")
            candidate_company_pairs = [
                candidate for candidate in discovered_candidates
                if candidate.get("source_id") in company_lookup
                and candidate.get("target_id") in company_lookup
                and candidate.get("review_status") != "Rejected"
            ]
            if candidate_company_pairs:
                for candidate in candidate_company_pairs[:12]:
                    source_name = candidate.get("source_name") or company_lookup[candidate["source_id"]]["name"]
                    target_name = candidate.get("target_name") or company_lookup[candidate["target_id"]]["name"]
                    with st.expander(f"{source_name} ↔ {target_name} · {candidate.get('relationship_type', 'Potential relationship')}"):
                        st.write(candidate.get("discovery_reason", ""))
                        st.caption("Unverified lead — review the source before treating this as a business relationship.")
                        if candidate.get("article_url", "").startswith(("https://", "http://")):
                            st.markdown(f"[Read source article]({candidate['article_url']})")
            else:
                st.caption("No company-to-company discovery leads are waiting for review.")
    else:
        chosen_subsector = st.selectbox(
            "Choose a subsector", [row["subsector"] for row in taxonomy],
            key="map_subsector_detail",
        )
        selected_taxonomy = next(row for row in taxonomy if row["subsector"] == chosen_subsector)
        company_ids = [value for value in selected_taxonomy.get("company_ids", "").split(";") if value]
        companies = [node_lookup[cid] for cid in company_ids if cid in node_lookup]
        st.markdown(f"### {chosen_subsector}")
        st.caption(selected_taxonomy["sector"])
        st.write(selected_taxonomy["description"])
        st.caption(f"{len(companies)} companies currently registered in this subsector.")
        if companies:
            company_cols = st.columns(3)
            for index, company in enumerate(companies):
                with company_cols[index % 3]:
                    with st.container(border=True):
                        st.markdown(f"**{company['name']}**")
                        st.caption(company.get("description", ""))
                        st.caption(f"Entity ID: {company['entity_id']}")
        else:
            st.info("This subsector is defined, but its company registry has not been populated yet.")
        st.divider()
        st.subheader("Relationships involving these companies")
        company_set = set(company_ids)
        related = [
            relationship for relationship in valid_relationships
            if relationship["source_id"] in company_set and relationship["target_id"] in company_set
        ]
        if not related:
            st.info("No direct company-to-company relationships are currently recorded within this subsector.")
        for relationship in related:
            left = node_lookup[relationship["source_id"]]["name"]
            right = node_lookup[relationship["target_id"]]["name"]
            evidence_items = evidence_by_relationship.get(relationship["relationship_id"], [])
            with st.expander(f"{left} ↔ {right} · {relationship['relationship_type']}"):
                st.write(relationship.get("description", "No explanation has been recorded."))
                st.caption(f"Evidence status: {relationship.get('evidence_status', 'Unspecified')}")
                if evidence_items:
                    for evidence in evidence_items:
                        st.write(evidence.get("evidence_summary", ""))
                        if evidence.get("source_url", "").startswith(("https://", "http://")):
                            st.markdown(f"[{evidence.get('source_title', 'Open source')}]({evidence['source_url']})")
                        st.caption(f"{evidence.get('source_name', 'Source')} · {evidence.get('publication_date', 'Date unavailable')}")
                else:
                    st.caption("No linked source record is available for this relationship.")
        st.divider()
        st.subheader("Potential relationships to review")
        candidates_here = [
            candidate for candidate in discovered_candidates
            if candidate.get("source_id") in company_set and candidate.get("target_id") in company_set
            and candidate.get("review_status") != "Rejected"
        ]
        if not candidates_here:
            st.caption("No candidate relationships currently match this subsector.")
        for candidate in candidates_here[:25]:
            with st.expander(f"{candidate.get('source_name')} ↔ {candidate.get('target_name')} · {candidate.get('relationship_type')} · {round(float(candidate.get('confidence', 0) or 0)*100)}% signal"):
                st.write(candidate.get("discovery_reason", ""))
                st.caption("Automatically discovered lead — not a verified relationship.")
                if candidate.get("article_url", "").startswith(("https://", "http://")):
                    st.markdown(f"[Read source article]({candidate['article_url']})")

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
                    for evidence in evidence_items:
                        st.write(evidence.get("evidence_summary", "Evidence summary not provided."))
                        source_title = evidence.get("source_title", "Open source")
                        source_url = evidence.get("source_url", "")
                        if source_url.startswith(("https://", "http://")):
                            st.markdown(f"[{source_title}]({source_url})")
                        st.caption(f"{evidence.get('source_name', 'Source')} · {evidence.get('publication_date', 'Date unavailable')}")
                else:
                    st.caption("No linked source record is available for this relationship.")
                    st.caption(f"{evidence.get('source_name', 'Source')} · {evidence.get('publication_date', 'Date unavailable')} · {evidence.get('evidence_type', 'Source')}")

elif page == "News Monitor":
    st.markdown('<div class="atlas-kicker">Signals from the world</div>', unsafe_allow_html=True)
    st.title("News Monitor")
    st.caption(
        "Collected RSS metadata. A collected article is not automatically relevant, "
        "independently verified, or an endorsement of its claims."
    )
    if not articles:
        st.info("No articles have been collected yet. Run data/collect_news.py to populate this page.")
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
                    f"{safe_text(article.get('published', ''), 'Publication date unavailable')}"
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
                    f"{state} · {source.get('source_type', 'Unclassified')}"
                )


elif page == "Source Intelligence":
    st.markdown('<div class="atlas-kicker">What the sources are telling us</div>', unsafe_allow_html=True)
    st.title("Source Intelligence")
    st.caption("Company-organized findings extracted from collected article titles and RSS summaries. Every finding links back to its originating article; extracted mentions are not independently verified facts.")

    company_nodes = sorted(
        [node for node in nodes if node.get("entity_type") == "Company"],
        key=lambda item: item.get("name", "")
    )
    source_companies = ["All companies"] + [node["name"] for node in company_nodes]
    selected_company = st.selectbox("Company", source_companies, key="source_intel_company")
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
