"""Tests for the verdict pipeline (src/agents/). No LLM, SDK, key or
warehouse: a scripted fake answers for the LLM, and the evidence is a fixed
bundle built from real Boeing figures.

Run from the repo root:  uv run python -m unittest discover tests
"""
import os
import sys
import threading
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from agents import card, graph, prompts, research, verdict_store, verifier  # noqa: E402
from agents.runlog import Run  # noqa: E402
from agents.llm import BudgetExceeded, Spend, cost_usd  # noqa: E402
from agents.schemas import Case, EvidenceBundle, Figure, JudgeVerdict, Point  # noqa: E402

BUNDLE = {
    "ticker": "BA", "company": "Boeing",
    "items": [
        {"id": "F1", "kind": "financials", "label": "Quarter FY2026 Q3 (10-Q)",
         "values": {"revenue": 24188000000.0, "net_income": -116000000.0, "net_margin": -0.0047957665,
                    "debt_to_equity": 6.9659385978, "net_income_growth_yoy": None},
         "source": "https://www.sec.gov/ba-20260930.htm", "as_of": "2026-09-30"},
        {"id": "P1", "kind": "price", "label": "Share price", "values": {"return_1y": -0.1122},
         "source": "fct_daily_price", "as_of": "2026-11-03"},
        {"id": "N1", "kind": "news", "label": "News, cnbc.com: Boeing jet deliveries drop 14% in October",
         "text": "Boeing said on Tuesday it delivered 49 jets in October, down from 57 the previous month.",
         "source": "https://www.cnbc.com/x"},
    ],
    "notes": [],
}
EVIDENCE = EvidenceBundle(**BUNDLE)


def fig(evidence_id, field, as_written):
    return Figure(evidence_id=evidence_id, field=field, as_written=as_written)


def point(text, *figures, ids=None):
    return Point(text=text, evidence_ids=ids or sorted({f.evidence_id for f in figures}) or ["F1"],
                 figures=list(figures))


GOOD_POINTS = [
    point("Revenue was $24.2B in FY2026 Q3, per the 10-Q.", fig("F1", "revenue", "$24.2B")),
    point("It still lost money: net margin was -0.48%.", fig("F1", "net_margin", "-0.48%")),
    point("Debt is 6.97 times equity.", fig("F1", "debt_to_equity", "6.97")),
]


def verdict(rating="watch", key_points=None, summary="Sales are growing but it still loses money."):
    return JudgeVerdict(rating=rating, headline="Boeing is recovering slowly.", summary=summary,
                        key_points=key_points or GOOD_POINTS, bull_points=GOOD_POINTS[:1],
                        bear_points=GOOD_POINTS[1:], caveats=["Prices as of 2026-11-03."])


