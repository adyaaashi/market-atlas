# Market-context acquisition and sector tagging

Market Atlas can collect selected official macroeconomic, monetary-policy, and energy publications even when an article does not name a tracked company.

## Scope and review status

Sources marked coverage_scope=market_context are retained as needs_review when no tracked company is named. They are not promoted to accepted company evidence and do not receive a company entity ID. Ordinary company-scoped sources continue to be rejected when they contain no tracked-company match.

## Sector tagging

Unassigned context documents are matched against the curated keywords field in data/subsectors.csv. A match creates a context_only_review event associated with one or more sector nodes. The event retains the matched terms and its source URL.

These tags are discovery leads, not conclusions:
- They do not establish that a particular company is affected.
- They do not establish a causal relationship or financial impact.
- They do not create company-to-company edges.
- A document with no curated sector keyword match remains in the News Monitor but is not forced into a sector.

## Initial official feeds

The source registry includes Federal Reserve press releases and monetary-policy releases, EIA energy reporting and press releases, ECB press releases, and BLS statistical releases. These provide macroeconomic and infrastructure context alongside company-specific reporting.

The feeds are fetched through the existing RSS collector. Collection success, publication freshness, and actual sector-match yield must be monitored after a live collection run; enabling a feed does not guarantee that it returns usable records.
