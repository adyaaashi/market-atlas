import unittest

from data.relationship_ontology import direction_schema, validate_endpoint_roles


class RelationshipOntologyTests(unittest.TestCase):
    def test_supply_direction_is_supplier_to_customer(self):
        schema = direction_schema("manufacturing_or_supply")
        self.assertEqual(schema["source_role"], "supplier_or_manufacturer")
        self.assertEqual(schema["target_role"], "customer_or_contracting_company")

    def test_investment_direction_is_investor_to_investee(self):
        schema = direction_schema("investment")
        self.assertTrue(validate_endpoint_roles("investment", "investor", "investee"))
        self.assertFalse(validate_endpoint_roles("investment", "investee", "investor"))

    def test_customer_deployment_direction_is_provider_to_customer(self):
        schema = direction_schema("customer_or_deployment")
        self.assertEqual(schema["source_role"], "provider_or_product_owner")
        self.assertEqual(schema["target_role"], "customer_or_deployer")
        self.assertTrue(validate_endpoint_roles("customer_or_deployment", "provider_or_product_owner", "customer_or_deployer"))

    def test_competition_is_undirected(self):
        self.assertEqual(direction_schema("competition")["direction"], "undirected")


if __name__ == "__main__":
    unittest.main()