class Verifier(unittest.TestCase):
    def check(self, p):
        return verifier.check_point(p, EVIDENCE, "p")

    def test_numbers_rounded_as_written_pass(self):
        for written in ("$24.19B", "$24.2B", "$24,188,000,000", "$24.188 billion"):
            self.assertEqual(self.check(point(f"Revenue was {written}.", fig("F1", "revenue", written))), [], written)
        self.assertEqual(self.check(point("Net margin was -0.5%.", fig("F1", "net_margin", "-0.5%"))), [])
        self.assertEqual(self.check(point("The stock fell 11.2% in a year.", fig("P1", "return_1y", "-11.2%"))), [])

    def test_wrong_or_over_rounded_numbers_fail(self):
        self.assertTrue(self.check(point("Revenue was $25B.", fig("F1", "revenue", "$25B"))))
        self.assertTrue(self.check(point("Revenue was $24.3B.", fig("F1", "revenue", "$24.3B"))))
        self.assertTrue(self.check(point("Net margin was 0.48%.", fig("F1", "net_margin", "0.48%"))))  # sign
        self.assertTrue(self.check(point("Net margin was -0.48.", fig("F1", "net_margin", "-0.48"))))  # not a %

    def test_every_number_in_the_text_must_be_listed(self):
        errors = self.check(point("Revenue was $24.2B and debt was $45B.", fig("F1", "revenue", "$24.2B")))
        self.assertEqual(len(errors), 1)
        self.assertIn("$45B", errors[0])

    def test_years_quarters_forms_and_ids_are_not_figures(self):
        text = "In FY2026 Q3 the 10-Q [F1] for 2026 shows revenue of $24.2B."
        self.assertEqual(self.check(point(text, fig("F1", "revenue", "$24.2B"))), [])

    def test_news_numbers_must_appear_in_the_story(self):
        self.assertEqual(self.check(point("CNBC reported 49 deliveries in October.", fig("N1", "text", "49"))), [])
        self.assertTrue(self.check(point("CNBC reported 60 deliveries.", fig("N1", "text", "60"))))

    def test_a_date_range_is_not_a_figure(self):
        self.assertEqual(verifier.numbers_in("The stories are dated November 28 to 30, 2026."), [])
        self.assertEqual(verifier.numbers_in("Published Nov. 28-30."), [])
        self.assertEqual(len(verifier.numbers_in("Revenue fell 30% on November 28.")), 1)   # 30% is still a figure

    def test_a_range_from_the_news_checks_both_ends(self):
        guidance = {"id": "N2", "kind": "news", "label": "News, reuters.com: Intel guidance",
                    "text": "Intel expects fourth-quarter revenue of $15 billion to $16 billion.",
                    "source": "https://www.reuters.com/x"}
        bundle = EvidenceBundle(**{**BUNDLE, "items": BUNDLE["items"] + [guidance]})
        check = lambda text, written: verifier.check_point(point(text, fig("N2", "text", written)), bundle, "p")
        self.assertEqual(check("Reuters reported guidance of $15.0-$16.0 billion.", "$15.0-$16.0 billion"), [])
        self.assertEqual(check("Reuters reported $15B to $16B of revenue.", "$15B to $16B"), [])
        self.assertTrue(check("Reuters reported guidance of $15.0-$17.0 billion.", "$15.0-$17.0 billion"))
        self.assertTrue(check("Reuters reported 15, 16 and 17.", "15, 16 and 17"))   # not a range
        # The story itself can write the range with one unit, as Intel's did.
        hyphen = {**guidance, "id": "N4", "text": "Intel then guided fourth-quarter revenue to $15.0-$16.0 billion."}
        bundle4 = EvidenceBundle(**{**BUNDLE, "items": BUNDLE["items"] + [hyphen]})
        self.assertEqual(verifier.check_point(point("Yahoo Finance reported guidance of $15.0-$16.0 billion.",
                                                    fig("N4", "text", "$15.0-$16.0 billion")), bundle4, "p"), [])
        news_years = {**guidance, "id": "N3", "text": "Intel plans the new factory for 2030 to 2031."}
        bundle3 = EvidenceBundle(**{**BUNDLE, "items": BUNDLE["items"] + [news_years]})
        years = lambda written: verifier.check_point(point("Reuters said 2030 to 2031.", fig("N3", "text", written)), bundle3, "p")
        self.assertEqual(years("2030 to 2031"), [])
        self.assertTrue(years("2030 to 2032"))                      # 2032 isn't in the story
        # Figures from the filings are still exactly one number.
        self.assertTrue(self.check(point("Revenue was $24B-$25B.", fig("F1", "revenue", "$24B-$25B"))))

    def test_unknown_items_fields_and_nulls_fail(self):
        self.assertTrue(self.check(point("x $1B", fig("F9", "revenue", "$1B"))))
        self.assertTrue(self.check(point("x $1B", fig("F1", "cash", "$1B"))))
        self.assertTrue(self.check(point("Net income grew 5%.", fig("F1", "net_income_growth_yoy", "5%"))))
        self.assertTrue(self.check(Point(text="Fine.", evidence_ids=["R7"], figures=[])))

    def test_lowercase_and_spelled_suffixes(self):
        for written in ("$24.2b", "$24.2Bn", "$24.19 billion"):
            self.assertEqual(self.check(point(f"Revenue was {written}.", fig("F1", "revenue", written))), [], written)

    def test_dates_are_not_figures(self):
        text = "As of 2026-11-03 (filed Nov. 5, 2026), revenue was $24.2B."
        self.assertEqual(self.check(point(text, fig("F1", "revenue", "$24.2B"))), [])

    def test_caveats_are_checked_too(self):
        ok = verdict()
        ok.caveats = ["Prices as of 2026-11-03; figures from the 10-Q filed Nov. 5, 2026."]
        self.assertEqual(verifier.verify(ok, EVIDENCE), [])
        bad = verdict()
        bad.caveats = ["Debt of $45B matures in 2027."]   # a number from memory
        self.assertTrue(any(e.startswith("caveat 1") for e in verifier.verify(bad, EVIDENCE)))

    def test_summary_may_use_any_figure_on_the_card(self):
        self.assertEqual(verifier.verify(verdict(summary="Revenue hit $24.2B, but net margin was -0.48%."),
                                         EVIDENCE), [])
        errors = verifier.verify(verdict(summary="Revenue hit $30B."), EVIDENCE)
        self.assertTrue(any(e.startswith("summary") for e in errors))


