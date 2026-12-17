"""NASDAQ price-performance similarity for tracked public companies.

The public Nasdaq quote-page endpoints used here are not a licensed or
contractually supported market-data feed. They can change or rate-limit.
The UI therefore labels the source and surfaces provider failures rather than
silently substituting synthetic or unrelated prices.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import math
import re
from typing import Callable, Iterable

import requests

NASDAQ_HEADERS = {
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Accept": "application/json, text/plain, */*",
    "Origin": "https://www.nasdaq.com",
    "Referer": "https://www.nasdaq.com/",
}
PERIODS = {
    "Day": {"days": 1, "minimum": 12, "intraday": True},
    "Month": {"days": 31, "minimum": 10, "intraday": False},
    "6 Months": {"days": 183, "minimum": 30, "intraday": False},
    "Year": {"days": 366, "minimum": 60, "intraday": False},
    "All Time": {"days": None, "minimum": 60, "intraday": False},
}


def _number(value):
    if value is None:
        return None
    try:
        parsed = float(str(value).replace("$", "").replace(",", "").replace("%", "").strip())
        return parsed if math.isfinite(parsed) and parsed > 0 else None
    except (TypeError, ValueError):
        return None


def _timestamp(value):
    if value is None:
        return None
    if isinstance(value, (int, float)):
        # Nasdaq intraday payloads may use seconds or milliseconds.
        stamp = float(value)
        if stamp > 10_000_000_000:
            stamp /= 1000
        try:
            return datetime.fromtimestamp(stamp, timezone.utc).isoformat()
        except (ValueError, OSError, OverflowError):
            return None
    text = str(value).strip()
    for fmt in ("%m/%d/%Y", "%Y-%m-%d", "%Y-%m-%dT%H:%M:%S",
                "%Y-%m-%dT%H:%M:%S.%f", "%m/%d/%Y %I:%M:%S %p",
                "%m/%d/%Y %H:%M"):
        try:
            parsed = datetime.strptime(text, fmt).replace(tzinfo=timezone.utc)
            return parsed.isoformat()
        except ValueError:
            pass
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc).isoformat()
    except ValueError:
        return None


def parse_historical_payload(payload):
    """Parse Nasdaq quote-page historical rows into sorted (date, close) pairs."""
    data = payload.get("data") or {}
    table = data.get("tradesTable") or {}
    rows = table.get("rows") or []
    prices = {}
    for row in rows:
        stamp = _timestamp(row.get("date") or row.get("datetime") or row.get("time"))
        close = _number(row.get("close") or row.get("lastPrice"))
        if stamp and close is not None:
            prices[stamp[:10]] = close
    return sorted(prices.items())


def _walk_intraday_rows(value):
    """Find chart-like timestamp/value records in varying Nasdaq payload shapes."""
    if isinstance(value, list):
        for item in value:
            if isinstance(item, dict):
                yield item
            yield from _walk_intraday_rows(item)
    elif isinstance(value, dict):
        for child in value.values():
            if isinstance(child, (dict, list)):
                yield from _walk_intraday_rows(child)


def parse_intraday_payload(payload):
    """Parse common Nasdaq chart/intraday response shapes."""
    data = payload.get("data") or {}
    prices = {}
    for row in _walk_intraday_rows(data):
        stamp_value = (row.get("x") or row.get("time") or row.get("dateTime")
                       or row.get("timestamp") or row.get("date"))
        price_value = (row.get("y") or row.get("value") or row.get("close")
                       or row.get("lastPrice") or row.get("price"))
        stamp, close = _timestamp(stamp_value), _number(price_value)
        if stamp and close is not None:
            prices[stamp] = close
    return sorted(prices.items())


def fetch_nasdaq_prices(symbol, period, session=None, today=None):
    """Fetch Nasdaq daily history, or intraday points for the Day comparison."""
    if period not in PERIODS:
        raise ValueError(f"Unsupported comparison period: {period}")
    symbol = re.sub(r"[^A-Z0-9.\-]", "", str(symbol or "").upper())
    if not symbol:
        raise ValueError("A valid ticker symbol is required.")
    session = session or requests.Session()
    today = today or date.today()
    headers = dict(NASDAQ_HEADERS)
    if PERIODS[period]["intraday"]:
        url = f"https://api.nasdaq.com/api/quote/{symbol}/chart"
        response = session.get(url, params={"assetclass": "stocks"}, headers=headers, timeout=15)
        response.raise_for_status()
        prices = parse_intraday_payload(response.json())
        if not prices:
            raise RuntimeError(f"Nasdaq did not return usable intraday observations for {symbol}.")
        # Retain the latest session only; intraday chart can include pre/post-market.
        latest_day = prices[-1][0][:10]
        return [(stamp, value) for stamp, value in prices if stamp[:10] == latest_day]

    days = PERIODS[period]["days"]
    start = date(1900, 1, 1) if days is None else today - timedelta(days=days)
    url = f"https://api.nasdaq.com/api/quote/{symbol}/historical"
    response = session.get(
        url,
        params={
            "assetclass": "stocks",
            "fromdate": start.isoformat(),
            "todate": today.isoformat(),
            "limit": 5000,
        },
        headers=headers,
        timeout=20,
    )
    response.raise_for_status()
    prices = parse_historical_payload(response.json())
    if days is not None:
        cutoff = start.isoformat()
        prices = [(stamp, value) for stamp, value in prices if stamp >= cutoff]
    if not prices:
        raise RuntimeError(f"Nasdaq returned no usable historical observations for {symbol}.")
    return prices


def _pearson(left, right):
    if len(left) != len(right) or len(left) < 2:
        return None
    mean_left = sum(left) / len(left)
    mean_right = sum(right) / len(right)
    numerator = sum((a - mean_left) * (b - mean_right) for a, b in zip(left, right))
    denom_left = math.sqrt(sum((a - mean_left) ** 2 for a in left))
    denom_right = math.sqrt(sum((b - mean_right) ** 2 for b in right))
    denominator = denom_left * denom_right
    if denominator == 0:
        return None
    return max(-1.0, min(1.0, numerator / denominator))


def normalized_series(prices):
    """Rebase a price series to 100 at its first observation."""
    valid = [(str(stamp), float(value)) for stamp, value in prices if _number(value)]
    if not valid:
        return []
    base = valid[0][1]
    return [(stamp, value / base * 100.0) for stamp, value in valid]


def compare_price_series(target_prices, candidate_prices, minimum_observations=10):
    """Compare aligned period returns, not nominal share prices or price levels."""
    target = dict(target_prices)
    candidate = dict(candidate_prices)
    common = sorted(set(target) & set(candidate))
    if len(common) < minimum_observations + 1:
        return None
    target_returns, candidate_returns = [], []
    for previous, current in zip(common, common[1:]):
        left_previous, left_current = target[previous], target[current]
        right_previous, right_current = candidate[previous], candidate[current]
        if min(left_previous, left_current, right_previous, right_current) <= 0:
            continue
        target_returns.append((left_current / left_previous) - 1)
        candidate_returns.append((right_current / right_previous) - 1)
    if len(target_returns) < minimum_observations:
        return None
    correlation = _pearson(target_returns, candidate_returns)
    if correlation is None:
        return None
    target_mean = sum(target_returns) / len(target_returns)
    candidate_mean = sum(candidate_returns) / len(candidate_returns)
    target_volatility = math.sqrt(sum((value - target_mean) ** 2 for value in target_returns) / len(target_returns))
    candidate_volatility = math.sqrt(sum((value - candidate_mean) ** 2 for value in candidate_returns) / len(candidate_returns))
    if target_volatility <= 0 or candidate_volatility <= 0:
        return None
    volatility_ratio = candidate_volatility / target_volatility
    # A highly correlated but dramatically more/less volatile stock is not
    # an equally close performance match. Penalize scale differences smoothly.
    volatility_match = math.exp(-abs(math.log(volatility_ratio)))
    similarity_score = max(0.0, correlation) * volatility_match * 100
    return {
        "correlation": correlation,
        "volatility_ratio": volatility_ratio,
        "volatility_match": volatility_match,
        "similarity_score": round(similarity_score, 1),
        "observations": len(target_returns),
        "overlap_start": common[0],
        "overlap_end": common[-1],
        "target_normalized": normalized_series([(stamp, target[stamp]) for stamp in common]),
        "candidate_normalized": normalized_series([(stamp, candidate[stamp]) for stamp in common]),
    }


def rank_similar_companies(target_entity_id, entities, ticker_rows, period,
                           price_loader: Callable = fetch_nasdaq_prices,
                           session=None, today=None):
    """Rank tracked public companies by Pearson correlation of aligned returns."""
    if period not in PERIODS:
        raise ValueError(f"Unsupported comparison period: {period}")
    entity_by_id = {row.get("entity_id"): row for row in entities}
    ticker_by_id = {
        row.get("entity_id"): row.get("ticker", "").strip().upper()
        for row in ticker_rows
        if row.get("ticker", "").strip()
        and str(row.get("market_enabled", row.get("enabled", "true"))).strip().casefold() in {"true", "1", "yes"}
    }
    target = entity_by_id.get(target_entity_id)
    target_ticker = ticker_by_id.get(target_entity_id)
    if not target or not target_ticker:
        raise ValueError("The selected company does not have an enabled public-market ticker.")
    target_prices = price_loader(target_ticker, period, session=session, today=today)
    minimum = PERIODS[period]["minimum"]
    ranked, errors = [], []
    for entity_id, ticker in ticker_by_id.items():
        if entity_id == target_entity_id:
            continue
        entity = entity_by_id.get(entity_id)
        if not entity or entity.get("entity_type") != "Company":
            continue
        try:
            candidate_prices = price_loader(ticker, period, session=session, today=today)
            comparison = compare_price_series(target_prices, candidate_prices, minimum)
            if comparison is None:
                continue
            ranked.append({
                "entity_id": entity_id,
                "company": entity.get("name", entity_id),
                "ticker": ticker,
                **comparison,
            })
        except Exception as exc:
            errors.append({"ticker": ticker, "company": entity.get("name", ticker),
                           "error": f"{type(exc).__name__}: {exc}"})
    ranked.sort(key=lambda row: (row["similarity_score"], row["correlation"], row["observations"]), reverse=True)
    return {
        "target": {"entity_id": target_entity_id, "company": target.get("name", target_entity_id),
                   "ticker": target_ticker},
        "period": period,
        "matches": ranked,
        "errors": errors,
        "provider": "Nasdaq public quote-page data",
        "method": "Pearson correlation of aligned percentage returns; normalized chart rebased to 100.",
    }
