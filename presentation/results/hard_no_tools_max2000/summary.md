# Results: hard_no_tools (60 questions, 5 agents)

| Strategy | Accuracy | Latency / question | Tokens / question | Cost / question | Agent runs / question |
|---|---|---|---|---|---|
| Single agent | 64.7% ± 2.9% | 4.9s | 1,308 | $0.0006 | 1.0 |
| Majority vote (5 agents) | 70.0% | 6.1s | 6,539 | $0.0028 | 5.0 |
| Debate, 1 round | 66.7% | 11.2s | 19,555 | $0.0060 | 10.0 |
| Debate, 2 rounds | 68.3% | 16.4s | 33,935 | $0.0093 | 15.0 |
| Debate, conformist, 1 round | 68.3% | 8.7s | 9,074 | $0.0035 | 5.9 |
| Debate, conformist, 2 rounds | 66.7% | 9.9s | 10,220 | $0.0038 | 6.2 |

## Accuracy by question type

| Strategy | sum_net_income | biggest_jump | average_margin | count_margin_above | two_year_growth | calendar_quarter |
|---|---|---|---|---|---|---|
| Single agent | 62% | 56% | 64% | 56% | 60% | 90% |
| Majority vote (5 agents) | 80% | 60% | 60% | 60% | 70% | 90% |
| Debate, 1 round | 80% | 50% | 60% | 50% | 70% | 90% |
| Debate, 2 rounds | 80% | 60% | 70% | 60% | 50% | 90% |
| Debate, conformist, 1 round | 80% | 50% | 60% | 60% | 70% | 90% |
| Debate, conformist, 2 rounds | 70% | 50% | 60% | 60% | 70% | 90% |

## Debate dynamics (paper Figure 4)

- Debate: mean agent accuracy by round [0.6467, 0.66, 0.6533], corrections 34, subversions 32
- Conformist: mean agent accuracy by round [0.6467, 0.68, 0.6733], corrections 17, subversions 9
- Unparseable answers (counted wrong): 55