class Voting(unittest.TestCase):
    def test_majority_and_cautious_tie_break(self):
        self.assertEqual(graph.majority(["watch", "watch", "healthy"])[0], "watch")
        self.assertEqual(graph.majority(["healthy", "healthy", "at_risk", "at_risk", "watch"])[0], "at_risk")

    def test_confidence_is_the_agreement_rate(self):
        self.assertEqual(graph.confidence({"watch": 5}, "watch"), "high")
        self.assertEqual(graph.confidence({"watch": 4, "healthy": 1}, "watch"), "medium")
        self.assertEqual(graph.confidence({"watch": 3, "healthy": 2}, "watch"), "low")
        self.assertEqual(graph.confidence({"watch": 2, "healthy": 2, "at_risk": 1}, "watch"), "low")


class ScriptedLLM:
    """Answers each role from a script: judge#1..#5 get one sample each;
    `revise` pops answers in order. Records what it was asked."""

    def __init__(self, judge, revise=()):
        self.answers = {"bull": [Case(points=GOOD_POINTS)], "bear": [Case(points=GOOD_POINTS[1:])],
                        "revise": list(revise)}
        self.answers.update({f"judge#{n}": [v] for n, v in enumerate(judge, start=1)})
        self.asked, self._lock = [], threading.Lock()

    def structured(self, *, role, system, evidence, task, schema, effort):
        with self._lock:
            self.asked.append({"role": role, "evidence": evidence, "effort": effort, "task": task})
            answer = self.answers[role].pop(0)
        assert isinstance(answer, schema), (role, schema)
        return answer, {"role": role, "cost_usd": 0.001, "usage": {}}


def run(llm):
    return graph.analyze("ba", llm, gather=lambda ticker: BUNDLE)


