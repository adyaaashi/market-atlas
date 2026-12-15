"""Comparable-period financial profile calculations for Company View."""
from datetime import date,datetime
FLOW_METRICS=("revenue","operating_income","net_income","research_and_development")
BALANCE_METRICS=("total_assets","cash_and_equivalents")
METRICS=FLOW_METRICS+BALANCE_METRICS
def _truth(value):
    return str(value or "").casefold() in {"true","1","yes"}
def _number(value):
    try: return float(value)
    except (TypeError,ValueError): return None
def _date(value):
    try: return date.fromisoformat(str(value)[:10])
    except (TypeError,ValueError): return None
def _pct(numerator,denominator):
    if numerator is None or denominator in (None,0): return None
    return numerator/denominator*100
def _growth(current,prior):
    if current is None or prior in (None,0): return None
    return (current/prior-1)*100
def build_financial_profile(facts):
    """Use standalone quarter/annual flows and same-date point-in-time balances.

    YTD and other duration observations are never mixed into margins or growth.
    Balance-sheet metrics are handled separately because XBRL reports them as
    instant facts rather than quarter-duration facts.
    """
    periods={}
    latest_by_metric={}
    balances={}
    for row in facts or []:
        if not _truth(row.get("selected_for_analysis")) or not _truth(row.get("analysis_eligible")):
            continue
        if (row.get("normalized_unit") or row.get("unit") or "").upper() not in {"USD","US DOLLARS"}:
            continue
        metric=row.get("metric","")
        if metric not in METRICS: continue
        value=_number(row.get("normalized_value",row.get("value")))
        end=_date(row.get("normalized_period_end") or row.get("period_end"))
        if value is None or end is None: continue
        period_class=(row.get("period_class") or "").casefold()
        previous=latest_by_metric.get(metric)
        if previous is None or end>previous[0]:
            latest_by_metric[metric]=(end,value,period_class)
        if metric in BALANCE_METRICS:
            if period_class=="point_in_time":
                balances[metric]=(end,value)
            continue
        if period_class not in {"quarter","annual"}: continue
        key=(end.isoformat(),period_class)
        periods.setdefault(key,{})[metric]=value
    quarter_keys=[k for k in periods if k[1]=="quarter"]
    selected_keys=quarter_keys or [k for k in periods if k[1]=="annual"]
    if selected_keys:
        latest_key=max(selected_keys,key=lambda k:k[0])
        latest_date=_date(latest_key[0]); latest_class=latest_key[1]
        latest=dict(periods[latest_key])
    elif balances:
        latest_date=max(v[0] for v in balances.values())
        latest_class="point_in_time"
        latest={}
    else:
        return {"period_end":"","period_class":"","metrics":{},"ratios":{},"growth":{},"latest_by_metric":{}}
    # Balance-sheet ratios only combine instant facts whose dates are close to
    # the selected flow period (or to each other when no flow period exists).
    for metric,(balance_date,value) in balances.items():
        if abs((balance_date-latest_date).days)<=45:
            latest[metric]=value
    prior_periods=[]
    for key,values in periods.items():
        if key[1]!=latest_class: continue
        dt=_date(key[0])
        if dt and dt<latest_date:
            prior_periods.append((dt,values))
    prior_periods.sort(key=lambda item:item[0],reverse=True)
    growth={}
    for metric,current in latest.items():
        if metric not in FLOW_METRICS: continue
        prev_q=next(((dt,val[metric]) for dt,val in prior_periods
                     if metric in val and 60<=(latest_date-dt).days<=150),None)
        prev_y=next(((dt,val[metric]) for dt,val in prior_periods
                     if metric in val and 330<=(latest_date-dt).days<=400),None)
        growth[metric]={"qoq":_growth(current,prev_q[1]) if prev_q else None,
            "yoy":_growth(current,prev_y[1]) if prev_y else None,
            "qoq_period":prev_q[0].isoformat() if prev_q else "",
            "yoy_period":prev_y[0].isoformat() if prev_y else ""}
    ratios={
        "operating_margin":_pct(latest.get("operating_income"),latest.get("revenue")),
        "net_margin":_pct(latest.get("net_income"),latest.get("revenue")),
        "research_and_development_intensity":_pct(latest.get("research_and_development"),latest.get("revenue")),
        "cash_to_assets":_pct(latest.get("cash_and_equivalents"),latest.get("total_assets")),
    }
    latest_output={metric:{"period_end":item[0].isoformat(),"value":item[1],"period_class":item[2]}
                   for metric,item in latest_by_metric.items()}
    return {"period_end":latest_date.isoformat(),"period_class":latest_class,
            "metrics":latest,"ratios":ratios,"growth":growth,"latest_by_metric":latest_output}
