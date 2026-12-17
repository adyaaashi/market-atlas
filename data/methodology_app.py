"""Analyst-grade methodology reference for Market Atlas."""
from __future__ import annotations

import plotly.graph_objects as go
import streamlit as st


def _section(title: str, body: str):
    st.markdown(f"### {title}")
    st.markdown(body)


def render_methodology_page():
    st.markdown('<div class="atlas-kicker">Research standards · formulas · implementation notes</div>', unsafe_allow_html=True)
    st.title("Methodology & analytical framework")
    st.markdown(
        "A technical reference to the data contracts, transformations, models, "
        "scoring systems, graph algorithms, assumptions, and limitations used by Market Atlas. "
        "This page documents implemented behavior; a research lead is not a verified fact, "
        "and a calculated output is not automatically a reliable conclusion."
    )
    st.caption("Implementation reference: current application code and data architecture. "
               "Model and pipeline behavior can change; saved outputs should retain a methodology/version identifier.")

    st.info(
        "**Interpretation rule.** Market Atlas separates observations, normalized facts, "
        "derived values, analyst assumptions, machine-generated candidates, and human-accepted claims. "
        "These classes must not be collapsed into one confidence label."
    )

    # System architecture
    st.header("1. System architecture and analytical boundaries")
    st.markdown(
        "The platform is organized as a sequence of evidence-preserving layers. "
        "Collection creates observations; normalization makes selected observations comparable; "
        "analytical modules transform those inputs into profiles, events, relationships, network measures, "
        "or valuations. Human review remains the promotion boundary for relationship claims."
    )
    fig = go.Figure(go.Sankey(
        arrangement="snap",
        node=dict(
            pad=22, thickness=20,
            label=["Public sources", "Raw documents & filings", "Raw XBRL facts",
                   "Normalized facts", "Evidence & entity resolution",
                   "Events / relationship candidates", "Human review",
                   "Verified graph", "Financial profiles & DCF",
                   "Analyst interpretation"],
            color=["#477F83", "#477F83", "#477F83", "#6C9C91", "#6C9C91",
                   "#789C8D", "#A5C0B4", "#3F8D79", "#3F8D79", "#B7C9D9"],
        ),
        link=dict(
            source=[0,0,0,2,1,4,5,6,7,3,8],
            target=[1,2,1,3,4,5,6,7,8,8,9],
            value=[3,3,2,3,2,2,2,2,2,2,2],
            color="rgba(145,190,176,.32)",
        ),
    ))
    fig.update_layout(
        height=490, margin=dict(l=8,r=8,t=18,b=8),
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        font=dict(color="#DCE7E1",size=12),
    )
    st.plotly_chart(fig, use_container_width=True, config={"displayModeBar": False})
    st.markdown("""
| Layer | Input | Output | What it does **not** establish |
|---|---|---|---|
| Acquisition | Feeds, issuer submissions, filings, quote endpoints | Source observations and artifacts | Truth, completeness, or investment relevance |
| Normalization | Raw source records and XBRL facts | Canonical metrics, aligned periods, units | That two differently defined metrics are economically identical |
| Entity resolution | Names, aliases, ticker/issuer references | Candidate canonical entity IDs | A business relationship |
| Evidence extraction | Article sentences, source metadata, entity mentions | Relationship candidates and excerpts | A confirmed relationship |
| Review | Candidate, evidence, taxonomy and checks | Accepted/rejected decision | That the accepted claim remains current forever |
| Analytics | Eligible facts and verified graph | Ratios, events, network measures, DCF | A forecast or investment recommendation |
""")

    st.header("2. Data acquisition, source quality, and identity")
    _section("2.1 Acquisition model", """
Market Atlas collects several distinct data classes:

- **Issuer and filing data:** SEC issuer submissions, filing catalog entries, Company Facts observations, and filing-level Inline XBRL artifacts where retrieved.
- **News and public documents:** registered feeds and public publisher/company sources, with title, publication time, URL, source identity, summary/excerpt, collection timestamps, filter status, and source observations.
- **Market prices:** historical and intraday quote-page payloads used by the stock-similarity module. The implementation documents that the Nasdaq quote-page endpoints are not a licensed or contractually supported market-data feed and may change or rate-limit.
- **Reference data:** company/entity registry, aliases, ticker mappings, sectors, subsectors, and curated taxonomy terms.

A source record is not automatically an accepted observation. Acquisition outcomes distinguish accepted, needs-review, rejected, and failed/unavailable records where those statuses are recorded. A successful HTTP response is not proof that content is complete or relevant.
""")
    _section("2.2 Source quality and coverage are different concepts", """
Source quality concerns who published an item, whether it is primary or independent, whether it is traceable, and whether it is current. Coverage concerns how much usable information is available for a company or topic. Neither is a score of company quality, creditworthiness, or expected return.

The company research-coverage report uses five components:

\[
S_{coverage}=0.25D+0.20V+0.15F+0.20B+0.20R
\]

where each component is scaled from 0 to 100:

- \(D\): document depth; accepted documents plus 0.35 times review-only documents, scaled against a target of eight accepted-equivalent documents.
- \(V\): independent source diversity, scaled against three accepted independent publisher domains.
- \(F\): freshness of the latest accepted publication (100 through 30 days; 75 through 90; 45 through 180; 20 through 365; otherwise 0).
- \(B\): breadth of core financial metrics available, scaled against the configured core metric set.
- \(R\): documented company relationships with linked evidence, scaled against a target of three.

This is an operational coverage index with explicit thresholds and weights. It is not a statistical estimate, probability, analyst rating, or measure of fundamentals. The component values and missing-coverage reasons matter more than the aggregate.
""")
    _section("2.3 Entity resolution", """
Company names are Unicode-normalized, case-folded, tokenized, and stripped of common trailing legal suffixes (for example Inc., Corp., Ltd., LLC, PLC). Candidate matches use registered aliases and fuzzy string similarity; the default match threshold is 0.82. TF-IDF cosine similarity is also available for comparing evidence text.

For TF-IDF vectors, token term frequency is divided by document token count and multiplied by smoothed inverse document frequency:

\[
w_{t,d}=\frac{f_{t,d}}{|d|}\left(\ln\frac{N+1}{df_t+1}+1\right)
\]

Cosine similarity is:

\[
\operatorname{cos}(a,b)=\frac{a\cdot b}{\|a\|_2\|b\|_2}
\]

A fuzzy match is a suggestion only. It must not silently create an issuer identity, relationship, or graph edge. Ambiguous names, subsidiaries, former names, brands, and similarly named private companies require resolution against registry evidence.
""")

    st.header("3. Financial statement data: ingestion, normalization, and selection")
    _section("3.1 Raw observation contract", """
A financial observation should preserve, where available: issuer ID/CIK, filing accession, taxonomy, concept name, unit, raw value text and numeric value, context ID, period start/end, filing date, form, fiscal year/period, frame, dimensions, source kind, source URL/location, and the raw payload. The archive also retains filing metadata and cached filing artifacts with retrieval status and SHA-256 checksums.

The archive is additive: raw observations are not overwritten merely because a mapping or selection rule changes. Normalized facts point back to raw fact IDs and carry mapping and normalizer versions. Selections retain the chosen fact and ranked alternatives with reasons. Review queues preserve unresolved mappings and quality issues.
""")
    _section("3.2 XBRL period semantics", """
XBRL distinguishes duration facts from instant facts:

- **Duration / flow:** revenue, operating income, operating cash flow, capex, net income. These describe activity over an interval \([t_0,t_1]\).
- **Instant / stock:** cash, assets, debt, shares outstanding. These describe a balance at a date \(t\).

A duration fact must not be added to or compared with an instant fact as though both covered the same time basis. Annual and quarterly values must also be separated from cumulative year-to-date observations. The financial profile uses selected standalone quarter or annual flow periods; balance-sheet facts are considered separately and only combined with a selected flow period when their dates are within 45 days.
""")
    _section("3.3 Standalone quarter derivation", """
When a filing reports cumulative year-to-date (YTD) flow but not a standalone quarter, the quarter can be derived by subtracting the prior cumulative period for the same fiscal year and metric:

\[
Q_2=YTD_{Q2}-YTD_{Q1}
\]
\[
Q_3=YTD_{Q3}-YTD_{Q2}
\]
\[
Q_4=FY-YTD_{Q3}
\]

This derivation is valid only when the observations share compatible issuer, metric/concept mapping, currency/unit, fiscal-year basis, and consolidation/dimensional scope. The derived fact must retain both source fact IDs, the period boundaries, derivation type, version, and note. If a directly reported standalone quarter exists, it should not be duplicated by an inferred one. Amendments, restatements, 52/53-week years, changed fiscal calendars, and dimensional facts require explicit treatment rather than blind subtraction.
""")
    _section("3.4 Fact selection and quality controls", """
Selection is deterministic and versioned. Candidate observations are screened for analysis eligibility, period class, unit, dimensional/consolidated status, and quality flags. The selected fact and rejected alternatives should remain inspectable. Quality checks and review queues are used for missing concepts, unmapped concepts, conflicting observations, unsupported units/currencies, and ambiguous contexts.

No silent foreign-exchange conversion is performed. A non-USD fact must not be relabeled USD. Segment or scenario dimensions must not be treated as consolidated totals. A depreciation-only tag must not be represented as combined depreciation and amortization. A reported value, a mapped value, and a derived value must remain distinguishable.
""")

    st.header("4. Financial profiles and ratios")
    _section("4.1 Period-aligned financial profile", """
The financial profile uses eligible selected facts and separates duration flows from instant balances. It prefers the latest available quarter when eligible quarter facts exist, otherwise the latest annual period. It computes growth only against a prior comparable period: quarter-over-quarter uses a prior period 60–150 days earlier; year-over-year uses a prior period 330–400 days earlier. Missing comparable periods produce no growth value rather than a fabricated zero.
""")
    st.markdown("**Core equations**")
    st.latex(r"\text{Operating margin}=\frac{\text{Operating income}}{\text{Revenue}}")
    st.latex(r"\text{Net margin}=\frac{\text{Net income}}{\text{Revenue}}")
    st.latex(r"\text{R\&D intensity}=\frac{\text{Research and development}}{\text{Revenue}}")
    st.latex(r"\text{Cash / assets}=\frac{\text{Cash and equivalents}}{\text{Total assets}}")
    st.latex(r"\text{Growth}_{t} = \left(\frac{X_t}{X_{t-k}}-1\right)\times100\%")
    st.markdown("""
For quarterly YoY growth, \(k\) is approximately four quarters; for QoQ, it is approximately one quarter. The implementation uses calendar-day windows to locate comparable prior periods. A zero or missing denominator yields an unavailable ratio, not infinity or zero. Ratios should only be compared when accounting definitions and periods are comparable.
""")
    st.markdown("""
**Worked example (illustrative):** if revenue is $10.0bn and operating income is $2.0bn, operating margin is $2.0bn / $10.0bn = 20%. If revenue rises from $10.0bn to $11.5bn, growth is (11.5 / 10.0 − 1) = 15%. This example demonstrates arithmetic only; it is not a reported company result.
""")

    st.header("5. Discounted cash flow valuation")
    st.markdown("""
The calculation engine retains three cash-flow definitions, but the current DCF interface exposes only FCFE and owner earnings. The FCFF/WACC path is a legacy engine model and is not selectable in the current interface; its capital-weighting approach requires a sourced market price, which Market Atlas intentionally does not retrieve or display in DCF. All monetary inputs are USD and rates are decimal fractions (0.10 = 10%). The engine blocks a valuation when required historical inputs or assumptions are missing or invalid. A calculated status means the equations completed under the supplied inputs; it does not mean the assumptions are reasonable or the result is independently validated.
""")
    _section("5.1 Forecast architecture", """
Revenue is forecast recursively from the latest selected annual base period:

\[
Revenue_t=Revenue_{t-1}(1+g_t)
\]

where \(g_t\) is the analyst-entered growth assumption for year \(t\). Each model derives its cash flow using its own accounting basis. Forecast horizon is currently configurable from one to ten years; the portfolio coverage audit uses five-year starter assumptions for FCFE and owner earnings and labels them illustrative.
""")
    _section("5.2 Legacy engine model — unlevered free cash flow to firm (FCFF) / WACC (not selectable in the current interface)", """
FCFF values the operating business before financing cash flows. Forecast operating profit after tax, add back non-cash D&A, and subtract reinvestment:

\[
EBIT_t=Revenue_t\times EBIT\ Margin_t
\]
\[
NOPAT_t=EBIT_t(1-T_t)
\]
\[
D\&A_t=Revenue_t\times(D\&A/Revenue)_t
\]
\[
CapEx_t=Revenue_t\times(CapEx/Revenue)_t
\]
\[
\Delta NWC_t=(Revenue_t-Revenue_{t-1})\times NWC/\Delta Revenue_t
\]
\[
\boxed{FCFF_t=NOPAT_t+D\&A_t-CapEx_t-\Delta NWC_t}
\]

The NWC parameter is incremental net working capital as a proportion of incremental revenue. A positive increase in working capital is a cash use and is subtracted. This FCFF formulation separately models D&A and working-capital investment.
""")
    _section("5.3 Model B — Levered free cash flow to equity (FCFE)", """
The current Market Atlas implementation uses a CFO-based equity cash-flow formulation:

\[
CFO_t=Revenue_t\times CFO\ Margin_t
\]
\[
Net\ Borrowing_t=Revenue_t\times Net\ Borrowing/Revenue_t
\]
\[
\boxed{FCFE_t=CFO_t-CapEx_t+Net\ Borrowing_t}
\]

Operating cash flow already incorporates the issuer-reported non-cash adjustments, operating working-capital movements, income taxes, and interest classification. The model therefore does **not** add D&A back and does **not** subtract a separate change in NWC again. Net borrowing is an explicit forecast assumption. Because FCFE is an equity cash flow, it is discounted at cost of equity and no second debt/cash enterprise-to-equity bridge is applied.

Accounting-framework caveat: interest-paid classification can differ across reporting regimes and issuers. Review cash-flow statement classification before cross-company comparison.
""")
    _section("5.4 Model C — Owner earnings", """
Market Atlas uses a CFO-based owner-earnings proxy with an explicit maintenance-capex estimate:

\[
Total\ CapEx_t=Revenue_t\times Total\ CapEx/Revenue_t
\]
\[
Maintenance\ CapEx_t=Total\ CapEx_t\times Maintenance\ Share_t
\]
\[
\boxed{Owner\ Earnings_t=CFO_t-Maintenance\ CapEx_t}
\]

The maintenance share is an analyst assumption; it is not directly observed in standard SEC cash-flow tags. The model does not separately add D&A or subtract NWC because CFO already includes non-cash adjustments and operating working-capital movements. This proxy should not be presented as a reported or uniquely defined accounting measure of owner earnings.
""")
    _section("5.5 Discount rates: CAPM and WACC", """
Cost of equity is derived using CAPM:

\[
\boxed{K_e=R_f+\beta_L(ERP)}
\]

where \(R_f\) is the risk-free rate, \(\beta_L\) is levered equity beta, and \(ERP\) is the equity risk premium. These are model inputs and require source/date/rationale documentation. CAPM does not guarantee a correct expected return; beta and ERP estimates are uncertain and can be unstable.

For FCFF, WACC is calculated using market-value weights:

\[
E=P_0\times Shares
\]
\[
V=E+D+P
\]
\[
\boxed{WACC=\frac{E}{V}K_e+\frac{D}{V}K_d(1-T)+\frac{P}{V}K_p}
\]

where \(E\) is market capitalization, \(D\) is reported debt, \(P\) is preferred equity value, \(K_d\) is pre-tax cost of debt, \(K_p\) is preferred cost, and \(T\) is the year-one cash tax rate used for the debt tax shield. The current implementation requires eligible debt components and common shares, current share price, cost of debt, year-one tax rate, and explicit preferred-equity inputs. Capital structure must be reviewed for lease liabilities, pension deficits, minority interests, and other claims not necessarily captured by the simplified inputs.
""")
    _section("5.6 Present value, terminal value, and per-share value", """
Each forecast cash flow is discounted at the model-appropriate rate \(r\):

\[
PV(FCF_t)=\frac{FCF_t}{(1+r)^t}
\]

The current terminal value method is Gordon growth:

\[
TV_n=\frac{FCF_n(1+g)}{r-g},\qquad g<r
\]
\[
PV(TV)=\frac{TV_n}{(1+r)^n}
\]

\(g\) is the perpetual terminal growth assumption. Terminal-year cash flow must be positive for the current Gordon-growth implementation. Terminal growth must be lower than the discount rate. The model's output can be dominated by terminal value, so the explicit forecast, terminal value, and terminal value as a share of total value should be reviewed.
""")
    st.markdown("**Enterprise-to-equity bridge (FCFF only)**")
    st.latex(r"Equity\ Value=Enterprise\ Value+Cash-Debt-Minority\ Interest-Preferred\ Equity-Other\ Claims")
    st.latex(r"Value\ per\ Share=\frac{Equity\ Value}{Diluted\ Weighted\ Average\ Shares}")
    st.markdown("""
For FCFE and owner earnings, the discounted amount is already equity value, so the implementation does not apply this bridge. Per-share value uses eligible diluted weighted-average shares; the share-count period should be inspected because weighted-average shares and point-in-time shares outstanding are not interchangeable in every context.
""")
    _section("5.7 Illustrative worked DCF calculation", """
Assume (purely for illustration) Year 1 FCFF is $100m, the discount rate is 10%, terminal growth is 3%, and the explicit forecast is one year. Then:

\[
TV_1=\frac{100(1.03)}{0.10-0.03}=1{,}471.43\text{ million}
\]
\[
PV(FCFF_1)=100/1.10=90.91\text{ million}
\]
\[
PV(TV_1)=1{,}471.43/1.10=1{,}337.66\text{ million}
\]
\[
EV=90.91+1{,}337.66=1{,}428.57\text{ million}
\]

If cash is $200m, debt is $300m, and other equity claims are zero, equity value is $1,328.57m. With 100m diluted shares, illustrative value per share is $13.29. This simplified one-year example isolates the terminal-value arithmetic; actual Market Atlas forecasts use the configured multi-year annual cash flows and equity bridge.
""")
    _section("5.8 Sensitivity analysis and model risk", """
The sensitivity table revalues the same explicit forecast across discount-rate shocks of −200, −100, 0, +100, and +200 basis points and terminal-growth shocks of −100, 0, and +100 basis points, subject to valid rate/growth constraints. It is a local scenario grid, not a probability distribution or confidence interval.

A robust analyst review should also test: lower/higher revenue growth; margin normalization; capex intensity; working-capital intensity (FCFF); maintenance-capex share (owner earnings); net borrowing (FCFE); beta and ERP; cost of debt; terminal growth; and share-count dilution. A single point estimate conceals model uncertainty.
""")

    st.markdown("**Illustrative DCF sensitivity surface**")
    st.caption("Synthetic five-year FCFF example; USD per share; 100 million diluted shares. This is a teaching example, not a Market Atlas company valuation.")
    example_cashflows = [100.0, 110.0, 120.0, 130.0, 140.0]
    rate_grid = [0.08, 0.09, 0.10, 0.11, 0.12]
    growth_grid = [0.01, 0.02, 0.03, 0.04, 0.05]
    sensitivity_values = []
    for rate in rate_grid:
        row = []
        for growth in growth_grid:
            pv_explicit = sum(cf / ((1 + rate) ** year)
                              for year, cf in enumerate(example_cashflows, start=1))
            terminal = example_cashflows[-1] * (1 + growth) / (rate - growth)
            pv_terminal = terminal / ((1 + rate) ** len(example_cashflows))
            row.append((pv_explicit + pv_terminal) / 100.0)
        sensitivity_values.append(row)
    heatmap = go.Figure(go.Heatmap(
        z=sensitivity_values,
        x=[f"{value:.0%}" for value in growth_grid],
        y=[f"{value:.0%}" for value in rate_grid],
        colorscale=[[0, "#173B43"], [0.5, "#477F83"], [1, "#A5C0B4"]],
        colorbar=dict(title="USD / share"),
        hovertemplate="WACC: %{y}<br>Terminal growth: %{x}<br>Value: $%{z:.2f}<extra></extra>",
    ))
    heatmap.update_layout(
        height=360, margin=dict(l=8,r=8,t=18,b=8),
        xaxis_title="Terminal growth rate",
        yaxis_title="Discount rate / WACC",
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        font=dict(color="#DCE7E1"),
    )
    st.plotly_chart(heatmap, use_container_width=True, config={"displayModeBar": False})

    st.header("6. Relationship intelligence and evidence evaluation")
    _section("6.1 Extraction and taxonomy", """
Relationship extraction operates on text with resolved entity mentions and relationship-specific lexical/predicate rules. The supported direct company relationship families include acquisitions, strategic partnerships, investments, manufacturing/supply, compute/cloud, customers/deployments, technology integration, research collaboration, licensing, and competition. Predicate-specific role resolvers attempt to assign source/target direction (for example, acquirer versus acquired, supplier versus customer).

The extractor is rule-based and context-sensitive, not a general proof engine. Negation, historical/ended claims, plans, uncertainty, passive voice, ambiguous pronouns, subsidiaries, and sentence boundaries can cause errors. Taxonomy normalization maps aliases to canonical types and ontology direction rules.
""")
    _section("6.2 Evidence strength index (not probability)", """
The relationship scoring utility combines six normalized features: language/predicate strength, role clarity, context, source quality, corroboration, and recency. Relationship-specific weights \(w_i\) are normalized to sum to one. Each feature \(x_i\) is clamped to [0,1]. The weighted-geometric index is:

\[
S=100\exp\left(\sum_i w_i\ln(0.05+0.95x_i)\right)
\]

A relationship-specific lexical adjustment between −18 and +18 percent is then applied multiplicatively and the result is bounded to [0,100]. The geometric form penalizes a weak dimension; a strong keyword match cannot fully offset absent source quality or unclear roles. The output is explicitly **not a probability**.
""")
    _section("6.3 Candidate verification and human promotion gate", """
A separate deterministic pre-review evaluator checks canonical source and target entities, distinct endpoints, supporting excerpt, traceable HTTP(S) URL, whether both entity names appear in the excerpt, explicit predicate, taxonomy compatibility, affirmative versus negated/ended/uncertain/planned language, source tier, independent-domain corroboration, and evidence recency.

The source-tier points currently distinguish SEC/regulatory primary sources (+25), configured company/primary sources (+21), configured established independent publishers (+19), other public domains (+10), and unknown domains (+0). The evaluator begins from a 75-point base, subtracts penalties for failed checks, adds source and corroboration points, and clamps the triage score to [0,100]. Some checks are hard blockers. This is a review-priority heuristic, not calibrated statistical confidence.

Only explicit human acceptance promotes a candidate into the canonical relationship graph. A candidate can be useful as an investigative lead without being asserted as a relationship. Rejected claims and review decisions should remain auditable.
""")
    _section("6.4 Duplicate evidence and corroboration", """
Near-duplicate excerpts are grouped using TF-IDF cosine similarity with a default threshold of 0.84. This is intended to prevent syndicated copies or near-identical republications from being mistaken for independent corroboration. Distinct URLs do not necessarily imply independent reporting; domain-level diversity is only a proxy and editorial/source ownership can still be shared.
""")
    _section("6.5 Relationship lifecycle", """
Relationship lifecycle logic classifies evidence states and tracks relationship history, including recency and ended/uncertain/planned cues. A relationship supported by an old article may be historically true but no longer current. Absence of a recent article does not prove termination. Status changes should be supported by new evidence or human review, not inferred solely from silence.
""")

    st.header("7. Event intelligence and market-context mapping")
    _section("7.1 Event classification", """
Event type inference uses explicit event metadata when present; otherwise a priority-ordered set of regular-expression patterns classifies titles and summaries into categories such as acquisition/merger, partnership, investment/funding, regulation/legal, risk/disruption, capacity/expansion, product/technology launch, earnings/financial update, and supply-chain/customer development. The first matching pattern determines the inferred class. This priority ordering can affect multi-topic documents.
""")
    _section("7.2 Event clustering", """
Company-associated documents are processed in publication-date order. A document can join an existing event group when event type matches, at least one company overlaps, publication dates are within 21 days (when both parse), and title-token Jaccard similarity is at least 0.42:

\[
J(A,B)=\frac{|A\cap B|}{|A\cup B|}
\]

Tokens are lowercased alphanumeric terms of at least three characters, with a small stop-word set removed. This is a lightweight heuristic. It can merge distinct events with similar headlines or split reports about the same event when titles differ substantially. Grouped evidence URLs are deduplicated.
""")
    _section("7.3 Sector-level macro context", """
Documents explicitly marked market-context, accepted or needs-review, and not assigned to a tracked company can be matched to curated subsector keywords. Matches create sector-context review leads with matched terms and source evidence. They do not establish that a particular company is exposed to the event, nor do they prove a positive or negative financial impact. Impact direction is a coarse event-type/text heuristic (risk/constraint, potential opportunity/capacity, or mixed/unclassified).
""")

    st.header("8. Network science and ecosystem structure")
    _section("8.1 Evidence boundary", """
Company-network metrics use documented/verified direct company relationships only. Unreviewed candidates, taxonomy overlaps, shared-sector membership, and embedding-similarity leads must not be counted as confirmed edges. For undirected structural metrics, a verified relationship connects the two companies; directional in-degree/out-degree preserve recorded source/target roles except competition, which is treated as symmetric.
""")
    st.markdown("**Implemented network measures**")
    st.latex(r"C_D(v)=\frac{deg(v)}{N-1}")
    st.markdown("Degree centrality is the fraction of other companies directly connected to node \(v\). Betweenness uses Brandes' unweighted shortest-path algorithm:")
    st.latex(r"C_B(v)=\sum_{s\ne v\ne t}\frac{\sigma_{st}(v)}{\sigma_{st}}")
    st.markdown("where \(\sigma_{st}\) is the number of shortest paths from \(s\) to \(t\), and \(\sigma_{st}(v)\) counts those passing through \(v\). The implementation applies undirected-graph normalization.")
    st.latex(r"C(v)=\frac{2e_v}{k_v(k_v-1)}")
    st.markdown("The local clustering coefficient is the fraction of possible links among a node's \(k_v\) neighbors that actually exist. Eigenvector centrality is estimated by power iteration on the undirected adjacency matrix and max-normalized for display. Community labels use deterministic label propagation with lexical tie-breaking. Relationship-type diversity uses normalized Shannon entropy:")
    st.latex(r"H_{norm}(v)=\frac{-\sum_j p_j\ln p_j}{\ln K}")
    st.markdown("""
where \(p_j\) is the share of the node's verified relationship records of type \(j\), and \(K\) is the number of distinct types observed. These measures describe the recorded evidence graph, not the complete real-world economy. Sparse coverage can make centrality rankings unstable.
""")
    st.markdown("**Illustrative verified-company graph**")
    st.caption("Synthetic topology for explaining the metrics below; node labels and edges are not claims about real companies.")
    graph_nodes = {
        "A": (0.0, 1.0), "B": (1.0, 1.0), "C": (2.0, 1.0),
        "D": (1.0, 0.0), "E": (3.0, 1.0),
    }
    graph_edges = [("A","B"),("B","C"),("B","D"),("C","E")]
    edge_x, edge_y = [], []
    for left, right in graph_edges:
        edge_x += [graph_nodes[left][0], graph_nodes[right][0], None]
        edge_y += [graph_nodes[left][1], graph_nodes[right][1], None]
    network_fig = go.Figure()
    network_fig.add_trace(go.Scatter(
        x=edge_x, y=edge_y, mode="lines",
        line=dict(width=2, color="#72958A"),
        hoverinfo="none", showlegend=False,
    ))
    network_fig.add_trace(go.Scatter(
        x=[graph_nodes[node][0] for node in graph_nodes],
        y=[graph_nodes[node][1] for node in graph_nodes],
        mode="markers+text", text=list(graph_nodes.keys()),
        textposition="top center",
        marker=dict(size=[24,34,24,24,24], color=["#70B6C8","#A5C0B4","#70B6C8","#70B6C8","#70B6C8"],
                    line=dict(width=1,color="#E8EFEB")),
        hovertemplate="Illustrative company %{text}<extra></extra>",
        showlegend=False,
    ))
    network_fig.update_layout(
        height=330, margin=dict(l=8,r=8,t=12,b=8),
        xaxis=dict(visible=False), yaxis=dict(visible=False),
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        font=dict(color="#DCE7E1"),
    )
    st.plotly_chart(network_fig, use_container_width=True, config={"displayModeBar": False})
    st.markdown("""
In this toy graph, B has the highest degree (three direct neighbors). B also lies on the shortest paths connecting A to C/E and D to C/E, so it acts as a structural bridge. C links the B side to E. These interpretations depend entirely on which edges have passed the evidence gate. If a candidate edge is unverified, it is excluded from the network metrics and this graph changes.
""")
    _section("8.2 Company–technology bipartite structure", """
The bipartite analysis accepts verified company-to-technology/product edges only. It reports company degree, technology degree, and pairs of companies sharing one or more technology nodes. Shared technology is a structural overlap lead; it is not itself proof of partnership, competition, supplier status, or direct interaction.
""")
    _section("8.3 Random-walk embeddings", """
The embedding module builds deterministic random walks over verified edges only (default 12 walks per node, length 10, context window 3, seed 17). Co-occurrence counts are weighted by inverse distance within the walk window. A positive pointwise mutual information matrix is computed and factorized with truncated singular value decomposition:

\[
PPMI(i,j)=\max\left(\ln\frac{P(i,j)}{P(i)P(j)},0\right)
\]

The low-dimensional node vectors are ranked using cosine similarity. Existing confirmed pairs are excluded from lead output. An embedding-similar pair means the nodes occupy similar neighborhoods in the recorded graph; it does **not** mean a direct relationship exists. These are investigation leads only.
""")

    st.header("9. Historical stock-return similarity")
    _section("9.1 Price alignment and return construction", """
The stock-similarity module retrieves quote history, parses timestamps/prices, aligns companies on common observation dates, and compares period returns rather than nominal share prices. For consecutive aligned prices:

\[
r_t=\frac{P_t}{P_{t-1}}-1
\]

At least the configured minimum number of return observations is required for the selected period. The current minimums are 12 for Day, 10 for Month, 30 for 6 Months, 60 for Year, and 60 for All Time. Provider errors and insufficient overlaps are surfaced rather than replaced with synthetic prices.
""")
    _section("9.2 Pearson correlation and volatility adjustment", """
Pearson correlation of aligned returns is:

\[
\rho_{XY}=\frac{\sum_t(r_{X,t}-\bar r_X)(r_{Y,t}-\bar r_Y)}
{\sqrt{\sum_t(r_{X,t}-\bar r_X)^2}\sqrt{\sum_t(r_{Y,t}-\bar r_Y)^2}}
\]

The volatility ratio is \(q=\sigma_Y/\sigma_X\). A symmetric volatility-match factor is:

\[
M=\exp(-|\ln q|)=\min(q,1/q)
\]

The displayed similarity score is:

\[
\boxed{Similarity=100\times\max(0,\rho_{XY})\times M}
\]

Negative correlations receive zero similarity rather than being ranked as positive matches. This ranking rewards positive co-movement with similar return volatility. It is not a measure of business-model similarity, causal exposure, fundamental similarity, future performance, or diversification benefit. It is sensitive to selected period, observation frequency, missing dates, corporate actions, and provider data quality.
""")
    _section("9.3 Normalized performance chart", """
For visual comparison, each price series can be rebased to 100 at its first common observation:

\[
Index_t=100\times\frac{P_t}{P_0}
\]

This shows relative cumulative price performance from a common base. It does not turn prices into total returns unless distributions and corporate actions are properly included by the upstream price series.
""")

    st.header("10. Reproducibility, audit trail, and interpretation controls")
    _section("10.1 What a reproducible analytical output needs", """
For every valuation or derived metric, the audit record should preserve:

1. Entity identifier, ticker/CIK identity, reporting basis, and selected period.
2. Raw source IDs, filing accession, filing form, filing date, report period, source URL, and source artifact hash where available.
3. Raw concept, unit, context, dimensions, and original value.
4. Mapping version, normalization version, selection rule/version, selected fact, and rejected alternatives.
5. Any derivation formula, source fact IDs, code/method version, and transformation note.
6. Analyst assumptions with source name, source URL, observation date, rationale, and whether the value is observed or estimated.
7. Model name/version, formula, discount-rate build-up, forecast rows, terminal assumptions, equity bridge, calculation trace, and sensitivity grid.
8. Run timestamp, software commit/version, data refresh run, validation results, and unresolved review items.
""")
    _section("10.2 Classification vocabulary", """
| Class | Meaning | Example |
|---|---|---|
| Reported | Directly present in a source filing or document | Revenue reported in a 10-K |
| Normalized | Mapped to a canonical field with units/period semantics | Filing concept mapped to revenue |
| Derived | Deterministic calculation from preserved source facts | Standalone Q2 = YTD Q2 − Q1 |
| Estimated | Analyst-supplied or model-estimated input | Maintenance capex share, beta assumption |
| Inferred candidate | Algorithmic hypothesis awaiting review | Extracted supplier relationship |
| Human accepted | Explicit reviewer accepted a sourced relationship | Verified graph edge |
| Illustrative | Curated context or example not asserted as evidence | Sector map structure |
""")
    _section("10.3 Model and data limitations", """
- SEC coverage is not universal. Companies without resolved CIKs are excluded from the SEC-based DCF portfolio audit; this is a coverage limitation, not evidence that no financial information exists.
- A resolved CIK does not guarantee complete or correctly mapped financial statements.
- XBRL extensions, custom concepts, dimensions, amendments, accounting policy differences, and fiscal calendars can complicate normalization.
- USD-only selection without FX conversion narrows coverage and can exclude otherwise valid observations.
- CFO-based FCFE and owner-earnings depend on issuer cash-flow classifications; maintenance capex is estimated.
- WACC uses simplified market-capitalization and debt inputs; capital structure and claims require analyst review.
- Gordon growth is highly sensitive to discount rate and terminal growth; the terminal value can dominate enterprise/equity value.
- Relationship extraction and event clustering are heuristic and can create false positives/negatives.
- Human review is necessary; an evidence score is not a probability or a substitute for reading the source.
- Network centrality depends on graph coverage and the accepted-edge policy.
- Stock similarity is historical co-movement, not predictive or causal, and the current quote endpoint is not a licensed feed.
""")
    _section("10.4 Interpretation and validation standards", """
Market Atlas outputs should be interpreted according to the evidentiary status of their inputs and the transformation that produced them. Validation is therefore layered rather than represented by one universal confidence score.

**Identity validation** establishes that source records, filings, tickers, subsidiaries, and canonical company entities refer to the intended issuer. Ambiguous identity resolution remains unresolved until supported by authoritative reference evidence.

**Source and observation validation** establishes that a source is traceable and that the extracted observation retains its original unit, currency, reporting period, context, dimensions, publication or filing date, and source reference. Primary-source status improves traceability but does not by itself eliminate reporting error.

**Transformation validation** establishes that mappings, unit conversions (where explicitly supported), period derivations, aggregations, and calculated ratios are reproducible from preserved inputs. A derived value inherits limitations from its inputs and transformation rules.

**Model validation** evaluates whether equations are internally consistent, required inputs are available, assumptions are explicit, and the model is appropriate for the question being analyzed. Sensitivity analysis characterizes how selected assumptions affect outputs; it does not establish that the assumptions are probable.

**Claim validation** applies to extracted relationships and events. The evidence must support the specific entities, predicate, direction, time status, and scope asserted. Automated extraction and scoring prioritize review; they do not replace source interpretation or human acceptance.

**Analytical interpretation** must remain within the method's scope. Coverage measures describe information availability; network metrics describe the recorded graph; return correlations describe historical co-movement; and DCF values describe model-implied outcomes under stated assumptions. None should be interpreted as a standalone prediction, causal finding, or investment recommendation.

Where a validation layer fails or remains incomplete, the output should be withheld, qualified, or explicitly marked for review rather than silently treated as reliable.
""")

    st.markdown("---")
    st.caption(
        "This reference documents current implementation logic and known constraints. "
        "It is not investment advice, an audit opinion, or a guarantee of data completeness. "
        "When code and prose diverge, the implementation and its tests must be reconciled before outputs are relied upon."
    )