class Pipeline(unittest.TestCase):
    def test_vote_verify_and_card(self):
        llm = ScriptedLLM([verdict("watch"), verdict("watch"), verdict("at_risk"),
                           verdict("watch"), verdict("healthy")])
        result, calls = run(llm)
        self.assertEqual((result.rating, result.confidence, result.attempts), ("watch", "low", 0))
        self.assertEqual(result.votes, {"watch": 3, "at_risk": 1, "healthy": 1})
        self.assertEqual(len(calls), 7)  # bull + bear + 5 judge samples
        # Every call shares one evidence text, so the prefix caches.
        self.assertEqual(len({a["evidence"] for a in llm.asked}), 1)
        self.assertEqual({a["role"]: a["effort"] for a in llm.asked}["bull"], "low")
        rendered = card.render(result)
        self.assertIn("VERDICT: WATCH", rendered)
        self.assertIn("3 of 5 Judge samples agree", rendered)
        self.assertIn("https://www.sec.gov/ba-20260930.htm", rendered)

    def test_a_passing_majority_sample_is_used_when_another_fails(self):
        bad = verdict("watch", key_points=[point("Revenue was $30B.", fig("F1", "revenue", "$30B"))])
        result, calls = run(ScriptedLLM([bad, verdict("watch"), verdict("watch"), bad, verdict("healthy")]))
        self.assertEqual(result.attempts, 0)
        self.assertEqual(verifier.verify(result.verdict, EVIDENCE), [])

    def test_revision_fixes_the_numbers(self):
        bad = verdict("at_risk", key_points=[point("Revenue was $30B.", fig("F1", "revenue", "$30B"))])
        llm = ScriptedLLM([bad] * 5, revise=[verdict("at_risk")])
        result, calls = run(llm)
        self.assertEqual((result.rating, result.attempts), ("at_risk", 1))
        revise_task = next(a["task"] for a in llm.asked if a["role"] == "revise")
        self.assertIn("$30B", revise_task)          # the problems are sent back
        self.assertIn('rating "at_risk"', revise_task)

    def test_fails_loudly_after_max_revisions(self):
        bad = verdict("watch", key_points=[point("Revenue was $30B.", fig("F1", "revenue", "$30B"))])
        with self.assertRaises(graph.VerificationFailed) as ctx:
            run(ScriptedLLM([bad] * 5, revise=[bad] * graph.MAX_REVISIONS))
        self.assertIn("$30B", str(ctx.exception))

    def test_a_revision_may_not_change_the_rating(self):
        bad = verdict("watch", key_points=[point("Revenue was $30B.", fig("F1", "revenue", "$30B"))])
        llm = ScriptedLLM([bad] * 5, revise=[verdict("healthy"), verdict("watch")])
        result, _ = run(llm)
        self.assertEqual((result.rating, result.attempts), ("watch", 2))


class Costs(unittest.TestCase):
    def test_cost_from_usage(self):
        usage = {"input_tokens": 1_000_000, "output_tokens": 1_000_000,
                 "cache_read_input_tokens": 1_000_000, "cache_creation_input_tokens": 1_000_000}
        self.assertAlmostEqual(cost_usd(usage), 0.10 + 0.50 + 0.01 + 0.125)

    def test_cache_marker_only_when_caching_is_on(self):
        from agents.llm import AnthropicLLM
        sent = []

        class FakeMessages:
            def parse(self, **kwargs):
                sent.append(kwargs)
                usage = mock.Mock(model_dump=mock.Mock(return_value={"input_tokens": 10, "output_tokens": 5}))
                return mock.Mock(usage=usage, stop_reason="end_turn", parsed_output=Case(points=GOOD_POINTS))

        client = mock.Mock(messages=FakeMessages())
        for cache in (False, True):
            AnthropicLLM(client=client, cache=cache).structured(
                role="bull", system="s", evidence="e", task="t", schema=Case, effort="low")
        marked = ["cache_control" in kw["messages"][0]["content"][0] for kw in sent]
        self.assertEqual(marked, [False, True])
        self.assertEqual(sent[0]["output_config"], {"effort": "low"})

    def test_spend_cap_stops_the_run(self):
        spend = Spend(cap_usd=0.05)
        spend.reserve()
        spend.settle({"cost_usd": 0.045})
        with self.assertRaises(BudgetExceeded):
            spend.reserve()

    def test_parallel_calls_cannot_all_slip_past_the_cap(self):
        spend = Spend(cap_usd=0.03)          # room for 3 reservations of $0.01
        for _ in range(3):
            spend.reserve()
        with self.assertRaises(BudgetExceeded):
            spend.reserve()                  # the 4th in-flight call is refused

    def test_a_paid_call_is_recorded_even_when_its_answer_is_unusable(self):
        from agents.llm import AnthropicLLM, LLMError
        answers = iter([("end_turn", Case(points=GOOD_POINTS)), ("max_tokens", None)])

        class FakeMessages:
            def parse(self, **kwargs):
                stop, parsed = next(answers)
                usage = mock.Mock(model_dump=mock.Mock(return_value={"input_tokens": 1000, "output_tokens": 1000}))
                return mock.Mock(usage=usage, stop_reason=stop, parsed_output=parsed)

        spend = Spend()
        llm = AnthropicLLM(spend, client=mock.Mock(messages=FakeMessages()))
        args = dict(system="s", evidence="e", task="t", schema=Case, effort="low")
        llm.structured(role="bull", **args)
        with self.assertRaises(LLMError):
            llm.structured(role="judge#1", **args)
        self.assertEqual([r["role"] for r in spend.records], ["bull", "judge#1"])
        self.assertAlmostEqual(spend.total_usd, 2 * cost_usd({"input_tokens": 1000, "output_tokens": 1000}))
        self.assertAlmostEqual(spend.reserved_usd, 0)


