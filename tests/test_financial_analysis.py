import unittest
from data.financial_analysis import build_financial_profile

def fact(metric,value,end,period="quarter",selected="true",eligible="true",unit="USD"):
    return {"metric":metric,"normalized_value":str(value),"normalized_period_end":end,
            "period_class":period,"selected_for_analysis":selected,
            "analysis_eligible":eligible,"normalized_unit":unit}

class FinancialAnalysisTests(unittest.TestCase):
    def test_computes_comparable_growth_and_margins(self):
        rows=[
            fact("revenue",80,"2025-09-30"),fact("revenue",90,"2026-06-30"),fact("revenue",100,"2026-09-30"),
            fact("operating_income",16,"2025-09-30"),fact("operating_income",18,"2026-06-30"),fact("operating_income",20,"2026-09-30"),
            fact("net_income",15,"2026-09-30"),fact("research_and_development",10,"2026-09-30"),
            fact("cash_and_equivalents",100,"2026-09-30","point_in_time"),fact("total_assets",500,"2026-09-30","point_in_time"),
        ]
        result=build_financial_profile(rows)
        self.assertEqual(result["period_end"],"2026-09-30")
        self.assertAlmostEqual(result["growth"]["revenue"]["qoq"],11.111,places=2)
        self.assertAlmostEqual(result["growth"]["revenue"]["yoy"],25.0,places=2)
        self.assertAlmostEqual(result["ratios"]["operating_margin"],20.0,places=2)
        self.assertAlmostEqual(result["ratios"]["net_margin"],15.0,places=2)
        self.assertAlmostEqual(result["ratios"]["research_and_development_intensity"],10.0,places=2)
        self.assertAlmostEqual(result["ratios"]["cash_to_assets"],20.0,places=2)

    def test_annual_fallback_and_growth_work_without_quarter_data(self):
        result=build_financial_profile([
            fact("revenue",100,"2024-12-31","annual"),
            fact("revenue",120,"2025-12-31","annual"),
        ])
        self.assertEqual(result["period_class"],"annual")
        self.assertAlmostEqual(result["growth"]["revenue"]["yoy"],20.0,places=2)

    def test_excludes_ytd_instant_unselected_and_non_usd_values(self):
        rows=[
            fact("revenue",100,"2026-09-30","ytd"),
            fact("revenue",200,"2026-09-30","instant"),
            fact("revenue",300,"2026-09-30","quarter",selected="false"),
            fact("revenue",400,"2026-09-30","quarter",unit="EUR"),
        ]
        result=build_financial_profile(rows)
        self.assertEqual(result["metrics"],{})

    def test_missing_denominator_does_not_create_margin(self):
        result=build_financial_profile([fact("operating_income",10,"2026-09-30")])
        self.assertIsNone(result["ratios"]["operating_margin"])

if __name__=="__main__": unittest.main()
