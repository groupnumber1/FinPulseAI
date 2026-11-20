"""Research: gather the evidence bundle for one company from the warehouse
tools. Plain code, not an LLM: it calls the same tools every time, costs
nothing, and can't invent anything. (The Debate-or-Vote experiment showed
accuracy comes from grounding in the tools, not from more agent steps.)

Evidence ids: F = a quarter's financials, P = price summary, R = 10-K risk
passage, N = news story. Every item carries its source URL.
"""
from tools import warehouse

QUARTERS = 8          # two years: enough for year-over-year comparisons
PRICE_DAYS = 400      # calendar days fetched: enough for a year of trading days even if prices lag
YEAR_TRADING_DAYS = 252   # "1 year" as in the mart (fct_company_health.return_1y)
NEWS_DAYS = 14
NEWS_STORIES = 5
PASSAGES_PER_QUERY = 2
# Risk questions every verdict should look at; passages are de-duplicated.
RISK_QUERIES = (
    "biggest risks to revenue, demand and growth",
    "debt, liquidity and financing risks",
    "competition, regulation and legal risks",
)

# Figures the agents may cite from each quarter. Money is in US dollars;
# margins, growth and returns are fractions (-0.0048 = -0.48%).
FINANCIAL_FIELDS = (
    "revenue", "operating_income", "net_income", "eps_diluted", "operating_cash_flow",
    "cash", "long_term_debt", "total_assets", "total_liabilities", "equity",
    "operating_margin", "net_margin", "revenue_growth_yoy", "net_income_growth_yoy",
    "current_ratio", "debt_to_equity",
)


def _financial_items(ticker: str) -> list[dict]:
    items = []
    for n, q in enumerate(warehouse.get_financial_history(ticker, QUARTERS), start=1):
        items.append({
            "id": f"F{n}",
            "kind": "financials",
            "label": f"Quarter {q['fiscal_label']} ({q['form']})",
            "values": {f: q.get(f) for f in FINANCIAL_FIELDS},
            "source": q["filing_url"],
            "as_of": str(q["period_end_date"]),
        })
    return items


def _price_item(ticker: str) -> dict | None:
    # Rows without a close are skipped before anything is read, so the label's
    # dates are the dates of the closes the values come from.
    prices = [p for p in warehouse.get_price_history(ticker, PRICE_DAYS) if p["adj_close_price"] is not None]
    # The last 252 trading days, counted from the latest close (not from today),
    # so return_1y matches the snapshot's return_1y the chat shows.
    prices = prices[-(YEAR_TRADING_DAYS + 1):]
    closes = [p["adj_close_price"] for p in prices]
    if len(closes) < 2:
        return None
    return {
        "id": "P1",
        "kind": "price",
        "label": f"Share price, {prices[0]['trade_date']} to {prices[-1]['trade_date']}",
        "values": {
            "latest_close": closes[-1],
            "close_one_year_ago": closes[0],
            "return_1y": closes[-1] / closes[0] - 1,
            "high_1y": max(closes),
            "low_1y": min(closes),
        },
        "source": "Yahoo Finance daily prices (fct_daily_price)",
        "as_of": str(prices[-1]["trade_date"]),
    }


def _risk_items(ticker: str) -> list[dict]:
    seen, items = set(), []
    for query in RISK_QUERIES:
        for p in warehouse.search_risk_factors(ticker, query, k=PASSAGES_PER_QUERY):
            key = (p["accession_no"], p["passage_no"])
            if key in seen:
                continue
            seen.add(key)
            items.append({
                "id": f"R{len(items) + 1}",
                "kind": "risk",
                "label": f"10-K risk factor, {p['fiscal_label']}",
                "text": p["passage_text"],
                "source": p["filing_url"],
                "as_of": str(p["filed_date"]),
            })
    return items


def _news_items(ticker: str) -> list[dict]:
    return [{
        "id": f"N{n}",
        "kind": "news",
        "label": f"News, {s['news_source']}: {s['title']}",
        "text": s["snippet"],
        "source": s["url"],
        "as_of": str(s["published_at"]),
    } for n, s in enumerate(warehouse.get_recent_news(ticker, NEWS_DAYS, NEWS_STORIES), start=1)]


def gather(ticker: str) -> dict:
    """The evidence bundle for one ticker, as a dict matching
    schemas.EvidenceBundle. Raises ToolInputError for an unknown ticker."""
    snapshot = warehouse.get_company_snapshot(ticker)
    ticker = snapshot["ticker"]
    items = _financial_items(ticker)
    notes = []
    price = _price_item(ticker)
    if price:
        items.append(price)
    else:
        notes.append("No share-price history in the last year.")
    risks = _risk_items(ticker)
    if not risks:
        notes.append("No 10-K risk-factor text is available for this company.")
    news = _news_items(ticker)
    if not news:
        notes.append(f"No news stories from the last {NEWS_DAYS} days.")
    if snapshot.get("has_newer_filing_without_data"):
        notes.append(f"A newer filing ({snapshot['newest_filing_label']}) exists but its figures "
                     "aren't loaded yet; the latest figures here may be one quarter old.")
    return {
        "ticker": ticker,
        "company": snapshot["display_name"],
        "items": items + risks + news,
        "notes": notes,
    }