class Prompts(unittest.TestCase):
    def test_every_prompt_file_has_a_version(self):
        self.assertEqual(set(prompts.versions()), {"system", "bull", "bear", "judge", "revise", "chat"})

    def test_evidence_renders_identically_every_time(self):
        self.assertEqual(prompts.render_evidence(EvidenceBundle(**BUNDLE)), prompts.render_evidence(EVIDENCE))
        text = prompts.render_evidence(EVIDENCE)
        self.assertIn("revenue: $24.19B", text)
        self.assertIn("net_margin: -0.48%", text)
        self.assertIn("net_income_growth_yoy: unknown", text)


class Research(unittest.TestCase):
    def test_bundle_ids_sources_and_gap_notes(self):
        snapshot = {"ticker": "INTC", "display_name": "Intel", "has_newer_filing_without_data": False}
        quarter = {"fiscal_label": "FY2026 Q3", "form": "10-Q", "filing_url": "https://sec.gov/q3",
                   "period_end_date": "2026-09-30", "revenue": 1.0}
        prices = [{"trade_date": "2025-10-31", "adj_close_price": None},   # skipped, label too
                  {"trade_date": "2025-11-01", "adj_close_price": 20.0},
                  {"trade_date": "2026-11-01", "adj_close_price": 25.0}]
        with mock.patch.multiple(research.warehouse,
                                 get_company_snapshot=mock.Mock(return_value=snapshot),
                                 get_financial_history=mock.Mock(return_value=[quarter, quarter]),
                                 get_price_history=mock.Mock(return_value=prices),
                                 search_risk_factors=mock.Mock(return_value=[]),
                                 get_recent_news=mock.Mock(return_value=[])):
            bundle = EvidenceBundle(**research.gather("intc"))
        self.assertEqual([i.id for i in bundle.items], ["F1", "F2", "P1"])
        self.assertAlmostEqual(bundle.get("P1").values["return_1y"], 0.25)
        self.assertIn("2025-11-01 to 2026-11-01", bundle.get("P1").label)
        self.assertTrue(any("risk-factor" in n for n in bundle.notes))
        self.assertTrue(any("news" in n for n in bundle.notes))


class LangSmithSwitch(unittest.TestCase):
    def test_traced_only_when_switched_on(self):
        from agents.llm import anthropic_client
        env = {"ANTHROPIC_API_KEY": "test", "LANGSMITH_API_KEY": "test"}
        with mock.patch.dict(os.environ, {**env, "LANGSMITH_TRACING": ""}):
            self.assertEqual(type(anthropic_client()).__module__.split(".")[0], "anthropic")
        with mock.patch.dict(os.environ, {**env, "LANGSMITH_TRACING": "true"}):
            client = anthropic_client()                       # no network until a call
            self.assertTrue(hasattr(client.messages, "create"))
            self.assertNotEqual(type(client.messages.create).__module__.split(".")[0], "anthropic")


class PriceWindow(unittest.TestCase):
    def test_one_year_is_252_trading_days_back_from_the_latest_close(self):
        prices = [{"trade_date": f"d{i:03}", "adj_close_price": float(i + 1)} for i in range(300)]
        with mock.patch.object(research.warehouse, "get_price_history", return_value=prices):
            item = research._price_item("BA")
        self.assertEqual(item["values"]["close_one_year_ago"], 300.0 - 252)   # same as lag(252) in the mart
        self.assertAlmostEqual(item["values"]["return_1y"], 300 / 48 - 1)
        self.assertIn("d047 to d299", item["label"])


