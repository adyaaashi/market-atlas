
import streamlit as st
import plotly.graph_objects as go
import csv
import math
from pathlib import Path

st.set_page_config(
    page_title="Market Atlas",
    page_icon="🌐",
    layout="wide"
)

# ==========================================
# MARKET ATLAS — DATABASE CONNECTION
# ==========================================

DATA_DIR = Path(__file__).parent / "data"

ENTITIES_FILE = DATA_DIR / "entities.csv"
RELATIONSHIPS_FILE = DATA_DIR / "relationships.csv"


def load_csv(file_path):
    """Read a CSV file and return its rows as dictionaries."""
    with open(file_path, "r", encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file, skipinitialspace=True)
        return [
            {key: value.strip() for key, value in row.items()}
            for row in reader
        ]


if not ENTITIES_FILE.exists() or not RELATIONSHIPS_FILE.exists():
    st.error("Database files are missing. Check your data folder.")
    st.stop()

try:
    nodes = load_csv(ENTITIES_FILE)
    relationships = load_csv(RELATIONSHIPS_FILE)
except Exception as error:
    st.error(f"Could not load the database: {error}")
    st.stop()

node_lookup = {node["entity_id"]: node for node in nodes}

# Check that every relationship points to existing entities.

invalid_relationships = [
    relationship
    for relationship in relationships
    if relationship["source_id"] not in node_lookup
    or relationship["target_id"] not in node_lookup
]

if invalid_relationships:
    st.warning(
        f"{len(invalid_relationships)} relationships reference "
        "entities that do not exist in the database."
    )

relationships = [
    relationship
    for relationship in relationships
    if relationship["source_id"] in node_lookup
    and relationship["target_id"] in node_lookup
]

# ==========================================
# VISUAL SETTINGS
# ==========================================

colors = {
    "Company": "#48BB78",
    "Industry": "#4299E1",
    "Technology": "#B794F4",
    "Market Driver": "#E6A23C",
    "Event": "#ED8936"
}

category_order = [
    "Event",
    "Industry",
    "Technology",
    "Company",
    "Market Driver"
]

cluster_centers = {
    "Event": (-4, 2),
    "Industry": (-3, -1),
    "Technology": (0, 2),
    "Company": (3, 0),
    "Market Driver": (2, -3)
}

# Give each entity a position within its category cluster.

groups = {}

for node in nodes:
    groups.setdefault(node["entity_type"], []).append(node)

for category, group in groups.items():
    center_x, center_y = cluster_centers.get(category, (0, 0))

    for index, node in enumerate(group):
        angle = 2 * math.pi * index / max(len(group), 1)
        radius = 1.15 if len(group) > 1 else 0

        node["x"] = center_x + radius * math.cos(angle)
        node["y"] = center_y + radius * math.sin(angle)

# ==========================================
# SIDEBAR
# ==========================================

st.sidebar.title("🌐 Market Atlas")
st.sidebar.caption("Technology & AI Intelligence Network")

page = st.sidebar.radio(
    "Navigate",
    ["Market Map", "Company Explorer", "About"]
)

st.sidebar.divider()
st.sidebar.caption(f"{len(nodes)} entities in database")
st.sidebar.caption(f"{len(relationships)} relationships in database")

# ==========================================
# MARKET MAP
# ==========================================

