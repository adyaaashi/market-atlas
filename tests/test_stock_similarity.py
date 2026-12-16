import unittest
from unittest.mock import Mock

from data.stock_similarity import (
    PERIODS, compare_price_series, normalized_series,
    fetch_nasdaq_prices, parse_historical_payload, parse_intraday_payload,
    rank_similar_companies,
)


class NasdaqPriceParsingTests(unittest.TestCase):
    def test_parses_historical_rows_and_removes_duplicate_dates(self):
        payload = {"data": {"tradesTable": {"rows": [
            {"date": "12/15/2026", "close": "$120.50"},
            {"date": "12/14/2026", "close": "119.00"},
            {"date": "12/15/2026", "close": "121.00"},
            {"date": "12/13/2026", "close": "N/A"},
        ]}}}
        self.assertEqual(parse_historical_payload(payload), [
            ("2026-12-14", 119.0), ("2026-12-15", 121.0)
        ])

    def test_parses_common_intraday_chart_shape(self):
        payload = {"data": {"chart": [
            {"x": "2026-12-15T15:00:00Z", "y": 100.0},
            {"x": "2026-12-15T15:05:00Z", "y": 101.0},
        ]}}
        self.assertEqual(len(parse_intraday_payload(payload)), 2)

    def test_day_period_uses_nasdaq_chart_endpoint(self):
        session = Mock()
        response = Mock()
        response.raise_for_status.return_value = None
        response.json.return_value = {"data": {"chart": [
            {"x": 1797360000000, "y": 100.0},
            {"x": 1797360300000, "y": 101.0},
        ]}}
        session.get.return_value = response

        prices = fetch_nasdaq_prices("NVDA", "Day", session=session)

        self.assertEqual(len(prices), 2)
        self.assertIn("/NVDA/chart", session.get.call_args.args[0])

    def test_normalizes_price_series_to_one_hundred(self):
        self.assertEqual(normalized_series([
            ("2026-01-01", 50), ("2026-01-02", 55)
        ]), [("2026-01-01", 100.0), ("2026-01-02", 110.00000000000001)])


class StockSimilarityTests(unittest.TestCase):
    def test_identical_return_paths_score_one_hundred(self):
        target = [(f"{i:02d}", value) for i, value in enumerate(
            [100, 101, 99, 103, 102, 105, 104, 108, 107, 110, 112, 111]
        )]
        candidate = [(f"{i:02d}", value * 3) for i, value in enumerate(
            [100, 101, 99, 103, 102, 105, 104, 108, 107, 110, 112, 111]
        )]
        result = compare_price_series(target, candidate, minimum_observations=10)
        self.assertIsNotNone(result)
        self.assertAlmostEqual(result["similarity_score"], 100.0, places=6)

    def test_inverse_return_paths_are_negative_similarity(self):
        target_values = [100, 101, 99, 103, 102, 105, 104, 108, 107, 110, 112, 111]
        candidate_values = [100]
        for previous, current in zip(target_values, target_values[1:]):
            candidate_values.append(candidate_values[-1] * (1 - ((current / previous) - 1)))
        target = [(f"{i:02d}", value) for i, value in enumerate(target_values)]
        candidate = [(f"{i:02d}", value) for i, value in enumerate(candidate_values)]
        result = compare_price_series(target, candidate, minimum_observations=10)
        self.assertIsNotNone(result)
        self.assertLess(result["correlation"], -0.99)

    def test_similarity_score_penalizes_different_return_volatility(self):
        target_values = [100, 101, 99, 103, 102, 105, 104, 108, 107, 110, 112, 111]
        candidate_values = [200]
        for previous, current in zip(target_values, target_values[1:]):
            target_return = (current / previous) - 1
            candidate_values.append(candidate_values[-1] * (1 + 2 * target_return))
        target = [(f"{i:02d}", value) for i, value in enumerate(target_values)]
        candidate = [(f"{i:02d}", value) for i, value in enumerate(candidate_values)]
        result = compare_price_series(target, candidate, minimum_observations=10)
        self.assertIsNotNone(result)
        self.assertAlmostEqual(result["correlation"], 1.0, places=6)
        self.assertAlmostEqual(result["volatility_ratio"], 2.0, places=6)
        self.assertAlmostEqual(result["similarity_score"], 50.0, delta=1.0)

    def test_insufficient_overlap_is_not_ranked(self):
        target = [(f"{i:02d}", 100 + i) for i in range(8)]
        candidate = [(f"{i:02d}", 200 + i) for i in range(8)]
        self.assertIsNone(compare_price_series(target, candidate, minimum_observations=10))

    def test_ranker_excludes_target_and_orders_by_return_correlation(self):
        entities = [
            {"entity_id": "C1", "name": "Target", "entity_type": "Company"},
            {"entity_id": "C2", "name": "Close match", "entity_type": "Company"},
            {"entity_id": "C3", "name": "Opposite", "entity_type": "Company"},
        ]
        tickers = [
            {"entity_id": "C1", "ticker": "AAA", "enabled": "true"},
            {"entity_id": "C2", "ticker": "BBB", "enabled": "true"},
            {"entity_id": "C3", "ticker": "CCC", "enabled": "true"},
        ]
        base = [100, 101, 99, 103, 102, 105, 104, 108, 107, 110, 112, 111]
        opposite = [100]
        for previous, current in zip(base, base[1:]):
            opposite.append(opposite[-1] * (1 - ((current / previous) - 1)))
        data = {
            "AAA": [(f"{i:02d}", value) for i, value in enumerate(base)],
            "BBB": [(f"{i:02d}", value * 2) for i, value in enumerate(base)],
            "CCC": [(f"{i:02d}", value) for i, value in enumerate(opposite)],
        }

        def loader(symbol, period, session=None, today=None):
            return data[symbol]

        result = rank_similar_companies("C1", entities, tickers, "Month", price_loader=loader)
        self.assertEqual(result["matches"][0]["ticker"], "BBB")
        self.assertEqual(len(result["matches"]), 2)
        self.assertNotIn("AAA", [row["ticker"] for row in result["matches"]])

    def test_all_requested_periods_are_available(self):
        self.assertEqual(set(PERIODS), {"Day", "Month", "6 Months", "Year", "All Time"})


if __name__ == "__main__":
    unittest.main()
