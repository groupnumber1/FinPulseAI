# Results: easy_no_tools (60 questions, 5 agents)

| Strategy | Accuracy | Latency / question | Tokens / question | Cost / question | Agent runs / question |
|---|---|---|---|---|---|
| Single agent | 72.0% ± 3.2% | 3.3s | 871 | $0.0004 | 1.0 |
| Majority vote (5 agents) | 75.0% | 4.2s | 4,356 | $0.0018 | 5.0 |
| Debate, 1 round | 73.3% | 7.7s | 13,584 | $0.0038 | 10.0 |
| Debate, 2 rounds | 73.3% | 11.6s | 24,369 | $0.0062 | 15.0 |
| Debate, conformist, 1 round | 75.0% | 5.6s | 5,436 | $0.0020 | 5.5 |
| Debate, conformist, 2 rounds | 75.0% | 6.4s | 5,987 | $0.0022 | 5.7 |

## Accuracy by question type

| Strategy | yoy_direction | cash_vs_income | count_losses | peak_quarter | margin_change | compare_three |
|---|---|---|---|---|---|---|
| Single agent | 78% | 50% | 74% | 76% | 74% | 80% |
| Majority vote (5 agents) | 80% | 50% | 80% | 80% | 80% | 80% |
| Debate, 1 round | 80% | 60% | 80% | 80% | 60% | 80% |
| Debate, 2 rounds | 80% | 60% | 70% | 80% | 60% | 90% |
| Debate, conformist, 1 round | 80% | 50% | 80% | 80% | 80% | 80% |
| Debate, conformist, 2 rounds | 80% | 50% | 80% | 80% | 80% | 80% |

## Debate dynamics (paper Figure 4)

- Debate: mean agent accuracy by round [0.72, 0.7267, 0.73], corrections 25, subversions 22
- Conformist: mean agent accuracy by round [0.72, 0.7333, 0.7333], corrections 9, subversions 5
- Unparseable answers (counted wrong): 0
