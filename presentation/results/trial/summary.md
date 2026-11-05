# Results: trial (6 questions, 5 agents)

| Strategy | Accuracy | Latency / question | Tokens / question | Cost / question | Agent runs / question |
|---|---|---|---|---|---|
| Single agent | 100.0% ± 0.0% | 2.5s | 11,381 | $0.0012 | 1.0 |
| Majority vote (5 agents) | 100.0% | 3.6s | 56,906 | $0.0062 | 5.0 |
| Debate, 1 round | 100.0% | 8.3s | 144,028 | $0.0160 | 10.0 |
| Debate, 2 rounds | 100.0% | 12.0s | 226,319 | $0.0252 | 15.0 |
| Debate, conformist, 1 round | 100.0% | 3.6s | 56,906 | $0.0062 | 5.0 |
| Debate, conformist, 2 rounds | 100.0% | 3.6s | 56,906 | $0.0062 | 5.0 |

## Accuracy by question type

| Strategy | yoy_direction |
|---|---|
| Single agent | 100% |
| Majority vote (5 agents) | 100% |
| Debate, 1 round | 100% |
| Debate, 2 rounds | 100% |
| Debate, conformist, 1 round | 100% |
| Debate, conformist, 2 rounds | 100% |

## Debate dynamics (paper Figure 4)

- Debate: mean agent accuracy by round [1, 1, 1], corrections 0, subversions 0
- Conformist: mean agent accuracy by round [1, 1, 1], corrections 0, subversions 0
- Unparseable answers (counted wrong): 0
