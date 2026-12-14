import csv
import math
from pathlib import Path

import plotly.graph_objects as go
import streamlit as st

st.set_page_config(page_title="Market Atlas", page_icon="🌐", layout="wide")

DATA_DIR = Path(__file__).parent / "data"
ENTITIES_FILE = DATA_DIR / "entities.csv"
RELATIONSHIPS_FILE = DATA_DIR / "relationships.csv"
NEWS_FILE = DATA_DIR / "news_inbox.csv"
SOURCES_FILE = DATA_DIR / "sources.csv"

COLORS = {
    "Company": "#45C486",
    "Industry": "#55A6E8",
    "Technology": "#B99AF7",
    "Market Driver": "#E9AE55",
    "Event": "#EF8E65",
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

st.sidebar.title("🌐 Market Atlas")
st.sidebar.caption("Global Technology Ecosystem Intelligence")
page = st.sidebar.radio(
    "Workspace",
    ["Market Map", "Entity Directory", "News Monitor", "About"],
)
st.sidebar.divider()
st.sidebar.metric("Entities", len(nodes))
st.sidebar.metric("Recorded relationships", len(valid_relationships))
st.sidebar.metric("Collected articles", len(articles))
if invalid_relationships:
    st.sidebar.warning(f"{len(invalid_relationships)} relationships have invalid entity IDs.")

if page == "Market Map":
    st.title("Market Atlas")
    st.caption(
        "Explore how companies, technologies, industries, and market drivers "
        "connect across the global technology ecosystem."
    )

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
        textfont={"size": 10, "color": "#E7EDF4"},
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
        plot_bgcolor="#101820",
        paper_bgcolor="#101820",
        dragmode="pan",
        hoverlabel={"bgcolor": "#202B36", "font": {"color": "white"}},
    )

    st.subheader("Interactive relationship network")
    st.caption(
        "Drag to pan, scroll to zoom, and click a node to inspect its recorded connections. "
        "A relationship's presence in this map does not by itself establish that it is verified."
    )
    event = st.plotly_chart(
        fig,
        use_container_width=True,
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
