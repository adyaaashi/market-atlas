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
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 340 210">
 <defs>
  <linearGradient id="shell" x1="0" y1="0" x2=".9" y2="1">
   <stop stop-color="#FFFDF2"/><stop offset=".22" stop-color="#E9E8D9"/>
   <stop offset=".48" stop-color="#C7DCD2"/><stop offset=".72" stop-color="#8FBAB1"/>
   <stop offset="1" stop-color="#547F7F"/>
  </linearGradient>
  <linearGradient id="lip" x1=".1" y1="0" x2=".9" y2="1">
   <stop stop-color="#FFFDF3"/><stop offset=".38" stop-color="#E0E9DD"/>
   <stop offset=".72" stop-color="#A8CBC0"/><stop offset="1" stop-color="#668F8C"/>
  </linearGradient>
  <linearGradient id="inner" x1="0" y1="0" x2="1" y2="1">
   <stop stop-color="#F4F0E2"/><stop offset=".48" stop-color="#C7DCD0"/><stop offset="1" stop-color="#719F98"/>
  </linearGradient>
  <radialGradient id="pool" cx=".36" cy=".22" r=".9">
   <stop stop-color="#8DE4D2"/><stop offset=".35" stop-color="#279F98"/>
   <stop offset=".72" stop-color="#08716F"/><stop offset="1" stop-color="#07364A"/>
  </radialGradient>
  <linearGradient id="rib" x1="0" y1="0" x2="1" y2="0">
   <stop stop-color="#FFFDF2" stop-opacity=".9"/><stop offset=".48" stop-color="#E6F0E5" stop-opacity=".55"/>
   <stop offset="1" stop-color="#557F7C" stop-opacity=".12"/>
  </linearGradient>
  <filter id="shadow" x="-30%" y="-40%" width="170%" height="190%">
   <feGaussianBlur in="SourceAlpha" stdDeviation="5"/><feOffset dy="5"/>
   <feComponentTransfer><feFuncA type="linear" slope=".24"/></feComponentTransfer>
   <feMerge><feMergeNode/><feMergeNode in="SourceGraphic"/></feMerge>
  </filter>
  <filter id="glow" x="-60%" y="-60%" width="220%" height="220%">
   <feGaussianBlur stdDeviation="3" result="b"/><feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge>
  </filter>
 </defs>
 <!-- Natural, sideways queen-conch silhouette: pointed spire at left, broad body and flared lip at right. -->
 <g filter="url(#shadow)">
  <path d="M17 111
   C27 100 39 88 53 77
   L78 53 L101 42 L119 54 L137 45 L157 60
   C181 52 209 57 231 70
   C256 83 276 101 299 111
   C315 119 322 132 315 146
   C306 164 281 178 250 183
   C207 191 156 184 113 168
   C75 154 42 137 17 111Z"
   fill="url(#shell)" stroke="#E9F0E5" stroke-width="2.1" stroke-linejoin="round"/>
  <!-- Distinct pointed shoulder spines, following the shell's natural outer ridge. -->
  <path d="M45 91 L25 71 L56 78 L53 54 L78 69 L91 38 L111 67 L132 45 L145 75
   L169 61 L177 85" fill="url(#lip)" stroke="#E5EEE2" stroke-width="2" stroke-linejoin="round"/>
  <!-- Flared aperture rim and recessed inner shell. -->
  <path d="M171 82 C203 62 246 76 280 101
   C307 121 309 145 284 163
   C255 184 211 177 179 157
   C157 143 150 105 171 82Z"
   fill="url(#lip)" stroke="#F7F5E9" stroke-width="3"/>
  <path d="M181 91 C207 76 243 86 272 107
   C294 123 296 140 278 153
   C255 169 222 164 195 148
   C174 135 164 105 181 91Z"
   fill="url(#inner)" opacity=".96"/>
  <!-- Shell growth ribs and fine natural striations. -->
  <g fill="none" stroke="url(#rib)" stroke-linecap="round">
   <path d="M43 91 C54 112 77 139 111 158" stroke-width="5"/>
   <path d="M65 75 C72 105 92 139 126 166" stroke-width="4.5"/>
   <path d="M88 60 C91 94 108 139 143 174" stroke-width="4"/>
   <path d="M111 54 C111 89 126 139 159 178" stroke-width="4"/>
   <path d="M137 58 C135 91 146 136 176 177" stroke-width="3.5"/>
   <path d="M161 69 C158 99 166 137 190 171" stroke-width="3.2"/>
   <path d="M185 76 C180 103 187 139 208 166" stroke-width="2.8"/>
   <path d="M211 81 C205 108 212 142 228 163" stroke-width="2.4"/>
   <path d="M238 91 C231 116 237 145 250 157" stroke-width="2"/>
  </g>
  <!-- The shell's curled apex and subtle spiral detail. -->
  <path d="M19 110 C32 94 47 89 58 96 C68 103 63 116 53 120
   C44 124 37 116 43 109 C47 104 53 106 54 110"
   fill="none" stroke="#F8F5E9" stroke-width="3.2" stroke-linecap="round" opacity=".8"/>
  <path d="M20 111 C33 95 47 90 58 97" fill="none" stroke="#739E97" stroke-width="1.2" opacity=".7"/>
  <!-- A contained tide pool, visually seated within the recessed aperture. -->
  <path d="M185 103 C207 88 241 96 265 113
   C284 127 283 143 265 151
   C242 163 211 151 194 137
   C181 126 177 111 185 103Z"
   fill="url(#pool)" stroke="#DDEDE1" stroke-width="1.8"/>
  <path d="M188 107 C211 93 240 101 260 116" fill="none"
   stroke="#E7FFF1" stroke-width="2" stroke-linecap="round" opacity=".55"/>
  <!-- Gentle water rings. -->
  <g fill="none" stroke="#D1F6E9" stroke-linecap="round">
   <path d="M194 112 C211 100 238 103 255 116" stroke-width="1.5" opacity=".72"/>
   <path d="M199 142 C218 156 247 157 265 143" stroke-width="1.2" opacity=".6"/>
   <path d="M190 126 C199 121 205 120 212 121" stroke-width="1" opacity=".5"/>
  </g>
  <!-- Eight-point compass rose, floating at the waterline rather than pasted onto the shell. -->
  <g transform="translate(230 126)" filter="url(#glow)" stroke-linejoin="round">
   <circle r="26" fill="none" stroke="#D9F8EA" stroke-width="1" opacity=".5"/>
   <path d="M0 -23 C4 -11 4 -5 0 0 C-4 -5 -4 -11 0 -23Z" fill="#F1FFF2" stroke="#C9F0DF" stroke-width="1"/>
   <path d="M0 23 C4 11 4 5 0 0 C-4 5 -4 11 0 23Z" fill="#36C3AC" stroke="#B9EBDD" stroke-width="1"/>
   <path d="M-23 0 C-11 -4 -5 -4 0 0 C-5 4 -11 4 -23 0Z" fill="#B8F0E1" stroke="#D9F8EA" stroke-width="1"/>
   <path d="M23 0 C11 -4 5 -4 0 0 C5 4 11 4 23 0Z" fill="#167F7D" stroke="#B9EBDD" stroke-width="1"/>
   <path d="M-16 -16 L-4 -4 L0 0 L-5 -12Z M16 -16 L4 -4 L0 0 L5 -12Z
    M16 16 L4 4 L0 0 L5 12Z M-16 16 L-4 4 L0 0 L-5 12Z"
    fill="#E5FFF0" opacity=".9"/>
   <circle r="6.5" fill="#075D59" stroke="#D8F8E9" stroke-width="1.8"/>
   <circle r="2.1" fill="#F4FFF2"/>
  </g>
  <!-- Small natural surface glints, restrained rather than decorative sparkles. -->
  <path d="M270 103 Q280 100 287 108" fill="none" stroke="#F7FFF0" stroke-width="1.4" opacity=".72"/>
  <circle cx="279" cy="151" r="1.5" fill="#DDF8EA" opacity=".8"/>
 </g>
</svg>"""
compass_data = base64.b64encode(compass_svg.encode("utf-8")).decode("ascii")
compass_rotation = "rotate(45deg)" if st.session_state.atlas_nav_open else "rotate(0deg)"
st.markdown(f"""
<style>
.st-key-atlas_nav_toggle button {{
  width:232px !important; height:158px !important; min-height:158px !important;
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
