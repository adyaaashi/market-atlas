# Stock performance similarity

Market Atlas includes a Stock Similarity page for comparing the historical price
performance of tracked public companies.

## User workflow

1. Search/select a tracked company with an enabled ticker mapping.
2. Select Day, Month, 6 Months, Year, or All Time.
3. Run the comparison.
4. Review the highest-correlated companies and the normalized performance chart.
5. Select another high-ranked match to compare against the target.

## Method

- Daily and intraday observations are aligned by timestamp/date.
- The comparison uses Pearson correlation of percentage returns, not nominal
  share prices. This avoids treating different share-price scales as different
  performance patterns.
- The composite performance-similarity score rewards positive return
  correlation and penalizes large differences in return volatility. The raw
  correlation and relative volatility are also shown separately.
- The chart rebases both series to 100 at the first common observation.
- A minimum number of overlapping return observations is required for each
  period. Insufficient history is omitted instead of assigned an invented score.
- A negative correlation means the securities tended to move in opposite
  directions over the selected historical window; it receives no positive
  similarity score.
- Correlation is a descriptive statistic, not a prediction or a measure of
  business similarity.

## Data source and limitations

The first implementation reads Nasdaq's public quote-page historical and
intraday endpoints. These endpoints are not a licensed or contractually
supported market-data API. They may change, rate-limit, omit symbols, or return
different response shapes. The application surfaces unavailable symbols and
does not fabricate missing observations.

The comparison universe is currently the set of companies with enabled ticker
mappings in data/company_tickers.csv; it is not every security listed on
Nasdaq. The All Time request is bounded by the provider's response limit, so
it means all history returned by the endpoint, not necessarily a company's
entire trading history.

Before relying on this feature for a production or commercial service, replace
the public quote-page integration with a licensed market-data provider and
validate its entitlements, adjustment policy, market-session coverage, and
historical depth. Corporate-action-adjusted prices are important for
long-horizon comparisons; the current public endpoint response is not guaranteed
to provide a consistent adjusted-close series.

## Code

- data/stock_similarity.py: fetching, parsing, normalization, alignment,
  correlation, and ranking.
- tests/test_stock_similarity.py: parser, normalization, overlap, correlation,
  and ranking tests.
- app.py: Stock Similarity page and interactive Plotly comparison chart.
