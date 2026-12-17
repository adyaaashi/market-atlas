import unittest

from data.relationship_science import (
    binary_classification_metrics,
    build_subsector_index,
    competition_scope_decision,
    discover_co_mention_leads,
    per_type_classification_metrics,
)


class RelationshipScienceTests(unittest.TestCase):
    def test_competition_requires_shared_curated_market_scope(self):
        index = build_subsector_index([
            {"subsector_id": "AEROSPACE", "company_ids": "BOEING;SPACEX"},
            {"subsector_id": "AUTOMOTIVE", "company_ids": "TESLA"},
        ])
        allowed, reason = competition_scope_decision("BOEING", "TESLA", "Boeing competes with Tesla.", index)
        self.assertFalse(allowed)
        self.assertIn("without_shared_market_scope", reason)

    def test_competition_accepts_shared_subsector(self):
        index = build_subsector_index([
            {"subsector_id": "AEROSPACE", "company_ids": "BOEING;SPACEX"},
        ])
        allowed, reason = competition_scope_decision("BOEING", "SPACEX", "Boeing competes with SpaceX.", index)
        self.assertTrue(allowed)
        self.assertIn("AEROSPACE", reason)

    def test_repeated_comentions_are_research_leads_not_relationships(self):
        entities = [
            {"entity_id": "C035", "name": "Sony Group", "entity_type": "Company"},
            {"entity_id": "C034", "name": "Apple", "entity_type": "Company"},
        ]
        articles = [
            {"article_id": "a1", "title": "Sony Group and Apple",
             "summary": "Sony Group and Apple were discussed.", "url": "https://one.example/a1"},
            {"article_id": "a2", "title": "Sony Group and Apple",
             "summary": "Sony Group and Apple appeared at the event.", "url": "https://two.example/a2"},
        ]
        leads = discover_co_mention_leads(entities, articles)
        self.assertEqual(len(leads), 1)
        self.assertEqual(leads[0]["source_id"], "C034")
        self.assertEqual(leads[0]["target_id"], "C035")
        self.assertEqual(leads[0]["relationship_type"], "")
        self.assertEqual(leads[0]["relationship_scope"], "investigative_lead_only")

    def test_precision_recall_f1_and_confusion_counts(self):
        metrics = binary_classification_metrics([1, 1, 0, 0], [1, 0, 1, 0])
        self.assertEqual(metrics["true_positive"], 1)
        self.assertEqual(metrics["false_positive"], 1)
        self.assertEqual(metrics["false_negative"], 1)
        self.assertEqual(metrics["true_negative"], 1)
        self.assertEqual(metrics["precision"], 0.5)
        self.assertEqual(metrics["recall"], 0.5)
        self.assertEqual(metrics["f1"], 0.5)

    def test_per_type_metrics_are_one_vs_rest(self):
        metrics = per_type_classification_metrics(
            ["competition", "investment", "competition"],
            ["competition", "competition", "investment"],
        )
        self.assertEqual(metrics["competition"]["true_positive"], 1)
        self.assertEqual(metrics["competition"]["false_positive"], 1)
        self.assertEqual(metrics["competition"]["false_negative"], 1)


if __name__ == "__main__":
    unittest.main()
