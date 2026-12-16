"""Formal role and direction schema for canonical relationship types."""

RELATIONSHIP_DIRECTION_SCHEMA = {
    "acquisition": {"direction": "directed", "source_role": "acquirer", "target_role": "acquired_company"},
    "strategic_partnership": {"direction": "undirected", "source_role": "partner", "target_role": "partner"},
    "investment": {"direction": "directed", "source_role": "investor", "target_role": "investee"},
    "manufacturing_or_supply": {"direction": "directed", "source_role": "supplier_or_manufacturer", "target_role": "customer_or_contracting_company"},
    "compute_or_cloud": {"direction": "directed", "source_role": "infrastructure_provider", "target_role": "customer_or_workload_owner"},
    "customer_or_deployment": {"direction": "directed", "source_role": "provider_or_product_owner", "target_role": "customer_or_deployer"},
    "technology_integration": {"direction": "undirected", "source_role": "integrating_party", "target_role": "integrated_party"},
    "research_collaboration": {"direction": "undirected", "source_role": "research_partner", "target_role": "research_partner"},
    "licensing": {"direction": "directed", "source_role": "licensor", "target_role": "licensee"},
    "competition": {"direction": "undirected", "source_role": "competitor", "target_role": "competitor"},
}


def direction_schema(relationship_type):
    """Return a copy of the formal endpoint-role schema for one relationship type."""
    schema = RELATIONSHIP_DIRECTION_SCHEMA.get(str(relationship_type or "").casefold())
    return dict(schema) if schema else {
        "direction": "unknown", "source_role": "unknown", "target_role": "unknown"
    }


def validate_endpoint_roles(relationship_type, source_role, target_role):
    """Check that supplied roles agree with the canonical relationship schema."""
    schema = direction_schema(relationship_type)
    if schema["direction"] == "undirected":
        return bool(source_role and target_role)
    return source_role == schema["source_role"] and target_role == schema["target_role"]
