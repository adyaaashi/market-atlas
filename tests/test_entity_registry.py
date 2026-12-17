import unittest

from data.entity_registry import alias_collisions, fuzzy_entity_suggestions, normalize_entity_name, resolve_entity_name


class EntityRegistryTests(unittest.TestCase):
    def setUp(self):
        self.entities = [
            {"entity_id": "C009", "name": "Intel", "entity_type": "Company"},
            {"entity_id": "C002", "name": "Microsoft", "entity_type": "Company"},
            {"entity_id": "C035", "name": "Sony Group", "entity_type": "Company"},
        ]
        self.aliases = [
            {"entity_id": "C009", "alias": "Intel Corporation"},
            {"entity_id": "C035", "alias": "Sony"},
        ]

    def test_normalization_removes_legal_suffix_and_punctuation(self):
        self.assertEqual(normalize_entity_name("Intel Corporation, Inc."), "intel")

    def test_exact_alias_resolution(self):
        result = resolve_entity_name("INTEL CORPORATION", self.entities, self.aliases)
        self.assertEqual(result["status"], "matched")
        self.assertEqual(result["entity_id"], "C009")

    def test_collision_is_ambiguous_not_auto_resolved(self):
        aliases = self.aliases + [{"entity_id": "C002", "alias": "Intel Corporation"}]
        result = resolve_entity_name("Intel Corporation", self.entities, aliases)
        self.assertEqual(result["status"], "ambiguous")
        self.assertEqual(len(result["entity_ids"]), 2)
        self.assertTrue(alias_collisions(self.entities, aliases))

    def test_fuzzy_match_is_suggestion_only(self):
        rows = fuzzy_entity_suggestions("Intell", self.entities, self.aliases)
        self.assertEqual(rows[0]["entity_id"], "C009")
        self.assertEqual(rows[0]["resolution_status"], "suggestion_only")


if __name__ == "__main__":
    unittest.main()
