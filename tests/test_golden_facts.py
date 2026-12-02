"""Golden-facts check tests; no Snowflake connection or LLM calls."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "evals"))

from agents.schemas import (  # noqa: E402
    EvidenceBundle,
    EvidenceItem,
    Figure,
    JudgeVerdict,
    Point,
    Verdict,
)
from run_golden_facts import (  # noqa: E402
    GoldenFact,
    check_card_fact,
    check_data_fact,
    check_rating_fact,
)


def fact(field, check="value", expected="100", tolerance=0.01, fiscal_label="FY2026 Q3"):
    return GoldenFact("BA", "BA-1", fiscal_label, field, check, expected, tolerance,
                      "https://www.sec.gov/Archives/edgar/data/12927/filing.htm", "")


class DataChecks(unittest.TestCase):
    def test_value_uses_relative_tolerance_and_missing_is_distinct(self):
        golden = fact("revenue", expected="1000", tolerance=0.01)
        self.assertEqual(check_data_fact(golden, {"revenue": 1009}).status, "pass")
        failed = check_data_fact(golden, {"revenue": 1011})
        self.assertEqual(failed.status, "fail")
        self.assertEqual(check_data_fact(golden, None).status, "missing")

    def test_sign_and_threshold_checks(self):
        self.assertEqual(check_data_fact(fact("net_income", "negative", ""), {"net_income": -1}).status,
                         "pass")
        self.assertEqual(check_data_fact(fact("net_income", "positive", ""), {"net_income": 0}).status,
                         "fail")
        self.assertEqual(check_data_fact(fact("cash", "greater_than", "50"), {"cash": 51}).status,
                         "pass")
        self.assertEqual(check_data_fact(fact("cash", "less_than", "50"), {"cash": 51}).status,
                         "fail")
        self.assertEqual(check_data_fact(fact("cash"), {"cash": None}).status, "missing")


class CardChecks(unittest.TestCase):
    def verdict(self, as_written="$1.0B"):
        evidence = EvidenceBundle(
            ticker="BA",
            company="Boeing",
            items=[EvidenceItem(
                id="F1",
                kind="financials",
                label="Quarter FY2026 Q3 (10-Q)",
                values={"revenue": 1_000_000_000.0},
                source="https://www.sec.gov/Archives/edgar/data/12927/filing.htm",
            )],
        )
        point = Point(
            text=f"Revenue was {as_written}.",
            evidence_ids=["F1"],
            figures=[Figure(evidence_id="F1", field="revenue", as_written=as_written)],
        )
        judge_verdict = JudgeVerdict(
            rating="watch",
            headline="Boeing is on watch.",
            summary="Revenue was $1.0B.",
            key_points=[point],
            bull_points=[point],
            bear_points=[point],
            caveats=[],
        )
        return Verdict(
            ticker="BA",
            company="Boeing",
            rating="watch",
            votes={"watch": 1},
            confidence="low",
            verdict=judge_verdict,
            evidence=evidence,
            attempts=0,
        )

    def test_card_figure_matches_golden_field_and_fiscal_quarter(self):
        self.assertEqual(check_card_fact(fact("revenue", expected="1000000000"),
                                         self.verdict("$1.0B")).status, "pass")
        self.assertEqual(check_card_fact(fact("revenue", expected="1000000000"),
                                         self.verdict("$1.2B")).status, "fail")
        self.assertEqual(check_card_fact(fact("revenue", fiscal_label="FY2026 Q2"),
                                         self.verdict()).status, "not_checked")


class RatingChecks(unittest.TestCase):
    def test_rating_constraints(self):
        self.assertEqual(check_rating_fact(fact("rating", "not_rating", "healthy"), "at_risk").status,
                         "pass")
        self.assertEqual(check_rating_fact(fact("rating", "rating_in", "healthy|watch"), "watch").status,
                         "pass")
        self.assertEqual(check_rating_fact(fact("rating", "not_rating", "healthy"), "healthy").status,
                         "fail")
        self.assertEqual(check_rating_fact(fact("rating", "rating_in", "healthy|watch"), None).status,
                         "missing")


class WarehouseCheckForTheDag(unittest.TestCase):
    """The DAG's check: every financial fact against warehouse rows, no LLM."""

    def rows_matching_the_sec(self):
        import run_golden_facts as g
        rows = {}
        for f in g.load_facts():
            if f.numeric:
                value = f.expected_number if f.check == "value" else (
                    -1.0 if f.check == "negative" else 1.0 if f.check == "positive" else
                    f.expected_number + 1 if f.check == "greater_than" else f.expected_number - 1)
                rows.setdefault(f.ticker, {}).setdefault(f.fiscal_label, {"fiscal_label": f.fiscal_label})[f.field] = value
        return {t: list(by_label.values()) for t, by_label in rows.items()}

    def test_clean_warehouse_passes_and_a_drifted_figure_fails(self):
        from unittest import mock
        import run_golden_facts as g
        rows = self.rows_matching_the_sec()
        with mock.patch.object(g.research.warehouse, "get_financial_history",
                               side_effect=lambda t, q: rows.get(t, [])):
            self.assertEqual(g.warehouse_check(), ([], []))
            target = next(f for f in g.load_facts() if f.numeric and f.check == "value")
            row = next(r for r in rows[target.ticker] if r["fiscal_label"] == target.fiscal_label)
            row[target.field] *= 1.5                                    # 50% off the SEC figure
            failures, missing = g.warehouse_check()
        self.assertEqual(len(failures), 1)
        self.assertTrue(failures[0].startswith(target.fact_id))
        self.assertEqual(missing, [])


class SavedCards(unittest.TestCase):
    def test_only_cards_from_the_checked_schema_are_read(self):
        from unittest import mock
        import run_golden_facts

        cursor = mock.MagicMock()
        cursor.fetchone.return_value = None
        conn = mock.MagicMock()
        conn.cursor.return_value = cursor
        env = {"SNOWFLAKE_VERDICT_ROLE": "FINPULSEAI_VERDICT_RW", "SNOWFLAKE_DATABASE": "FINPULSEAI",
               "SNOWFLAKE_ANALYTICS_SCHEMA": "ANALYTICS"}
        with mock.patch.dict("os.environ", env), \
                mock.patch("load.snowflake_loader.get_connection", return_value=conn):
            self.assertEqual(run_golden_facts.load_latest_verdicts(["BA"]), {"BA": None})
        query, params = cursor.execute.call_args.args
        self.assertIn("marts_schema = %(marts_schema)s", query)
        self.assertEqual(params, {"ticker": "BA", "marts_schema": "ANALYTICS_MARTS"})


if __name__ == "__main__":
    unittest.main()
