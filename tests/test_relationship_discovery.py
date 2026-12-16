import unittest

from data.discover_relationships import discover_from_records


ENTITIES = [
    {"entity_id": "C001", "name": "NVIDIA", "entity_type": "Company"},
    {"entity_id": "C002", "name": "Microsoft", "entity_type": "Company"},
    {"entity_id": "C010", "name": "OpenAI", "entity_type": "Company"},
    {"entity_id": "T001", "name": "Artificial intelligence", "entity_type": "Technology"},
]


def article(title, summary="", url="https://reuters.com/story", article_id="a1"):
    return {
        "article_id": article_id, "title": title, "summary": summary,
        "url": url, "published": "2026-12-10",
        "source_name": "Reuters",
    }


class RelationshipDiscoveryTests(unittest.TestCase):
    def test_explicit_partnership_is_found(self):
        rows = discover_from_records(
            ENTITIES, [article("Microsoft announced a partnership with OpenAI.")]
        )
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["relationship_type"], "strategic_partnership")
        self.assertEqual(rows[0]["relationship_scope"], "direct")
        self.assertIn("partnership", rows[0]["evidence_excerpt"].lower())

    def test_co_mention_without_relationship_is_ignored(self):
        rows = discover_from_records(
            ENTITIES, [article("Microsoft and OpenAI are major AI companies.")]
        )
        self.assertEqual(rows, [])

    def test_negated_relationship_is_ignored(self):
        rows = discover_from_records(
            ENTITIES, [article("Microsoft denied a partnership with OpenAI.")]
        )
        self.assertEqual(rows, [])

    def test_title_and_summary_are_separate_evidence_regions(self):
        rows = discover_from_records(
            ENTITIES,
            [article("Microsoft expands its cloud business.", "Microsoft partners with OpenAI.")],
        )
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["evidence_excerpt"], "Microsoft partners with OpenAI.")

    def test_multiple_articles_aggregate_into_one_candidate(self):
        rows = discover_from_records(ENTITIES, [
            article("Microsoft partners with OpenAI.", url="https://reuters.com/a", article_id="a1"),
            article("Microsoft partners with OpenAI.", url="https://apnews.com/b", article_id="a2"),
        ])
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["evidence_count"], "2")
        # Near-identical syndicated copy is not treated as independent corroboration.
        self.assertEqual(rows[0]["independent_source_count"], "1")


    def test_unrelated_negation_in_another_clause_does_not_negate_relationship(self):
        rows = discover_from_records(
            ENTITIES,
            [article("Microsoft did not change its logo, but partnered with OpenAI.")],
        )
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["claim_status"], "asserted")

    def test_negation_adjacent_to_relationship_predicate_is_respected(self):
        rows = discover_from_records(
            ENTITIES,
            [article("Microsoft did not partner with OpenAI.")],
        )
        self.assertEqual(rows, [])

    def test_uncertain_claim_is_flagged(self):
        rows = discover_from_records(
            ENTITIES, [article("Microsoft may partner with OpenAI.")]
        )
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["claim_status"], "uncertain")
        self.assertIn("uncertain", rows[0]["review_status"])


    def test_distinct_reporting_with_different_context_can_corroborate(self):
        rows = discover_from_records(self.entities, [
            {
                "article_id": "independent-1",
                "title": "Microsoft announced a multi-year partnership with OpenAI to expand AI cloud capacity.",
                "summary": "",
                "source_name": "Reuters",
                "published": "2026-12-14",
                "url": "https://reuters.com/partnership-a",
            },
            {
                "article_id": "independent-2",
                "title": "OpenAI confirmed Microsoft entered into a strategic partnership with OpenAI for training infrastructure and new deployments.",
                "summary": "",
                "source_name": "Associated Press",
                "published": "2026-12-15",
                "url": "https://apnews.com/partnership-b",
            },
        ])
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["evidence_count"], "2")
        self.assertEqual(rows[0]["independent_source_count"], "2")

if __name__ == "__main__":
    unittest.main()
