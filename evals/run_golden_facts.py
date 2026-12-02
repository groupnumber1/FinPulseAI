"""Compare saved FinPulseAI verdicts and warehouse facts with SEC golden facts.

Run from the repository root:
    uv run --env-file .env python evals/run_golden_facts.py
"""
import csv
import json
import os
import re
import sys
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from agents import research, verifier  # noqa: E402
from agents.schemas import Verdict  # noqa: E402
from extract.config import TICKERS  # noqa: E402

FACTS_PATH = ROOT / "evals" / "golden_facts.csv"
REPORT_DIR = ROOT / "docs" / "evals"
VERDICT_SCHEMA = "APP"
CHECKS = {"value", "negative", "positive", "greater_than", "less_than", "not_rating", "rating_in"}
RATINGS = {"healthy", "watch", "at_risk"}
IDENTIFIER = re.compile(r"^[A-Z][A-Z0-9_]*$")


@dataclass(frozen=True)
class GoldenFact:
    ticker: str
    fact_id: str
    fiscal_label: str
    field: str
    check: str
    expected: str
    tolerance: float | None
    source_url: str
    note: str

    @property
    def numeric(self) -> bool:
        return self.field != "rating"

    @property
    def expected_number(self) -> float:
        return float(self.expected)

    @property
    def expected_ratings(self) -> set[str]:
        return {rating.strip() for rating in self.expected.split("|") if rating.strip()}


@dataclass
class CheckResult:
    status: str
    detail: str = ""


@dataclass
class CompanyResult:
    ticker: str
    data: list[CheckResult]
    card: list[CheckResult]
    rating: CheckResult
    verifier: CheckResult
    grounded: int
    point_count: int


