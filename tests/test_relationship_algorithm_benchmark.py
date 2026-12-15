import unittest
from data.discover_relationships import discover_from_records
from data.relationship_algorithms import RULES, RELATIONSHIP_SCORERS, score_relationship

ENTITIES=[
    {"entity_id":"C001","name":"NVIDIA","entity_type":"Company"},
    {"entity_id":"C002","name":"Microsoft","entity_type":"Company"},
    {"entity_id":"C003","name":"OpenAI","entity_type":"Company"},
    {"entity_id":"C004","name":"AMD","entity_type":"Company"},
    {"entity_id":"C006","name":"TSMC","entity_type":"Company"},
]

def discover(text):
    return discover_from_records(ENTITIES,[{
        "article_id":"benchmark","title":text,"summary":"",
        "source_name":"Benchmark source","published":"2026-12-14",
        "url":"https://example.com/benchmark"
    }])

class RelationshipAlgorithmBenchmark(unittest.TestCase):
    def test_all_ten_relationship_profiles_have_positive_fixtures(self):
        cases={
            "acquisition":"Microsoft acquired OpenAI.",
            "strategic_partnership":"Microsoft partners with OpenAI.",
            "investment":"Microsoft invests in OpenAI.",
            "manufacturing_or_supply":"NVIDIA supplies GPUs to Microsoft.",
            "compute_or_cloud":"OpenAI runs on Microsoft Azure.",
            "customer_or_deployment":"OpenAI deploys models from Microsoft.",
            "technology_integration":"NVIDIA integrates with Microsoft.",
            "research_collaboration":"NVIDIA jointly develops research with Microsoft.",
            "licensing":"NVIDIA licenses technology to Microsoft.",
            "competition":"NVIDIA competes with AMD.",
        }
        for expected,sentence in cases.items():
            with self.subTest(expected=expected):
                rows=discover(sentence)
                self.assertEqual(len(rows),1)
                self.assertEqual(rows[0]["relationship_type"],expected)

    def test_each_relationship_type_has_its_own_normalized_weight_profile(self):
        profiles=[rule[3] for rule in RULES]
        self.assertEqual(len(profiles),10)
        self.assertEqual(len(set(profiles)),10)
        for profile in profiles:
            self.assertAlmostEqual(sum(profile),1.0,places=6)

    def test_supply_and_cloud_direction_are_consistent(self):
        supply=discover("NVIDIA supplies GPUs to Microsoft.")[0]
        cloud=discover("OpenAI runs on Microsoft Azure.")[0]
        self.assertEqual((supply["source_id"],supply["target_id"]),("C001","C002"))
        self.assertEqual((cloud["source_id"],cloud["target_id"]),("C002","C003"))

    def test_symmetric_relationships_have_canonical_endpoint_order(self):
        first=discover("Microsoft partners with OpenAI.")[0]
        second=discover("OpenAI partners with Microsoft.")[0]
        self.assertEqual((first["source_id"],first["target_id"]),(second["source_id"],second["target_id"]))

    def test_competitive_mention_does_not_become_partnership(self):
        row=discover("NVIDIA competes with AMD.")[0]
        self.assertEqual(row["relationship_type"],"competition")

    def test_unrelated_company_pair_is_not_connected_by_co_mention(self):
        self.assertEqual(discover("NVIDIA and Microsoft both reported quarterly results."),[])


    def test_each_relationship_has_a_distinct_evidence_specific_scoring_algorithm(self):
        examples={
            "acquisition":"Completed acquisition deal.",
            "strategic_partnership":"A multi-year partnership.",
            "investment":"Lead investor with an equity stake.",
            "manufacturing_or_supply":"Sole supplier under a long-term supply agreement.",
            "compute_or_cloud":"Multi-year compute capacity agreement.",
            "customer_or_deployment":"Production deployment by the customer.",
            "technology_integration":"Integrated into production systems and certified.",
            "research_collaboration":"Joint research lab and co-authored work.",
            "licensing":"Exclusive license agreement with royalties.",
            "competition":"Direct competitor in a head-to-head market overlap.",
        }
        self.assertEqual(set(examples),set(RELATIONSHIP_SCORERS))
        for kind,text in examples.items():
            with self.subTest(kind=kind):
                _,components=score_relationship(kind,0,0,0,0,0,0,text)
                self.assertGreater(components["relationship_specific_adjustment"],0)

    def test_relationship_specific_algorithms_reduce_weak_or_proposed_claims(self):
        examples={
            "acquisition":"Plans to acquire the company.",
            "strategic_partnership":"The parties are exploring an MOU.",
            "investment":"The company is considering an investment.",
            "manufacturing_or_supply":"Trial production is underway.",
            "compute_or_cloud":"A pilot compute deployment.",
            "customer_or_deployment":"A customer evaluation pilot.",
            "licensing":"A non-binding licensing discussion.",
        }
        for kind,text in examples.items():
            with self.subTest(kind=kind):
                _,components=score_relationship(kind,0,0,0,0,0,0,text)
                self.assertLess(components["relationship_specific_adjustment"],0)

if __name__=="__main__": unittest.main()
