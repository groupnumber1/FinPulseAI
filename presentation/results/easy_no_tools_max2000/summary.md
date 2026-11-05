# Results: easy_no_tools (60 questions, 5 agents)

| Strategy | Accuracy | Latency / question | Tokens / question | Cost / question | Agent runs / question |
|---|---|---|---|---|---|
| Single agent | 68.3% ± 2.1% | 3.3s | 873 | $0.0004 | 1.0 |
| Majority vote (5 agents) | 71.7% | 4.2s | 4,363 | $0.0018 | 5.0 |
| Debate, 1 round | 68.3% | 7.8s | 13,772 | $0.0039 | 10.0 |
| Debate, 2 rounds | 66.7% | 11.6s | 24,659 | $0.0062 | 15.0 |
| Debate, conformist, 1 round | 71.7% | 5.9s | 5,713 | $0.0021 | 5.7 |
| Debate, conformist, 2 rounds | 71.7% | 6.9s | 6,302 | $0.0022 | 5.9 |

## Accuracy by question type

| Strategy | yoy_direction | cash_vs_income | count_losses | peak_quarter | margin_change | compare_three |
|---|---|---|---|---|---|---|
| Single agent | 78% | 52% | 62% | 74% | 66% | 78% |
| Majority vote (5 agents) | 80% | 50% | 60% | 80% | 80% | 80% |
| Debate, 1 round | 80% | 60% | 60% | 70% | 60% | 80% |
| Debate, 2 rounds | 70% | 50% | 60% | 80% | 60% | 80% |
| Debate, conformist, 1 round | 80% | 50% | 60% | 80% | 80% | 80% |
| Debate, conformist, 2 rounds | 80% | 50% | 60% | 80% | 80% | 80% |

## Debate dynamics (paper Figure 4)

- Debate: mean agent accuracy by round [0.6833, 0.6967, 0.68], corrections 27, subversions 28
- Conformist: mean agent accuracy by round [0.6833, 0.6967, 0.71], corrections 17, subversions 9
- Unparseable answers (counted wrong): 3