def load_facts(path: Path = FACTS_PATH) -> list[GoldenFact]:
    required = {"ticker", "fact_id", "fiscal_label", "field", "check", "expected",
                "tolerance", "source_url", "note"}
    with path.open(newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        if set(reader.fieldnames or ()) != required:
            raise ValueError(f"{path} must have exactly these columns: {', '.join(sorted(required))}")
        facts = []
        seen_ids = set()
        for line, row in enumerate(reader, start=2):
            ticker = row["ticker"].strip().upper()
            fact_id = row["fact_id"].strip()
            field = row["field"].strip()
            check = row["check"].strip()
            expected = row["expected"].strip()
            fiscal_label = row["fiscal_label"].strip()
            source_url = row["source_url"].strip()
            if ticker not in TICKERS:
                raise ValueError(f"{path}:{line}: unsupported ticker {ticker!r}")
            if not fact_id or fact_id in seen_ids:
                raise ValueError(f"{path}:{line}: fact_id must be nonempty and unique: {fact_id!r}")
            seen_ids.add(fact_id)
            if field != "rating" and field not in research.FINANCIAL_FIELDS:
                raise ValueError(f"{path}:{line}: unknown financial field {field!r}")
            if check not in CHECKS:
                raise ValueError(f"{path}:{line}: unknown check {check!r}")
            if (field == "rating") != (check in {"not_rating", "rating_in"}):
                raise ValueError(f"{path}:{line}: rating checks require field=rating and vice versa")
            if not fiscal_label:
                raise ValueError(f"{path}:{line}: fiscal_label is required")
            parsed_tolerance = None
            if row["tolerance"].strip():
                try:
                    parsed_tolerance = float(row["tolerance"])
                except ValueError as exc:
                    raise ValueError(f"{path}:{line}: tolerance must be numeric") from exc
                if parsed_tolerance < 0:
                    raise ValueError(f"{path}:{line}: tolerance must not be negative")
            if check in {"value", "greater_than", "less_than"}:
                try:
                    float(expected)
                except ValueError as exc:
                    raise ValueError(f"{path}:{line}: {check} requires a numeric expected value") from exc
            elif check in {"negative", "positive"} and expected:
                raise ValueError(f"{path}:{line}: {check} does not use expected")
            elif check == "not_rating" and expected not in RATINGS:
                raise ValueError(f"{path}:{line}: not_rating expected must be one rating")
            elif check == "rating_in" and (
                not expected or not self_ratings(expected)
            ):
                raise ValueError(f"{path}:{line}: rating_in expected must be ratings separated by '|'")
            parsed_url = urlparse(source_url)
            if parsed_url.scheme != "https" or parsed_url.hostname != "www.sec.gov":
                raise ValueError(f"{path}:{line}: source_url must point to www.sec.gov")
            facts.append(GoldenFact(
                ticker=ticker,
                fact_id=fact_id,
                fiscal_label=fiscal_label,
                field=field,
                check=check,
                expected=expected,
                tolerance=parsed_tolerance,
                source_url=source_url,
                note=row["note"].strip(),
            ))

    per_ticker = {ticker: [fact for fact in facts if fact.ticker == ticker] for ticker in TICKERS}
    for ticker, company_facts in per_ticker.items():
        if not company_facts:          # added after the golden set was written: not checked yet
            continue
        numeric = [fact for fact in company_facts if fact.numeric]
        ratings = [fact for fact in company_facts if not fact.numeric]
        if len(numeric) < 2:
            raise ValueError(f"{ticker} needs at least two financial facts")
        if len(ratings) != 1:
            raise ValueError(f"{ticker} needs exactly one rating fact")
    return facts


def self_ratings(value: str) -> set[str]:
    ratings = {part.strip() for part in value.split("|")}
    return ratings if ratings and ratings <= RATINGS else set()


def check_data_fact(fact: GoldenFact, row: dict | None) -> CheckResult:
    if row is None:
        return CheckResult("missing", f"No warehouse row for {fact.fiscal_label}")
    actual = row.get(fact.field)
    if actual is None:
        return CheckResult("missing", f"{fact.field} is null in the warehouse")
    value = float(actual)
    if fact.check == "value":
        expected = fact.expected_number
        tolerance = fact.tolerance if fact.tolerance is not None else 0.01
        limit = abs(expected) * tolerance
        passed = abs(value - expected) <= limit + 1e-9
        return CheckResult("pass" if passed else "fail",
                           f"{fact.field}: warehouse {value:g}, SEC {expected:g}, relative tolerance {tolerance:g}")
    if fact.check == "negative":
        passed = value < 0
    elif fact.check == "positive":
        passed = value > 0
    elif fact.check == "greater_than":
        passed = value > fact.expected_number
    elif fact.check == "less_than":
        passed = value < fact.expected_number
    else:
        return CheckResult("skip", "Rating facts are checked against saved verdicts only")
    return CheckResult("pass" if passed else "fail", f"{fact.field}={value:g} ({fact.check})")


def check_rating_fact(fact: GoldenFact, rating: str | None) -> CheckResult:
    if rating is None:
        return CheckResult("missing", "No saved verdict rating")
    if fact.check == "not_rating":
        passed = rating != fact.expected
    elif fact.check == "rating_in":
        passed = rating in fact.expected_ratings
    else:
        raise ValueError(f"{fact.fact_id} is not a rating fact")
    return CheckResult("pass" if passed else "fail",
                       f"saved rating {rating}; check {fact.check} {fact.expected}")


def _figure_value(fact: GoldenFact, as_written: str) -> float | None:
    parsed = verifier.numbers_in(as_written)
    if len(parsed) != 1:
        return None
    number = parsed[0]
    if fact.field in verifier.PERCENT_FIELDS:
        return number.value / 100 if number.percent else None
    if number.percent:
        return None
    return number.value


def _matches_fact(fact: GoldenFact, actual: float) -> bool:
    if fact.check == "value":
        expected = fact.expected_number
        tolerance = fact.tolerance if fact.tolerance is not None else 0.01
        return abs(actual - expected) <= abs(expected) * tolerance + 1e-9
    if fact.check == "negative":
        return actual < 0
    if fact.check == "positive":
        return actual > 0
    if fact.check == "greater_than":
        return actual > fact.expected_number
    if fact.check == "less_than":
        return actual < fact.expected_number
    raise ValueError(f"{fact.fact_id} is not a financial fact check")


def check_card_fact(fact: GoldenFact, verdict: Verdict | None) -> CheckResult:
    if verdict is None:
        return CheckResult("not_checked", "No saved verdict figure to compare")
    matching = []
    sections = (verdict.verdict.key_points, verdict.verdict.bull_points, verdict.verdict.bear_points)
    for points in sections:
        for point in points:
            for figure in point.figures:
                if figure.field != fact.field:
                    continue
                item = verdict.evidence.get(figure.evidence_id)
                if item is not None and item.kind == "financials" and fact.fiscal_label in item.label:
                    matching.append(figure.as_written)
    if not matching:
        return CheckResult("not_checked", f"No cited {fact.field} figure for {fact.fiscal_label}")
    parsed_values = [_figure_value(fact, written) for written in matching]
    if any(value is None for value in parsed_values):
        return CheckResult("fail", f"Could not parse cited figure(s): {matching}")
    failures = [written for written, value in zip(matching, parsed_values)
                if not _matches_fact(fact, value)]
    if failures:
        return CheckResult("fail", f"Cited figure(s) disagree with SEC fact: {failures}")
    return CheckResult("pass", f"{len(matching)} cited figure(s) match")


def load_latest_verdicts(tickers: list[str]) -> dict[str, Verdict | None]:
    role = os.getenv("SNOWFLAKE_VERDICT_ROLE")
    if not role:
        raise RuntimeError("SNOWFLAKE_VERDICT_ROLE is not set; add FINPULSEAI_VERDICT_RW to .env")
    database = os.getenv("SNOWFLAKE_DATABASE", "").upper()
    if not IDENTIFIER.fullmatch(database):
        raise RuntimeError("SNOWFLAKE_DATABASE must be a plain Snowflake identifier")

    from load.snowflake_loader import get_connection
    from tools.warehouse import _marts_schema

    # Cards are saved per marts schema (dev and prod never mix), so check only
    # the cards built from the schema this run checked the data in.
    marts_schema = _marts_schema()
    conn = get_connection(role=role)
    results = {}
    try:
        cursor = conn.cursor()
        try:
            query = (
                f"select run from {database}.{VERDICT_SCHEMA}.AGENT_VERDICTS "
                "where ticker = %(ticker)s and marts_schema = %(marts_schema)s "
                "order by created_at desc limit 1"
            )
            for ticker in tickers:
                cursor.execute(query, {"ticker": ticker, "marts_schema": marts_schema})
                record = cursor.fetchone()
                if record is None:
                    results[ticker] = None
                    continue
                raw = record[0]
                run = json.loads(raw) if isinstance(raw, str) else raw
                if not isinstance(run, dict):
                    raise ValueError(f"Saved {ticker} run is not a JSON object")
                payload = run.get("verdict")
                results[ticker] = Verdict.model_validate(payload) if payload else None
        finally:
            cursor.close()
    finally:
        conn.close()
    return results


def _find_row(fact: GoldenFact, rows: list[dict]) -> dict | None:
    return next((row for row in rows if row.get("fiscal_label") == fact.fiscal_label), None)


def _point_counts(verdict: Verdict | None) -> tuple[int, int]:
    if verdict is None:
        return 0, 0
    points = verdict.verdict.key_points + verdict.verdict.bull_points + verdict.verdict.bear_points
    return sum(bool(point.evidence_ids) for point in points), len(points)


def evaluate(facts: list[GoldenFact], histories: dict[str, list[dict]],
             verdicts: dict[str, Verdict | None]) -> list[CompanyResult]:
    results = []
    for ticker in TICKERS:
        company_facts = [fact for fact in facts if fact.ticker == ticker]
        if not company_facts:          # a company added after the golden set was written
            continue
        financial_facts = [fact for fact in company_facts if fact.numeric]
        rating_fact = next(fact for fact in company_facts if not fact.numeric)
        verdict = verdicts.get(ticker)
        data_results = [check_data_fact(fact, _find_row(fact, histories.get(ticker, [])))
                        for fact in financial_facts]
        card_results = [check_card_fact(fact, verdict) for fact in financial_facts]
        rating_result = check_rating_fact(rating_fact, verdict.rating if verdict else None)
        if verdict is None:
            verifier_result = CheckResult("missing", "No saved verdict")
        else:
            errors = verifier.verify(verdict.verdict, verdict.evidence)
            verifier_result = CheckResult("pass" if not errors else "fail", "; ".join(errors))
        grounded, point_count = _point_counts(verdict)
        results.append(CompanyResult(ticker, data_results, card_results, rating_result,
                                     verifier_result, grounded, point_count))
    return results


def warehouse_check(tickers: list[str] | None = None, quarters: int = 20) -> tuple[list[str], list[str]]:
    """The financial facts only, against the warehouse: no saved verdicts, no
    LLM, no report file. Returns (failures, missing). The Airflow DAG runs this
    after dbt and fails the run on any failure: a figure that no longer matches
    the SEC filing means a data, mapping or model bug. "missing" (a quarter no
    longer in the window) is only reported."""
    facts = load_facts()
    failures, missing = [], []
    for ticker in tickers or list(TICKERS):
        rows = research.warehouse.get_financial_history(ticker, quarters)
        for fact in (f for f in facts if f.ticker == ticker and f.numeric):
            result = check_data_fact(fact, _find_row(fact, rows))
            if result.status == "fail":
                failures.append(f"{fact.fact_id}: {result.detail}")
            elif result.status == "missing":
                missing.append(f"{fact.fact_id}: {result.detail}")
    return failures, missing


def _counts(checks: list[CheckResult]) -> tuple[int, int]:
    scored = [result for result in checks if result.status in {"pass", "fail"}]
    return sum(result.status == "pass" for result in scored), len(scored)


def _ratio(numerator: int, denominator: int) -> str:
    return f"{numerator / denominator:.0%}" if denominator else "n/a"


def render_report(results: list[CompanyResult], facts: list[GoldenFact]) -> str:
    data_checks = [check for company in results for check in company.data]
    card_checks = [check for company in results for check in company.card]
    rating_checks = [company.rating for company in results]
    verifier_checks = [company.verifier for company in results]
    data_passed, data_total = _counts(data_checks)
    card_passed, card_total = _counts(card_checks)
    rating_passed, rating_total = _counts(rating_checks)
    verifier_passed, verifier_total = _counts(verifier_checks)
    grounded = sum(company.grounded for company in results)
    point_count = sum(company.point_count for company in results)
    unscored_card_facts = sum(
        result.status == "not_checked" for company in results for result in company.card
    )

    lines = [
        f"# Golden-facts evaluation ({date.today().isoformat()})",
        "",
        "| Ticker | Data facts | Card facts | Rating | Verifier | Grounded points |",
        "|---|---:|---:|---|---|---:|",
    ]
    for company in results:
        data_n, data_d = _counts(company.data)
        card_n, card_d = _counts(company.card)
        rating_mark = "✅" if company.rating.status == "pass" else f"❌ {company.rating.status}"
        verifier_mark = "✅" if company.verifier.status == "pass" else f"❌ {company.verifier.status}"
        lines.append(
            f"| {company.ticker} | {data_n}/{data_d} | {card_n}/{card_d} | {rating_mark} | "
            f"{verifier_mark} | {company.grounded}/{company.point_count} "
            f"({_ratio(company.grounded, company.point_count)}) |"
        )
    lines += [
        f"| **Total** | **{data_passed}/{data_total}** | **{card_passed}/{card_total}** | "
        f"**{rating_passed}/{rating_total}** | **{verifier_passed}/{verifier_total}** | "
        f"**{grounded}/{point_count} ({_ratio(grounded, point_count)})** |",
        "",
        "Card facts count only financial figures cited for the matching field and fiscal quarter. "
        f"Rating checks are scored separately. {unscored_card_facts} golden financial fact(s) were not "
        "cited by the saved cards and are not included in the card-facts denominator.",
        "",
        "## Findings",
        "",
    ]
    findings = []
    for company in results:
        company_facts = [fact for fact in facts if fact.ticker == company.ticker]
        for fact, check in zip((f for f in company_facts if f.numeric), company.data):
            if check.status != "pass":
                findings.append(f"- **{company.ticker} {fact.fact_id} data {check.status}:** {check.detail}")
        for fact, check in zip((f for f in company_facts if f.numeric), company.card):
            if check.status == "fail":
                findings.append(f"- **{company.ticker} {fact.fact_id} card {check.status}:** {check.detail}")
        if company.rating.status != "pass":
            fact = next(f for f in company_facts if not f.numeric)
            findings.append(f"- **{company.ticker} {fact.fact_id} rating {company.rating.status}:** "
                            f"{company.rating.detail}")
        if company.verifier.status != "pass":
            findings.append(f"- **{company.ticker} verifier {company.verifier.status}:** "
                            f"{company.verifier.detail}")
    lines += findings or ["No failed or missing checks."]
    lines += ["", "## Golden fact sources", "", "| Fact | SEC filing | Note |", "|---|---|---|"]
    for fact in facts:
        note = fact.note.replace("|", "\\|")
        lines.append(f"| {fact.fact_id} | [SEC filing]({fact.source_url}) | {note} |")
    return "\n".join(lines) + "\n"


def run() -> tuple[list[CompanyResult], str]:
    facts = load_facts()
    tickers = list(TICKERS)
    histories = {ticker: research.warehouse.get_financial_history(ticker, 8) for ticker in tickers}
    verdicts = load_latest_verdicts(tickers)
    results = evaluate(facts, histories, verdicts)
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    report_path = REPORT_DIR / f"golden_facts_{date.today().isoformat()}.md"
    report = render_report(results, facts)
    report_path.write_text(report, encoding="utf-8")
    return results, str(report_path)


def main() -> int:
    results, report_path = run()
    print(render_report(results, load_facts()), end="")
    print(f"\nSaved: {report_path}")
    checks = [
        check
        for company in results
        for check in (*company.data, company.rating, company.verifier)
    ]
    checks.extend(check for company in results for check in company.card if check.status != "not_checked")
    return int(any(check.status != "pass" for check in checks))


if __name__ == "__main__":
    raise SystemExit(main())
