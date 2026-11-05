# Results: hard (60 questions, 5 agents)

| Strategy | Accuracy | Latency / question | Tokens / question | Cost / question | Agent runs / question |
|---|---|---|---|---|---|
| Single agent | 99.3% ± 1.3% | 4.5s | 24,722 | $0.0028 | 1.0 |
| Majority vote (5 agents) | 100.0% | 5.2s | 123,612 | $0.0140 | 5.0 |
| Debate, 1 round | 100.0% | 11.1s | 271,297 | $0.0307 | 10.0 |
| Debate, 2 rounds | 100.0% | 16.5s | 403,869 | $0.0457 | 15.0 |
| Debate, conformist, 1 round | 100.0% | 5.4s | 125,233 | $0.0142 | 5.0 |
| Debate, conformist, 2 rounds | 100.0% | 5.4s | 125,233 | $0.0142 | 5.0 |

## Accuracy by question type

| Strategy | sum_net_income | biggest_jump | average_margin | count_margin_above | two_year_growth | calendar_quarter |
|---|---|---|---|---|---|---|
| Single agent | 100% | 100% | 100% | 100% | 96% | 100% |
| Majority vote (5 agents) | 100% | 100% | 100% | 100% | 100% | 100% |
| Debate, 1 round | 100% | 100% | 100% | 100% | 100% | 100% |
| Debate, 2 rounds | 100% | 100% | 100% | 100% | 100% | 100% |
| Debate, conformist, 1 round | 100% | 100% | 100% | 100% | 100% | 100% |
| Debate, conformist, 2 rounds | 100% | 100% | 100% | 100% | 100% | 100% |

## Debate dynamics (paper Figure 4)

- Debate: mean agent accuracy by round [0.9933, 1, 1], corrections 2, subversions 0
- Conformist: mean agent accuracy by round [0.9933, 1, 1], corrections 2, subversions 0
- Unparseable answers (counted wrong): 2
