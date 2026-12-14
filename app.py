import base64
import csv
import math
from pathlib import Path

import plotly.graph_objects as go
import streamlit as st

st.set_page_config(page_title="Market Atlas", page_icon="🧭", layout="wide")

st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Cormorant+Garamond:wght@400;500;600;700&family=DM+Sans:wght@400;500;600;700&display=swap');
:root { --abyss:#071D33; --ocean:#103D50; --emerald:#087E78; --glass:#B5C9BD; --ivory:#F4F3EC; --seafoam:#83CFC1; }
html, body, [class*="css"] { font-family:'DM Sans',sans-serif; }
.stApp { background: radial-gradient(ellipse at 85% 0%, #123B4B 0%, #0A263B 34%, #071D33 75%); color:var(--ivory); }
[data-testid="stHeader"] { background:rgba(7,29,51,.82); }
[data-testid="stSidebar"] { display:none; }
.block-container { max-width:1500px; padding-top:1.5rem; padding-bottom:3rem; }
h1,h2,h3,.atlas-serif { font-family:'Cormorant Garamond',Georgia,serif !important; letter-spacing:.01em; color:#F4F3EC !important; }
h1 { font-size:clamp(2.8rem,6vw,5.2rem) !important; line-height:.95 !important; font-weight:500 !important; }
h2 { font-size:2.2rem !important; font-weight:500 !important; }
h3 { font-size:1.65rem !important; font-weight:500 !important; }
p, label, [data-testid="stCaptionContainer"] { color:#B5C9BD; }
[data-testid="stMetric"] { background:rgba(16,61,80,.52); border:1px solid rgba(131,207,193,.20); padding:14px 18px; border-radius:16px; }
[data-testid="stMetricLabel"] { color:#B5C9BD !important; }
[data-testid="stMetricValue"] { color:#F4F3EC !important; font-family:'Cormorant Garamond',Georgia,serif; }
div[data-testid="stSelectbox"] > label, div[data-testid="stTextInput"] > label { color:#DCE8E1; font-weight:600; }
div[data-baseweb="select"] > div, div[data-baseweb="input"] > div { background:#103D50; border:1px solid rgba(181,201,189,.3); border-radius:12px; color:#F4F3EC; }
.stButton button, [data-testid="stPopover"] > button, .stLinkButton a { border-radius:999px; border:1px solid rgba(131,207,193,.42); background:linear-gradient(135deg,#16495A,#0C3448); color:#F4F3EC; transition:all .2s ease; }
.stButton button:hover, [data-testid="stPopover"] > button:hover, .stLinkButton a:hover { border-color:#83CFC1; color:#fff; transform:translateY(-1px); }
[data-testid="stExpander"] { border:1px solid rgba(181,201,189,.2); border-radius:14px; background:rgba(16,61,80,.32); }
[data-testid="stExpander"] summary { color:#F4F3EC; }
hr { border-color:rgba(131,207,193,.24); }
.atlas-kicker { color:#B5C9BD; text-transform:uppercase; letter-spacing:.19em; font-size:.68rem; font-weight:700; }
.atlas-subtitle { color:#B5C9BD; font-size:1rem; max-width:680px; line-height:1.65; }
.atlas-compass { width:74px; height:74px; filter:drop-shadow(0 5px 15px rgba(0,0,0,.25)); }
.atlas-brandline { border-bottom:1px solid rgba(131,207,193,.28); padding-bottom:1.15rem; margin-bottom:1.6rem; }
.atlas-panel { background:linear-gradient(145deg,rgba(16,61,80,.75),rgba(7,29,51,.62)); border:1px solid rgba(131,207,193,.20); border-radius:18px; padding:18px 20px; }
[data-testid="stPlotlyChart"] { border:1px solid rgba(181,201,189,.16); border-radius:18px; overflow:hidden; }
</style>
""", unsafe_allow_html=True)


DATA_DIR = Path(__file__).parent / "data"
ENTITIES_FILE = DATA_DIR / "entities.csv"
RELATIONSHIPS_FILE = DATA_DIR / "relationships.csv"
NEWS_FILE = DATA_DIR / "news_inbox.csv"
SOURCES_FILE = DATA_DIR / "sources.csv"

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
        return [
            {key: (value or "").strip() for key, value in row.items()}
            for row in reader
        ]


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
positions = force_layout(nodes, valid_relationships)

# Optional data files.
articles = load_csv(NEWS_FILE)
sources = load_csv(SOURCES_FILE)


# Atlas identity and illustrated compass navigation.
# The compass is a real Streamlit button; opening it reveals the page destinations.
if "atlas_nav_open" not in st.session_state:
    st.session_state.atlas_nav_open = False
if "atlas_navigation" not in st.session_state:
    st.session_state.atlas_navigation = "Market Map"

compass_svg = """
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 240 170">
 <defs>
  <linearGradient id="shellBody" x1=".08" y1=".08" x2=".94" y2=".9">
   <stop stop-color="#FFFDF3"/><stop offset=".28" stop-color="#D9EAE0"/><stop offset=".58" stop-color="#A9D0C9"/><stop offset=".82" stop-color="#6FAAA5"/><stop offset="1" stop-color="#DCECE2"/>
  </linearGradient>
  <linearGradient id="shellLip" x1="0" y1="0" x2="1" y2="1">
   <stop stop-color="#F9FFF5"/><stop offset=".5" stop-color="#B7DDD3"/><stop offset="1" stop-color="#5F9E9B"/>
  </linearGradient>
  <radialGradient id="lagoon" cx=".38" cy=".24" r=".9">
   <stop stop-color="#79E0CC"/><stop offset=".42" stop-color="#168F88"/><stop offset="1" stop-color="#07364A"/>
  </radialGradient>
  <linearGradient id="ridge" x1="0" y1="0" x2="1" y2="0">
   <stop stop-color="#F9FFF4" stop-opacity=".9"/><stop offset=".5" stop-color="#D2EBE0" stop-opacity=".55"/><stop offset="1" stop-color="#6B9F9B" stop-opacity=".18"/>
  </linearGradient>
  <filter id="softGlow" x="-60%" y="-60%" width="220%" height="220%">
   <feGaussianBlur stdDeviation="3.2" result="blur"/><feMerge><feMergeNode in="blur"/><feMergeNode in="SourceGraphic"/></feMerge>
  </filter>
 </defs>
 <!-- softly sculpted, sideways conch -->
 <path d="M18 94 C13 78 22 57 40 46 C54 37 65 37 77 42 C89 29 99 22 108 28 C117 33 115 43 111 51 C127 41 139 38 147 46 C155 54 149 65 143 72 C166 62 183 66 190 79 C198 94 187 111 168 122 C145 137 110 143 77 136 C46 130 25 116 18 94Z"
       fill="url(#shellBody)" stroke="#E7F4EA" stroke-width="2.2" stroke-linejoin="round"/>
 <!-- raised shell ribs -->
 <g fill="none" stroke="url(#ridge)" stroke-width="3" stroke-linecap="round">
  <path d="M43 47 C31 68 31 96 48 119"/><path d="M61 41 C49 68 51 106 66 132"/>
  <path d="M80 42 C69 70 73 111 84 137"/><path d="M101 35 C91 67 96 112 103 139"/>
  <path d="M122 43 C114 70 119 111 123 136"/><path d="M145 47 C137 73 143 107 145 130"/>
  <path d="M166 68 C158 86 163 109 169 120"/>
 </g>
 <!-- curled spiral at the shell's left end -->
 <path d="M25 91 C27 69 44 55 60 60 C75 65 77 83 67 95 C58 106 42 104 39 92 C36 82 45 74 53 78"
       fill="none" stroke="#F7FFF4" stroke-width="5" stroke-linecap="round" opacity=".8"/>
 <path d="M25 91 C27 69 44 55 60 60 C75 65 77 83 67 95 C58 106 42 104 39 92"
       fill="none" stroke="#77AAA3" stroke-width="1.5" stroke-linecap="round" opacity=".7"/>
 <!-- broad opening and the little pool held inside -->
 <path d="M91 67 C111 49 145 47 171 60 C197 73 205 96 189 113 C174 130 141 133 113 119 C91 108 79 84 91 67Z"
       fill="url(#lagoon)" stroke="url(#shellLip)" stroke-width="5"/>
 <path d="M96 69 C119 55 150 57 174 70 C187 78 194 91 190 101 C169 84 145 81 123 88 C108 92 99 101 91 108 C84 94 86 79 96 69Z"
       fill="#B8F1DF" opacity=".28"/>
 <!-- ripples around the compass -->
 <g fill="none" stroke="#B8F1E5" stroke-linecap="round">
  <path d="M105 65 C126 54 155 57 176 70" stroke-width="1.8" opacity=".85"/>
  <path d="M112 119 C135 131 165 126 184 111" stroke-width="1.4" opacity=".7"/>
  <path d="M98 77 C107 71 115 68 124 68" stroke-width="1.2" opacity=".7"/>
 </g>
 <!-- eight-point compass floating in the tide pool -->
 <g transform="translate(145 91)" filter="url(#softGlow)" stroke-linejoin="round">
  <circle r="32" fill="none" stroke="#B8F1E5" stroke-width="1.2" opacity=".55"/>
  <circle r="25" fill="none" stroke="#D7F5E9" stroke-width=".8" opacity=".45"/>
  <path d="M0 -29 C5 -13 5 -7 0 0 C-5 -7 -5 -13 0 -29Z" fill="#F2FFF4" stroke="#B9E9DA" stroke-width="1.1"/>
  <path d="M0 29 C5 13 5 7 0 0 C-5 7 -5 13 0 29Z" fill="#35BBA5" stroke="#B9E9DA" stroke-width="1.1"/>
  <path d="M-29 0 C-13 -5 -7 -5 0 0 C-7 5 -13 5 -29 0Z" fill="#A8E9D9" stroke="#D7F5E9"/>
  <path d="M29 0 C13 -5 7 -5 0 0 C7 5 13 5 29 0Z" fill="#187D80" stroke="#A8E9D9"/>
  <path d="M-20 -20 L-5 -5 L0 0 L-6 -14Z M20 -20 L5 -5 L0 0 L6 -14Z M20 20 L5 5 L0 0 L6 14Z M-20 20 L-5 5 L0 0 L-6 14Z" fill="#DDF8EC" opacity=".86"/>
  <circle r="8.5" fill="#075D59" stroke="#D0F3E5" stroke-width="2"/><circle r="3" fill="#F1FFF4"/>
 </g>
 <!-- tiny water glints -->
 <circle cx="184" cy="58" r="2.5" fill="#E8FFF4"/><circle cx="202" cy="86" r="1.7" fill="#C8F4E6"/>
 <path d="M178 48 Q184 42 190 48" fill="none" stroke="#D9F7EA" stroke-width="1.3" stroke-linecap="round" opacity=".8"/>
</svg>""" 
compass_data = base64.b64encode(compass_svg.encode("utf-8")).decode("ascii")
compass_rotation = "rotate(45deg)" if st.session_state.atlas_nav_open else "rotate(0deg)"
st.markdown(f"""
<style>
.st-key-atlas_nav_toggle button {{
  width:174px !important; height:132px !important; min-height:132px !important;
  padding:0 !important; border:0 !important; border-radius:22px !important;
  background-color:transparent !important;
  background-image:url("data:image/svg+xml;base64,{compass_data}") !important;
  background-position:center !important; background-repeat:no-repeat !important;
  background-size:100% 100% !important; box-shadow:none !important;
  color:transparent !important; font-size:0 !important;
  transform:{compass_rotation}; transition:transform .7s cubic-bezier(.2,.8,.2,1) !important;
}}
.st-key-atlas_nav_toggle button:hover {{
  border:0 !important; box-shadow:0 0 22px rgba(131,207,193,.18) !important;
  filter:brightness(1.12); transform:{'rotate(7deg) scale(1.035)' if st.session_state.atlas_nav_open else 'rotate(-2deg) scale(1.035)'};
}}
.atlas-nav-unfold {{ animation:atlasUnfold .42s cubic-bezier(.2,.8,.2,1) both; }}
@keyframes atlasUnfold {{
  from {{opacity:0; transform:translateY(-8px) scale(.96);}}
  to {{opacity:1; transform:translateY(0) scale(1);}}
}}
.st-key-atlas_navigation {{ animation:atlasUnfold .42s cubic-bezier(.2,.8,.2,1) both; }}
.st-key-atlas_navigation [role="radiogroup"] {{ gap:.55rem; }}
.st-key-atlas_navigation label {{
  border:1px solid rgba(131,207,193,.24); border-radius:999px;
  padding:.45rem .9rem; background:rgba(16,61,80,.48);
}}
.st-key-atlas_navigation label:hover {{ border-color:#83CFC1; }}
</style>
""", unsafe_allow_html=True)

brand_col, title_col = st.columns([1.45, 7.55], vertical_alignment="center")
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
        ["Market Map", "Entity Directory", "News Monitor", "About"],
        horizontal=True,
        key="atlas_navigation",
        label_visibility="collapsed",
    )

page = st.session_state.atlas_navigation

metric_cols = st.columns(3)
for column, label, value in zip(
    metric_cols,
    ["ENTITIES MAPPED", "RECORDED CONNECTIONS", "ARTICLES COLLECTED"],
    [len(nodes), len(valid_relationships), len(articles)],
):
    with column:
        st.metric(label, value)
if invalid_relationships:
    st.warning(f"{len(invalid_relationships)} relationships have invalid entity IDs.")
st.divider()

if page == "Market Map":
    st.markdown('<div class="atlas-kicker">Navigate the network</div>', unsafe_allow_html=True)
    st.title("The Market Map")
    st.markdown('<div class="atlas-subtitle">Explore how companies, technologies, industries, and market drivers connect across the global technology ecosystem.</div>', unsafe_allow_html=True)

    filter_col, search_col, status_col = st.columns([1, 1.5, 1])
    with filter_col:
        entity_types = ["All types"] + sorted({n["entity_type"] for n in nodes})
        selected_type = st.selectbox("Entity type", entity_types)
    with search_col:
        search = st.text_input(
            "Find an entity",
            placeholder="Search NVIDIA, GPUs, data centers...",
        )
    with status_col:
        statuses = ["All statuses"] + sorted({
            r.get("evidence_status", "Unspecified") for r in valid_relationships
        })
        selected_status = st.selectbox("Evidence status", statuses)

    base_nodes = [
        node for node in nodes
        if (selected_type == "All types" or node["entity_type"] == selected_type)
        and (
            not search
            or search.casefold() in node["name"].casefold()
            or search.casefold() in node["description"].casefold()
            or search.casefold() in node.get("subsector", "").casefold()
        )
    ]

    # When searching, retain one-hop neighbors so the matching entity's context remains visible.
    if search and base_nodes:
        base_ids = {node["entity_id"] for node in base_nodes}
        neighbor_ids = set(base_ids)
        for relationship in valid_relationships:
            if relationship["source_id"] in base_ids:
                neighbor_ids.add(relationship["target_id"])
            if relationship["target_id"] in base_ids:
                neighbor_ids.add(relationship["source_id"])
        visible_nodes = [n for n in nodes if n["entity_id"] in neighbor_ids]
    else:
        visible_nodes = base_nodes

    visible_ids = {node["entity_id"] for node in visible_nodes}
    visible_relationships = [
        r for r in valid_relationships
        if r["source_id"] in visible_ids
        and r["target_id"] in visible_ids
        and (
            selected_status == "All statuses"
            or r.get("evidence_status", "Unspecified") == selected_status
        )
    ]

    st.caption(
        f"Showing {len(visible_nodes)} entities and "
        f"{len(visible_relationships)} relationships."
    )

    fig = go.Figure()
    for relationship in visible_relationships:
        source = node_lookup[relationship["source_id"]]
        target = node_lookup[relationship["target_id"]]
        x1, y1 = positions[source["entity_id"]]
        x2, y2 = positions[target["entity_id"]]
        status = relationship.get("evidence_status", "Unspecified")
        line_color = (
            "#D6A84F"
            if status.casefold() in {"verified", "documented"}
            else "#718096"
        )
        fig.add_trace(go.Scatter(
            x=[x1, x2],
            y=[y1, y2],
            mode="lines",
            line={"color": line_color, "width": 1.7},
            text=[
                f"{relationship['relationship_type']} · {status}",
                relationship.get("description", ""),
            ],
            hovertemplate="<b>%{text[0]}</b><br>%{text[1]}<extra></extra>",
            showlegend=False,
        ))

    node_x, node_y, node_text, node_customdata, node_colors = [], [], [], [], []
    for node in visible_nodes:
        x, y = positions[node["entity_id"]]
        node_x.append(x)
        node_y.append(y)
        node_text.append(node["name"])
        node_customdata.append([
            node["entity_id"],
            node["entity_type"],
            safe_text(node.get("subsector", "")),
            safe_text(node.get("description", "")),
        ])
        node_colors.append(COLORS.get(node["entity_type"], "#A0AEC0"))

    fig.add_trace(go.Scatter(
        x=node_x,
        y=node_y,
        mode="markers+text",
        text=node_text,
        textposition="bottom center",
        textfont={"size": 10, "color": "#F4F3EC"},
        customdata=node_customdata,
        marker={
            "size": 20,
            "color": node_colors,
            "line": {"width": 1.4, "color": "#E7EDF4"},
        },
        hovertemplate=(
            "<b>%{text}</b><br>"
            "Type: %{customdata[1]}<br>"
            "Subsector: %{customdata[2]}<br>"
            "%{customdata[3]}<extra></extra>"
        ),
        showlegend=False,
    ))

    fig.update_layout(
        template="plotly_dark",
        height=720,
        margin={"l": 25, "r": 25, "t": 20, "b": 25},
        xaxis={"visible": False, "fixedrange": False},
        yaxis={"visible": False, "fixedrange": False},
        plot_bgcolor="#071D33",
        paper_bgcolor="#071D33",
        dragmode="pan",
        hoverlabel={"bgcolor": "#103D50", "font": {"color": "#F4F3EC"}},
    )

    st.subheader("The connected world")
    st.caption(
        "Drag to pan, scroll to zoom, and click a node to inspect its recorded connections. "
        "A relationship's presence in this map does not by itself establish that it is verified."
    )
    event = st.plotly_chart(
        fig,
        width='stretch',
        on_select="rerun",
        selection_mode="points",
        key="market_atlas_network",
    )

    selected_points = (
        event.selection.points
        if event is not None and hasattr(event, "selection")
        else []
    )
    if selected_points:
        point_index = selected_points[0].get("point_index")
        if point_index is not None and 0 <= point_index < len(visible_nodes):
            selected_node = visible_nodes[point_index]
            selected_id = selected_node["entity_id"]
            st.divider()
            st.subheader(selected_node["name"])
            detail_col, connection_col = st.columns([1, 1.5])
            with detail_col:
                st.write(f"**Type:** {selected_node['entity_type']}")
                st.write(f"**Subsector:** {safe_text(selected_node.get('subsector', ''))}")
                st.write(f"**Entity ID:** {selected_id}")
                st.write(safe_text(selected_node.get("description", "")))
            with connection_col:
                st.write("**Recorded connections**")
                connected = [
                    r for r in valid_relationships
                    if r["source_id"] == selected_id or r["target_id"] == selected_id
                ]
                if not connected:
                    st.info("No relationships are recorded for this entity yet.")
                for relationship in connected:
                    other_id = (
                        relationship["target_id"]
                        if relationship["source_id"] == selected_id
                        else relationship["source_id"]
                    )
                    other = node_lookup[other_id]
                    st.markdown(
                        f"**{other['name']}** · {relationship['relationship_type']} "
                        f"· {relationship.get('evidence_status', 'Unspecified')}"
                    )
                    st.caption(relationship.get("description", ""))

    st.divider()
    st.caption(
        "Evidence note: current relationship records are illustrative. "
        "Treat them as hypotheses until supported by traceable sources."
    )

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
    type_filter = st.selectbox(
        "Entity type",
        ["All types"] + sorted({node["entity_type"] for node in nodes}),
        key="directory_type",
    )
    filtered = [
        node for node in nodes
        if (type_filter == "All types" or node["entity_type"] == type_filter)
        and (
            not query
            or query.casefold() in node["name"].casefold()
            or query.casefold() in node.get("description", "").casefold()
            or query.casefold() in node.get("subsector", "").casefold()
        )
    ]
    for node in sorted(filtered, key=lambda item: (item["entity_type"], item["name"])):
        with st.expander(f"{node['name']} · {node['entity_type']}"):
            st.write(node.get("description", ""))
            st.caption(
                f"ID: {node['entity_id']} · "
                f"Subsector: {safe_text(node.get('subsector', ''))}"
            )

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
        "- Existing network relationships are illustrative and are not independently verified."
    )
