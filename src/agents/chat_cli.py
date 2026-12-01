"""Chat with FinPulseAI in the terminal.

    uv run --env-file .env python src/agents/chat_cli.py               # conversation
    uv run --env-file .env python src/agents/chat_cli.py "Is Boeing healthy?"   # one question

Each answer costs ~$0.003-0.01 (a new verdict card ~$0.02 more; a saved one is
free). After each answer: the tools it used, its cost, and any number the
check couldn't match.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from agents import card  # noqa: E402
from agents.chat import ChatSession  # noqa: E402


def show(answer) -> None:
    print("\n" + answer.text + "\n")
    for v in answer.verdicts:
        print(card.render(v) + "\n")
    tools = ", ".join(f"{t['name']}({', '.join(f'{k}={v!r}' for k, v in t['input'].items())})"
                      + (" ✗" if t.get("error") else "") for t in answer.tool_calls) or "none"
    note = " (rewritten after the number check)" if answer.rewritten else ""
    print(f"  tools: {tools}", file=sys.stderr)
    print(f"  {len(answer.calls)} LLM calls, ${answer.cost_usd:.4f}{note}", file=sys.stderr)
    for p in answer.unverified:
        print(f"  ! unverified: {p}", file=sys.stderr)


def main() -> int:
    session = ChatSession()
    if len(sys.argv) > 1:
        show(session.ask(" ".join(sys.argv[1:])))
        return 0
    from extract.companies import companies
    print(f"FinPulseAI chat. Ask about the {len(companies())} companies; an empty line quits.")
    total = 0.0
    while (question := input("\nyou> ").strip()):
        answer = session.ask(question)
        total += answer.cost_usd
        show(answer)
    print(f"Session cost: ${total:.4f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
