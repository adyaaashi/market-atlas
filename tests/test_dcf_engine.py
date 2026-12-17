import csv
import tempfile
import unittest
from pathlib import Path

from data.dcf_engine import (
    build_financial_snapshot, build_sensitivity_table, calculate_dcf, save_model_inputs,
    save_valuation_run, validate_assumptions,
)
from data.market_data_pipeline import extract_company_facts


def fact(metric, value, unit="USD", period="annual", end="2025-12-31", fact_id=None):
    return {
        "fact_id": fact_id or f"F-{metric}", "entity_id": "C001", "company": "Example Co",
        "metric": metric, "normalized_value": str(value), "normalized_unit": unit,
        "normalized_period_end": end, "period_class": period,
        "selected_for_analysis": "true", "analysis_eligible": "true",
        "filed": "2026-02-15", "form": "10-K", "source_url": "https://www.sec.gov/Archives/example",
        "taxonomy_tag": f"Tag{metric}", "derivation_method": "reported_as_filed",
        "observation_type": "reported",
    }


def sample_facts():
    return [
        fact("revenue", 1000), fact("operating_income", 250),
        fact("net_income", 180), fact("depreciation_and_amortization", 40),
        fact("capital_expenditures", 50), fact("operating_cash_flow", 220),
        fact("cash_and_equivalents", 100, period="point_in_time"),
        fact("common_shares_outstanding", 100, unit="shares", period="point_in_time"),
        fact("short_term_debt", 10, period="point_in_time"),
        fact("long_term_debt_current", 20, period="point_in_time"),
        fact("long_term_debt_noncurrent", 70, period="point_in_time"),
        fact("diluted_shares", 100, unit="shares"),
    ]


def forecast_row(model):
    if model == "fcff_wacc":
        return {"revenue_growth": .10, "ebit_margin": .30, "tax_rate": .20,
                "da_pct_revenue": .05, "capex_pct_revenue": .06, "nwc_pct_revenue": .02}
    if model == "fcfe_cost_equity":
        return {"revenue_growth": .10, "operating_cash_flow_margin": .22,
                "capex_pct_revenue": .06, "net_borrowing_pct_revenue": .01}
    return {"revenue_growth": .10, "operating_cash_flow_margin": .22,
            "total_capex_pct_revenue": .06, "maintenance_capex_share": .60}


def assumptions(model):
    result = {"forecast_years": 5, "forecast": [forecast_row(model) for _ in range(5)],
              "terminal_growth": .03, "risk_free_rate": .04,
              "levered_beta": 1.2, "equity_risk_premium": .05}
    if model == "fcff_wacc":
        result.update({"market_price_per_share": 10, "pre_tax_cost_of_debt": .06,
                       "minority_interest": 0, "preferred_equity": 0, "other_claims": 0})
    return result