if page == "Market Map":

    st.title("Market Atlas")
    st.caption(
        "Explore the connections between technology, "
        "AI, companies, industries, and market drivers."
    )

    col1, col2 = st.columns([2, 1])

    with col1:
        search = st.text_input(
            "Find an entity",
            placeholder="Search NVIDIA, GPUs, AI..."
        )

    with col2:
        categories = ["All Categories"] + sorted(
            set(node["entity_type"] for node in nodes)
        )

        category = st.selectbox(
            "Filter network",
            categories
        )

    visible_nodes = [
        node for node in nodes
        if (
            category == "All Categories"
            or node["entity_type"] == category
        )
        and (
            search.lower() in node["name"].lower()
            or search.lower() in node["description"].lower()
        )
    ]

    visible_ids = {node["entity_id"] for node in visible_nodes}

    visible_relationships = [
        relationship for relationship in relationships
        if (
            relationship["source_id"] in visible_ids
            and relationship["target_id"] in visible_ids
        )
    ]

    fig = go.Figure()

    # Draw relationships.

    for relationship in visible_relationships:

        source = node_lookup[relationship["source_id"]]
        target = node_lookup[relationship["target_id"]]

        fig.add_trace(go.Scatter(
            x=[source["x"], target["x"]],
            y=[source["y"], target["y"]],
            mode="lines",
            line=dict(
                color="rgba(150,170,190,0.45)",
                width=2
            ),
            text=[
                relationship["relationship_type"],
                relationship["description"]
            ],
            hovertemplate=(
                "<b>%{text[0]}</b><br>"
                "%{text[1]}<extra></extra>"
            ),
            showlegend=False
        ))

    # Draw entities.

    fig.add_trace(go.Scatter(
        x=[node["x"] for node in visible_nodes],
        y=[node["y"] for node in visible_nodes],
        mode="markers+text",
        text=[node["name"] for node in visible_nodes],
        textposition="bottom center",
        textfont=dict(size=10, color="white"),
        customdata=[
            [
                node["entity_id"],
                node["entity_type"],
                node["description"]
            ]
            for node in visible_nodes
        ],
        marker=dict(
            size=23,
            color=[
                colors.get(node["entity_type"], "#A0AEC0")
                for node in visible_nodes
            ],
            line=dict(width=2, color="white")
        ),
        hovertemplate=(
            "<b>%{text}</b><br>"
            "Category: %{customdata[1]}<br>"
            "%{customdata[2]}"
            "<extra></extra>"
        ),
        showlegend=False
    ))

    fig.update_layout(
        template="plotly_dark",
        height=750,
        margin=dict(l=30, r=30, t=30, b=30),
        xaxis=dict(visible=False),
        yaxis=dict(visible=False),
        plot_bgcolor="#101820",
        paper_bgcolor="#101820",
        dragmode="pan",
        showlegend=False
    )

    st.subheader("Interactive Relationship Network")

    st.caption(
        "Hover over entities and relationships for details. "
        "Select an entity to inspect its connections."
    )

    event = st.plotly_chart(
        fig,
        use_container_width=True,
        on_select="rerun",
        selection_mode="points"
    )

    # Display selected entity.

    selected_points = event.selection.points

    if selected_points:

        point_index = selected_points[0]["point_index"]
        selected_node = visible_nodes[point_index]

        st.divider()
        st.subheader(selected_node["name"])

        st.write("**Category:**", selected_node["entity_type"])
        st.write("**Description:**", selected_node["description"])
        st.write("**Entity ID:**", selected_node["entity_id"])

        connected_relationships = [
            relationship
            for relationship in relationships
            if (
                relationship["source_id"] == selected_node["entity_id"]
                or relationship["target_id"] == selected_node["entity_id"]
            )
        ]

        st.write("**Connected entities:**")

        if connected_relationships:
            for relationship in connected_relationships:

                is_source = (
                    relationship["source_id"] == selected_node["entity_id"]
                )

                other_id = (
                    relationship["target_id"]
                    if is_source
                    else relationship["source_id"]
                )

                other_node = node_lookup[other_id]

                st.write(
                    f"- **{other_node['name']}** — "
                    f"{relationship['relationship_type']}"
                )
                st.caption(relationship["description"])
        else:
            st.info("No recorded connections yet.")

    else:
        st.info("Select an entity in the network to inspect its connections.")

    st.caption(
        "Initial relationships are illustrative and require "
        "independent evidence before being treated as verified."
    )

# ==========================================
# COMPANY EXPLORER
# ==========================================

elif page == "Company Explorer":

    st.title("Company Explorer")
    st.caption("Technology and AI companies in the database.")

    companies = [
        node for node in nodes
        if node["entity_type"] == "Company"
    ]

    for company in companies:
        st.write(f"**{company['name']}**")
        st.caption(company["description"])
        st.divider()

# ==========================================
# ABOUT
# ==========================================

elif page == "About":

    st.title("About Market Atlas")

    st.write(
        "Market Atlas is an independent technology and AI "
        "intelligence platform mapping relationships between "
        "companies, industries, technologies, events, and "
        "financial market drivers."
    )

    st.write(
        "Its goal is to organize information, identify "
        "documented relationships, and eventually develop "
        "evidence-based analytical insights."
    )
