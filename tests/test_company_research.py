import unittest
from unittest.mock import Mock, patch

from data import company_research as research


class CompanyCenteredResearchTests(unittest.TestCase):
    def setUp(self):
        self.nvidia = {
            "entity_id": "C001", "name": "NVIDIA",
            "aliases": ["NVIDIA Corporation"],
        }
        self.microsoft = {
            "entity_id": "C002", "name": "Microsoft",
            "aliases": ["Microsoft Corporation"],
        }

    def test_query_is_specific_to_one_company_and_uses_aliases(self):
        query = research.build_company_query(self.nvidia)
        self.assertIn('"NVIDIA"', query)
        self.assertIn('"NVIDIA Corporation"', query)
        self.assertNotIn("Microsoft", query)

    def test_search_issues_one_company_query_and_normalizes_results(self):
        session = Mock()
        response = Mock()
        response.json.return_value = {"articles": [{
            "url": "https://example.com/nvidia-coreweave",
            "title": "NVIDIA expands cloud partnership with CoreWeave",
            "seendate": "20261215T120000Z",
            "domain": "example.com",
            "language": "English",
            "excerpt": "NVIDIA and CoreWeave expand their agreement.",
        }]}
        session.get.return_value = response
        rows = research.search_company_documents(self.nvidia, 40, session=session)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["focal_entity_id"], "C001")
        self.assertEqual(rows[0]["collection_method"], "gdelt_company_specific")
        self.assertEqual(session.get.call_args.kwargs["params"]["maxrecords"], 40)
        self.assertIn('"NVIDIA"', session.get.call_args.kwargs["params"]["query"])

    def test_hybrid_extractor_finds_supplier_relationship_in_company_corpus(self):
        intel = {"entity_id": "C009", "name": "Intel", "entity_type": "Company"}
        microsoft = {"entity_id": "C002", "name": "Microsoft", "entity_type": "Company"}
        document = {
            "document_id": "DOC1", "focal_entity_id": "C009", "focal_company": "Intel",
            "title": "Infrastructure capacity announcement",
            "summary": "",
            "full_text": "Intel will provide Xeon processor capacity to support Microsoft's infrastructure requirements.",
            "url": "https://example.com/intel-microsoft",
            "published": "2026-12-15", "source_name": "Example News",
            "collection_method": "gdelt_relationship_category",
        }
        with patch.object(research, "enrich_articles_with_full_text", side_effect=lambda docs, limit: docs):
            claims, unresolved = research.extract_company_claims(intel, [document], [intel, microsoft])
        supply = [row for row in claims if row["relationship_type"] == "manufacturing_or_supply"]
        self.assertTrue(supply)
        self.assertEqual((supply[0]["source_id"], supply[0]["target_id"]), ("C009", "C002"))
        self.assertEqual(unresolved, [])

    def test_unknown_organization_is_extracted_before_registry_resolution(self):
        document = {
            "title": "NVIDIA partners with CoreWeave to expand GPU cloud capacity.",
            "summary": "",
            "full_text": "",
            "url": "https://example.com/story",
            "published": "2026-12-15",
            "source_name": "Example",
        }
        with patch.object(research, "enrich_articles_with_full_text", side_effect=lambda docs, limit: docs):
            claims, unresolved = research.extract_company_claims(
                self.nvidia, [document], [self.nvidia, self.microsoft]
            )
        self.assertTrue(any(row["relationship_type"] == "strategic_partnership" for row in claims))
        self.assertTrue(any(row["organization_name"] == "CoreWeave" for row in unresolved))
        self.assertTrue(any(row["target_id"].startswith("UNRESOLVED:") for row in claims))

    def test_multiple_counterparties_in_one_sentence_are_preserved(self):
        document = {
            "title": "NVIDIA supplies GPUs to CoreWeave and Microsoft.",
            "summary": "",
            "full_text": "",
            "url": "https://example.com/multiple-customers",
            "published": "2026-12-15",
            "source_name": "Example",
        }
        with patch.object(research, "enrich_articles_with_full_text", side_effect=lambda docs, limit: docs):
            claims, unresolved = research.extract_company_claims(
                self.nvidia, [document], [self.nvidia, self.microsoft]
            )
        supply_claims = [row for row in claims if row["relationship_type"] == "manufacturing_or_supply"]
        counterparties = {row["target_name"] for row in supply_claims}
        self.assertIn("CoreWeave", counterparties)
        self.assertIn("Microsoft", counterparties)
        self.assertEqual(len(supply_claims), 2)

    def test_unambiguous_following_sentence_reference_resolves_to_focal_company(self):
        document = {
            "title": "NVIDIA introduced a new platform.",
            "summary": "",
            "full_text": "It partnered with CoreWeave.",
            "url": "https://example.com/coreference",
            "published": "2026-12-15",
            "source_name": "Example",
        }
        with patch.object(research, "enrich_articles_with_full_text", side_effect=lambda docs, limit: docs):
            claims, unresolved = research.extract_company_claims(
                self.nvidia, [document], [self.nvidia, self.microsoft]
            )
        self.assertTrue(any(row["relationship_type"] == "strategic_partnership" for row in claims))
        self.assertTrue(any(row["organization_name"] == "CoreWeave" for row in unresolved))

    def test_ambiguous_previous_sentence_does_not_resolve_anaphor(self):
        document = {
            "title": "NVIDIA and Microsoft announced a new platform.",
            "summary": "",
            "full_text": "It partnered with CoreWeave.",
            "url": "https://example.com/ambiguous-coreference",
            "published": "2026-12-15",
            "source_name": "Example",
        }
        with patch.object(research, "enrich_articles_with_full_text", side_effect=lambda docs, limit: docs):
            claims, unresolved = research.extract_company_claims(
                self.nvidia, [document], [self.nvidia, self.microsoft]
            )
        self.assertEqual(claims, [])
        self.assertEqual(unresolved, [])

    def test_nonfocal_co_mentions_do_not_become_company_claims(self):
        document = {
            "title": "Microsoft partners with CoreWeave.",
            "summary": "A separate unrelated item.",
            "full_text": "",
            "url": "https://example.com/unrelated",
            "published": "2026-12-15",
            "source_name": "Example",
        }
        with patch.object(research, "enrich_articles_with_full_text", side_effect=lambda docs, limit: docs):
            claims, unresolved = research.extract_company_claims(
                self.nvidia, [document], [self.nvidia, self.microsoft]
            )
        self.assertEqual(claims, [])
        self.assertEqual(unresolved, [])

    def test_negated_claim_is_not_emitted(self):
        document = {
            "title": "NVIDIA did not partner with CoreWeave.",
            "summary": "",
            "full_text": "",
            "url": "https://example.com/negated",
            "published": "2026-12-15",
            "source_name": "Example",
        }
        with patch.object(research, "enrich_articles_with_full_text", side_effect=lambda docs, limit: docs):
            claims, _ = research.extract_company_claims(
                self.nvidia, [document], [self.nvidia, self.microsoft]
            )
        self.assertEqual(claims, [])


if __name__ == "__main__":
    unittest.main()