class DCFEngineTests(unittest.TestCase):
    def test_sec_extraction_preserves_audited_annual_facts_ahead_of_8k_exhibits(self):
        observations = []
        for index in range(30):
            observations.append({
                "start": f"2026-01-{(index % 27) + 1:02d}",
                "end": "2026-09-30",
                "filed": f"2026-10-{(index % 27) + 1:02d}",
                "form": "8-K",
                "fp": "Q3",
                "accn": f"0000000000-26-{index:06d}",
                "val": 999,
            })
        observations.append({
            "start": "2025-01-01", "end": "2025-12-31",
            "filed": "2026-02-05", "form": "10-K", "fp": "FY",
            "accn": "0001652044-26-000018", "val": 129039000000,
        })
        payload = {
            "cik": 1652044,
            "facts": {
                "us-gaap": {
                    "OperatingIncomeLoss": {"units": {"USD": observations}}
                }
            },
        }
        entity = {"entity_id": "C001", "name": "Alphabet Inc."}
        extracted = extract_company_facts(payload, entity, "GOOGL", "2026-12-16T00:00:00+00:00")
        self.assertEqual(len(extracted), 1)
        self.assertEqual(extracted[0]["form"], "10-K")
        self.assertEqual(extracted[0]["period_start"], "2025-01-01")
        self.assertEqual(float(extracted[0]["value"]), 129039000000)

    def setUp(self):
        self.snapshot = build_financial_snapshot(sample_facts())

    def test_legacy_normalized_rows_without_eligibility_flags_are_recovered(self):
        rows = sample_facts()
        for row in rows:
            row.pop("selected_for_analysis", None)
            row.pop("analysis_eligible", None)
            row.pop("period_class", None)
            row.pop("normalized_period_start", None)
            row.pop("normalized_period_end", None)
            row["period_end"] = "2025-12-31"
            if row["metric"] in {"revenue", "operating_income", "net_income",
                                 "operating_cash_flow", "capital_expenditures",
                                 "depreciation_and_amortization", "diluted_shares"}:
                row["period_start"] = "2025-01-01"
            else:
                row["period_start"] = ""
        snapshot = build_financial_snapshot(rows)
        self.assertIn("revenue", snapshot["metrics"])
        self.assertIn("operating_income", snapshot["metrics"])
        self.assertIn("cash_and_equivalents", snapshot["metrics"])
        self.assertIn("diluted_shares", snapshot["metrics"])

    def test_snapshot_keeps_filing_provenance_and_separates_instants(self):
        self.assertEqual(self.snapshot["base_period"], "2025-12-31")
        self.assertEqual(self.snapshot["metrics"]["revenue"]["value"], 1000)
        self.assertEqual(self.snapshot["metrics"]["cash_and_equivalents"]["value"], 100)
        self.assertEqual(self.snapshot["metrics"]["diluted_shares"]["unit"], "shares")
        self.assertEqual(self.snapshot["metrics"]["common_shares_outstanding"]["value"], 100)
        self.assertEqual(self.snapshot["metrics"]["revenue"]["fact_id"], "F-revenue")

    def test_capex_outflow_sign_is_normalized_and_original_is_retained(self):
        rows = sample_facts()
        next(row for row in rows if row["metric"] == "capital_expenditures")["normalized_value"] = "-50"
        snapshot = build_financial_snapshot(rows)
        self.assertEqual(snapshot["metrics"]["capital_expenditures"]["value"], 50)
        self.assertEqual(snapshot["metrics"]["capital_expenditures"]["reported_value"], -50)

    def test_sensitivity_center_matches_base_case(self):
        result = calculate_dcf("fcff_wacc", self.snapshot, assumptions("fcff_wacc"))
        rows = build_sensitivity_table(result)
        center = next(row for row in rows
                      if abs(row["Discount rate (%)"] / 100 - result["discount_rate"]) < 1e-12
                      and abs(row["Terminal growth (%)"] / 100 - result["terminal_growth"]) < 1e-12)
        self.assertAlmostEqual(center["Equity value (USD)"], result["equity_value"], places=6)

    def test_fcff_uses_wacc_and_bridges_enterprise_to_equity(self):
        result = calculate_dcf("fcff_wacc", self.snapshot, assumptions("fcff_wacc"))
        self.assertEqual(result["status"], "calculated")
        self.assertAlmostEqual(result["forecast"][0]["fcf"], 251.0, places=6)
        self.assertAlmostEqual(result["equity_value"], result["enterprise_value"] + 100 - 100)
        self.assertAlmostEqual(result["value_per_share"], result["equity_value"] / 100)
        self.assertEqual(result["calculation_trace"][-1]["formula"],
                         "Enterprise value + cash − debt − minority interest − preferred equity − other claims")

    def test_preferred_equity_is_included_in_wacc_weights(self):
        inputs = assumptions("fcff_wacc")
        inputs["preferred_equity"] = 100
        inputs["preferred_cost"] = .08
        result = calculate_dcf("fcff_wacc", self.snapshot, inputs)
        self.assertEqual(result["status"], "calculated")
        details = result["discount_rate_details"]
        self.assertAlmostEqual(details["equity_weight"] + details["debt_weight"] + details["preferred_weight"], 1.0)
        self.assertAlmostEqual(details["preferred_weight"], 100 / 1200)
        self.assertAlmostEqual(result["equity_value"], result["enterprise_value"] - 100)

    def test_fcfe_is_direct_equity_cash_flow_and_does_not_double_subtract_debt(self):
        result = calculate_dcf("fcfe_cost_equity", self.snapshot, assumptions("fcfe_cost_equity"))
        self.assertEqual(result["status"], "calculated")
        self.assertIsNone(result["enterprise_value"])
        self.assertAlmostEqual(result["forecast"][0]["fcf"], 187.0, places=6)
        expected_ids = {
            self.snapshot["metrics"][key]["fact_id"]
            for key in ("revenue", "operating_cash_flow", "capital_expenditures", "diluted_shares")
        }
        self.assertEqual(set(result["source_fact_ids"]), expected_ids)

    def test_owner_earnings_uses_explicit_maintenance_capex_share(self):
        result = calculate_dcf("owner_earnings", self.snapshot, assumptions("owner_earnings"))
        self.assertEqual(result["status"], "calculated")
        self.assertAlmostEqual(result["forecast"][0]["maintenance_capex"], 39.6, places=6)
        self.assertAlmostEqual(result["forecast"][0]["fcf"], 202.4, places=6)

    def test_cfo_models_calculate_without_a_separate_da_fact(self):
        rows = [row for row in sample_facts()
                if row["metric"] != "depreciation_and_amortization"]
        snapshot = build_financial_snapshot(rows)
        for model in ("fcfe_cost_equity", "owner_earnings"):
            result = calculate_dcf(model, snapshot, assumptions(model))
            self.assertEqual(result["status"], "calculated", result.get("errors"))
        self.assertEqual(calculate_dcf("fcff_wacc", snapshot, assumptions("fcff_wacc"))["status"], "blocked")

    def test_depreciation_only_proxy_blocks_only_fcff(self):
        rows = sample_facts()
        da = next(row for row in rows if row["metric"] == "depreciation_and_amortization")
        da["normalization_note"] = "Depreciation-only proxy; intangible amortization may be separately reported and is not included."
        snapshot = build_financial_snapshot(rows)
        self.assertEqual(calculate_dcf("fcfe_cost_equity", snapshot, assumptions("fcfe_cost_equity"))["status"], "calculated")
        self.assertEqual(calculate_dcf("owner_earnings", snapshot, assumptions("owner_earnings"))["status"], "calculated")
        fcff = calculate_dcf("fcff_wacc", snapshot, assumptions("fcff_wacc"))
        self.assertEqual(fcff["status"], "blocked")
        self.assertTrue(any("D&A is incomplete" in error for error in fcff["errors"]))

    def test_missing_inputs_block_valuation_instead_of_becoming_zero(self):
        incomplete = build_financial_snapshot([fact("revenue", 1000)])
        result = calculate_dcf("fcff_wacc", incomplete, assumptions("fcff_wacc"))
        self.assertEqual(result["status"], "blocked")
        self.assertTrue(any("operating income" in error for error in result["errors"]))

    def test_terminal_growth_must_be_below_discount_rate(self):
        invalid = assumptions("fcff_wacc")
        from data.dcf_engine import derive_discount_rate
        invalid["terminal_growth"] = derive_discount_rate("fcff_wacc", self.snapshot, invalid)["discount_rate"]
        errors = validate_assumptions("fcff_wacc", self.snapshot, invalid)
        self.assertTrue(any("lower than the discount rate" in error for error in errors))

    def test_saved_run_and_individual_assumptions_are_persistent_and_linked(self):
        result = calculate_dcf("fcff_wacc", self.snapshot, assumptions("fcff_wacc"))
        source_map = {
            "risk_free_rate": {"source_name": "Analyst assumption", "rationale": "Illustrative test input."},
            "terminal_growth": {"source_name": "Analyst assumption", "rationale": "Illustrative test input."},
        }
        with tempfile.TemporaryDirectory() as folder:
            run_path = Path(folder) / "dcf_valuation_runs.csv"
            input_path = Path(folder) / "dcf_model_inputs.csv"
            saved = save_valuation_run(run_path, "Example Co", "C001", "EXM",
                                       result, assumptions("fcff_wacc"), source_map)
            count = save_model_inputs(input_path, "Example Co", "C001", "fcff_wacc",
                                      saved["run_id"], assumptions("fcff_wacc"), source_map)
            self.assertGreater(count, 0)
            with run_path.open(newline="", encoding="utf-8") as handle:
                run_rows = list(csv.DictReader(handle))
            with input_path.open(newline="", encoding="utf-8") as handle:
                input_rows = list(csv.DictReader(handle))
            self.assertEqual(run_rows[0]["run_id"], saved["run_id"])
            self.assertTrue(any(row["parameter"] == "risk_free_rate" for row in input_rows))
            self.assertTrue(all(row["run_id"] == saved["run_id"] for row in input_rows))


if __name__ == "__main__":
    unittest.main()
