"""Comparable-period financial profile calculations for Company View."""
from datetime import date, datetime

METRICS=("revenue","operating_income","net_income","research_and_development",
         "total_assets","cash_and_equivalents")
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
    """Return same-period metrics, margins, and comparable-period growth.

    Only selected, analysis-eligible USD observations in standalone quarter or
    annual periods are used. YTD, instant, conflicted/unselected observations
    are not mixed into flow ratios.
    """
    periods={}
    latest_by_metric={}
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
        if period_class not in {"quarter","annual"}: continue
        key=(end.isoformat(),period_class)
        periods.setdefault(key,{})[metric]=value
        previous=latest_by_metric.get(metric)
        if previous is None or end>previous[0]:
            latest_by_metric[metric]=(end,value,period_class)
    if not periods:
        return {"period_end":"","period_class":"","metrics":{},"ratios":{},"growth":{},"latest_by_metric":{}}
    # Prefer the latest standalone quarter. Fall back to annual if no quarter exists.
    quarter_keys=[k for k in periods if k[1]=="quarter"]
    selected_keys=quarter_keys or [k for k in periods if k[1]=="annual"]
    latest_key=max(selected_keys,key=lambda k:k[0])
    latest_date=_date(latest_key[0]); latest_class=latest_key[1]
    latest=periods[latest_key]
    prior_periods=[]
    for key,values in periods.items():
        if key[1]!=latest_class: continue
        dt=_date(key[0])
        if dt and dt<latest_date:
            prior_periods.append((dt,values))
    prior_periods.sort(key=lambda item:item[0],reverse=True)
    growth={}
    for metric,current in latest.items():
        prev_q=next(((dt,val[metric]) for dt,val in prior_periods
                     if metric in val and 60<=(latest_date-dt).days<=150),None)
        prev_y=next(((dt,val[metric]) for dt,val in prior_periods
                     if metric in val and 330<=(latest_date-dt).days<=400),None)
        growth[metric]={
            "qoq":_growth(current,prev_q[1]) if prev_q else None,
            "yoy":_growth(current,prev_y[1]) if prev_y else None,
            "qoq_period":prev_q[0].isoformat() if prev_q else "",
            "yoy_period":prev_y[0].isoformat() if prev_y else "",
        }
    revenue=latest.get("revenue")
    ratios={
        "operating_margin":_pct(latest.get("operating_income"),revenue),
        "net_margin":_pct(latest.get("net_income"),revenue),
        "research_and_development_intensity":_pct(latest.get("research_and_development"),revenue),
        "cash_to_assets":_pct(latest.get("cash_and_equivalents"),latest.get("total_assets")),
    }
    latest_by_metric_output={
        metric:{"period_end":item[0].isoformat(),"value":item[1],"period_class":item[2]}
        for metric,item in latest_by_metric.items()
    }
    return {"period_end":latest_date.isoformat(),"period_class":latest_class,
            "metrics":latest,"ratios":ratios,"growth":growth,
            "latest_by_metric":latest_by_metric_output}