class FakeTable:
    """Stands in for AGENT_VERDICTS: records inserts, answers selects."""

    def __init__(self):
        self.rows, self.selects = [], []

    def execute(self, sql, params):
        assert sql.startswith("insert into FINPULSEAI.APP.AGENT_VERDICTS"), sql
        self.rows.append(params)

    def fetch(self, sql, params):
        self.selects.append(params)
        match = [r for r in self.rows
                 if all(r[k] == params[k] for k in ("ticker", "accession_no", "marts_schema", "model", "prompt_hash"))
                 and r["created_at"] >= params["since"]]
        match.sort(key=lambda r: r["created_at"], reverse=True)
        return [(r["run"],) for r in match[:1]]   # VARIANT comes back as JSON text


KEY = verdict_store.Key("BA", "0000012927-26-000050", "ANALYTICS_MARTS", "claude-haiku-5-5", "abc")


class VerdictStore(unittest.TestCase):
    def setUp(self):
        self.table = FakeTable()
        patcher = mock.patch.multiple(verdict_store, _execute=self.table.execute, _fetch=self.table.fetch)
        patcher.start()
        self.addCleanup(patcher.stop)

    def record(self):
        result, calls = run(ScriptedLLM([verdict("watch")] * 5))
        r = Run("ba")
        r.state["verdict"] = result
        r._calls = calls
        return r.to_dict()

    def test_save_then_find_returns_the_same_card(self):
        rec = self.record()
        run_id = verdict_store.save(KEY, rec)
        self.assertTrue(run_id.startswith("BA_") and run_id.endswith("Z"))
        saved = self.table.rows[0]
        self.assertEqual((saved["rating"], saved["confidence"]), ("watch", "high"))
        found = verdict_store.find(KEY)
        self.assertEqual(verdict_store.verdict_of(found), verdict_store.verdict_of(rec))

    def test_a_new_filing_prompt_or_model_misses(self):
        verdict_store.save(KEY, self.record())
        for change in ({"accession_no": "0000012927-27-000001"}, {"prompt_hash": "def"},
                       {"model": "claude-sonnet-5-5"}, {"marts_schema": "ANALYTICS_MSHAREENA_MARTS"}):
            with self.subTest(change):
                self.assertIsNone(verdict_store.find(verdict_store.Key(**{**KEY.__dict__, **change})))

    def test_old_verdicts_expire(self):
        verdict_store.save(KEY, self.record())
        from datetime import datetime, timedelta, timezone
        later = datetime.now(timezone.utc) + timedelta(days=verdict_store.MAX_AGE_DAYS, hours=1)
        self.assertIsNone(verdict_store.find(KEY, now=later))
        self.assertIsNotNone(verdict_store.find(KEY))

    def test_failed_or_mismatched_runs_are_not_saved(self):
        failed = {**self.record(), "error": "VerificationFailed: ..."}
        with self.assertRaises(ValueError):
            verdict_store.save(KEY, failed)
        with self.assertRaises(ValueError):
            verdict_store.save(verdict_store.Key(**{**KEY.__dict__, "ticker": "AAPL"}), self.record())
        self.assertEqual(self.table.rows, [])

    def test_prompt_hash_follows_prompt_versions(self):
        before = verdict_store.prompt_hash()
        real = prompts.load
        with mock.patch.object(verdict_store.prompts, "load",
                               side_effect=lambda n: ("", "v99") if n == "judge" else real(n)):
            self.assertNotEqual(verdict_store.prompt_hash(), before)
        with mock.patch.object(verdict_store.prompts, "load",
                               side_effect=lambda n: ("", "v99") if n == "chat" else real(n)):
            self.assertEqual(verdict_store.prompt_hash(), before)   # the chat prompt doesn't count
        self.assertEqual(verdict_store.prompt_hash(), before)

    def test_disabled_without_the_role(self):
        with mock.patch.dict("os.environ", {"SNOWFLAKE_VERDICT_ROLE": ""}):
            self.assertFalse(verdict_store.enabled())


if __name__ == "__main__":
    unittest.main()
