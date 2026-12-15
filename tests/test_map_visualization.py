from data.map_visualization import company_positions, relationship_color, sector_positions


def test_sector_positions_group_companies_and_are_deterministic():
    nodes = [
        {"entity_id": "a", "name": "Alpha", "entity_type": "Company"},
        {"entity_id": "b", "name": "Beta", "entity_type": "Company"},
        {"entity_id": "c", "name": "Gamma", "entity_type": "Company"},
    ]
    subsectors = [
        {"sector": "Compute", "company_ids": "a;b"},
        {"sector": "Semiconductors", "company_ids": "c"},
    ]
    positions, memberships = sector_positions(nodes, subsectors)
    assert set(positions) == {"a", "b", "c"}
    assert memberships == {"a": "Compute", "b": "Compute", "c": "Semiconductors"}
    assert positions == sector_positions(nodes, subsectors)[0]
    assert positions["a"] != positions["b"]


def test_sector_positions_put_unmapped_companies_in_unclassified():
    nodes = [{"entity_id": "a", "name": "Alpha", "entity_type": "Company"}]
    positions, memberships = sector_positions(nodes, [])
    assert "a" in positions
    assert memberships == {}


def test_company_positions_center_focal_and_include_direct_neighbors_only():
    nodes = [
        {"entity_id": "a", "name": "Alpha", "entity_type": "Company"},
        {"entity_id": "b", "name": "Beta", "entity_type": "Company"},
        {"entity_id": "c", "name": "Gamma", "entity_type": "Company"},
    ]
    relationships = [{"source_id": "a", "target_id": "b"}]
    candidates = [{"source_id": "c", "target_id": "a"}]
    positions, neighbors = company_positions("a", nodes, relationships, candidates)
    assert positions["a"] == (0.0, 0.0)
    assert neighbors == {"b", "c"}
    assert set(positions) == {"a", "b", "c"}


def test_company_positions_unknown_focal_returns_empty():
    positions, neighbors = company_positions("missing", [], [])
    assert positions == {}
    assert neighbors == set()


def test_relationship_colors_distinguish_types_and_uncertain_evidence():
    assert relationship_color("investment", "documented") != relationship_color("competition", "documented")
    assert relationship_color("investment", "disputed") == "#87949A"
