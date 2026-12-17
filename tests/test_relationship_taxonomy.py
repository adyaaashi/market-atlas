import csv
import unittest
from pathlib import Path

from data.relationship_taxonomy import (
    CANONICAL_RELATIONSHIP_TYPES,
    audit_relationship_types,
    normalize_relationship_record,
    normalize_relationship_type,
)


class RelationshipTaxonomyTests(unittest.TestCase):
    def test_committed_legacy_labels_map_to_canonical_types(self):
        cases = {
            "compute_partnership": "compute_or_cloud",
            "manufacturing_partner": "manufacturing_or_supply",
            "co_develops_memory": "strategic_partnership",
            "cloud_partnership": "compute_or_cloud",
            "joint_research": "research_collaboration",
            "license": "licensing",
        }
        for legacy, canonical in cases.items():
            with self.subTest(legacy=legacy):
                self.assertEqual(normalize_relationship_type(legacy), canonical)

    def test_canonical_types_are_idempotent(self):
        for kind in CANONICAL_RELATIONSHIP_TYPES:
            with self.subTest(kind=kind):
                self.assertEqual(normalize_relationship_type(kind), kind)

    def test_structural_graph_types_remain_separate(self):
        self.assertEqual(normalize_relationship_type("operates_in"), "operates_in")
        self.assertEqual(normalize_relationship_type("belongs_to"), "belongs_to")

    def test_unknown_types_are_not_guessed(self):
        self.assertEqual(normalize_relationship_type("market_overlap"), "market_overlap")
        self.assertEqual(normalize_relationship_type("mystery_link"), "mystery_link")

    def test_record_normalization_preserves_original_label(self):
        row = {"relationship_id": "R1", "relationship_type": "compute_partnership"}
        normalized = normalize_relationship_record(row)
        self.assertEqual(normalized["relationship_type"], "compute_or_cloud")
        self.assertEqual(normalized["relationship_type_original"], "compute_partnership")
        self.assertEqual(row["relationship_type"], "compute_partnership")

    def test_audit_reports_each_type_family_separately(self):
        report = audit_relationship_types([
            {"relationship_type": "compute_partnership"},
            {"relationship_type": "compute_or_cloud"},
            {"relationship_type": "operates_in"},
            {"relationship_type": "market_overlap"},
        ])
        self.assertEqual(report["canonical_counts"]["compute_or_cloud"], 2)
        self.assertEqual(report["structural_type_counts"], {"operates_in": 1})
        self.assertEqual(report["legacy_alias_counts"], {"compute_partnership": 1})
        self.assertEqual(report["investigative_lead_counts"], {"market_overlap": 1})
        self.assertEqual(report["unknown_type_counts"], {})
        self.assertEqual(report["total"], 4)

    def test_committed_relationship_registry_uses_canonical_direct_types(self):
        path = Path(__file__).resolve().parents[1] / "data" / "relationships.csv"
        with path.open("r", encoding="utf-8", newline="") as handle:
            rows = list(csv.DictReader(handle))
        report = audit_relationship_types(rows)
        self.assertEqual(report["legacy_alias_counts"], {})
        self.assertEqual(report["unknown_type_counts"], {})
        self.assertEqual(report["canonical_counts"]["strategic_partnership"], 2)
        self.assertEqual(report["canonical_counts"]["manufacturing_or_supply"], 1)
        self.assertEqual(report["canonical_counts"]["compute_or_cloud"], 1)
        self.assertEqual(report["canonical_counts"]["competition"], 3)


if __name__ == "__main__":
    unittest.main()
