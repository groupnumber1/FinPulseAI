# Results: full (60 questions, 5 agents)

| Strategy | Accuracy | Latency / question | Tokens / question | Cost / question | Agent runs / question |
|---|---|---|---|---|---|
| Single agent | 100.0% ± 0.0% | 2.6s | 12,504 | $0.0014 | 1.0 |
| Majority vote (5 agents) | 100.0% | 2.8s | 62,519 | $0.0070 | 5.0 |
| Debate, 1 round | 100.0% | 7.5s | 153,082 | $0.0173 | 10.0 |
| Debate, 2 rounds | 100.0% | 11.6s | 237,632 | $0.0269 | 15.0 |
| Debate, conformist, 1 round | 100.0% | 2.8s | 62,519 | $0.0070 | 5.0 |
| Debate, conformist, 2 rounds | 100.0% | 2.8s | 62,519 | $0.0070 | 5.0 |

## Accuracy by question type

| Strategy | yoy_direction | cash_vs_income | count_losses | peak_quarter | margin_change | compare_three |
|---|---|---|---|---|---|---|
| Single agent | 100% | 100% | 100% | 100% | 100% | 100% |
| Majority vote (5 agents) | 100% | 100% | 100% | 100% | 100% | 100% |
| Debate, 1 round | 100% | 100% | 100% | 100% | 100% | 100% |
| Debate, 2 rounds | 100% | 100% | 100% | 100% | 100% | 100% |
| Debate, conformist, 1 round | 100% | 100% | 100% | 100% | 100% | 100% |
| Debate, conformist, 2 rounds | 100% | 100% | 100% | 100% | 100% | 100% |

## Debate dynamics (paper Figure 4)

- Debate: mean agent accuracy by round [1, 1, 1], corrections 0, subversions 0
- Conformist: mean agent accuracy by round [1, 1, 1], corrections 0, subversions 0
- Unparseable answers (counted wrong): 0
