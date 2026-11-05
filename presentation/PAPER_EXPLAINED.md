# Debate or Vote: what the paper says, what we tested, and what we found

*A plain-language guide. You don't need any background in AI or programming to follow it.*

---

## 1. The short version

- **The paper asks:** if you get several AI assistants to answer the same question, is it better to let them **argue it out** (debate) or just **take a vote**?
- **The paper's answer:** almost all of the benefit comes from the **vote**. The arguing adds cost and time but, on average, doesn't make the answers more accurate.
- **We tested this on our own project, FinPulseAI**, using 120 questions about real companies' finances.
- **We found the same thing:** voting helped a little, debating didn't help more, and it cost up to 19 times as much.
- **We also found something the paper couldn't test.** When the AI can look up the real numbers instead of answering from memory, it gets almost everything right on its own. **Giving it the facts mattered far more than any amount of discussion.**
- **What we changed:** our project had planned to have AI assistants debate each other. We dropped the back-and-forth rounds and use voting instead.

---

## 2. A few words you'll see

| Word | What it means here |
|---|---|
| **AI model / LLM** | A program like ChatGPT or Claude that reads text and writes answers. We used **Claude Haiku 5.5**, a small, fast, cheap model. |
| **Agent** | One copy of the AI given a task. "Five agents" means we asked the same question five separate times, as if to five people. |
| **Majority vote** | Each agent answers on its own and we take the most common answer. |
| **Debate** | Agents see each other's answers and may change their minds over a few rounds. Then we take the most common answer. |
| **Round** | One turn of "read what the others said, then answer again". |
| **Tools** | Ways for the AI to look up real data instead of relying on memory. In our project, these fetch numbers from our database of company financial reports. |
| **Tokens** | The unit AI companies charge by, roughly ¾ of a word. More tokens means more cost and more waiting. |
| **Accuracy** | The percentage of questions answered correctly. |
| **Latency** | How long you wait for an answer, in seconds. |

---

## 3. The paper

**Title:** *Debate or Vote: Which Yields Better Decisions in Multi-Agent Large Language Models?*
**Authors:** Choi, Zhu & Li. **Published at:** NeurIPS 2025, one of the top AI research conferences. ([arXiv:2508.17536](https://arxiv.org/abs/2508.17536))

### 3.1 The problem it looks at

A popular idea in AI right now is that several agents **discussing** a question reach better answers than one agent alone, the same way a committee might catch mistakes one person would miss. This is called **multi-agent debate**, and many earlier studies reported that it works.

The authors spotted a flaw in how those studies were set up. **A debate always ends with a vote**: after the discussion, the group's answer is the most common one. So when debate beat a single agent, nobody could tell which part was responsible:

1. having **several opinions** and taking the most popular one (the vote), or
2. agents **talking to each other** and changing their minds (the debate).

**An analogy:** you ask one friend for a restaurant recommendation, then you ask five friends who talk it over first. The group's pick turns out better. Was it the conversation, or just that five opinions beat one? To find out, you'd also need to ask five friends **separately** and go with the most common answer. That's the comparison this paper makes.

### 3.2 How they studied it

**1. Experiments.** They gave the same agents the same questions, all with one clearly correct answer, and compared three setups:
- one agent alone,
- several agents voting, with no discussion,
- several agents debating for a few rounds, then voting.

Because the same agents answered the same questions, any difference came from the setup alone.

**2. A mathematical argument.** They wrote down a simple model of how an agent's opinion changes when it hears the others. It shows that in a plain debate, **the chance of being right stays the same, on average, from one round to the next**.

The technical name for this is a **"martingale"**. It just means a **fair game**. Flip a fair coin for $1: some rounds you win, some you lose, but on average you leave with the money you came with. Debate works the same way for correctness. Some agents get **talked into** the right answer and others get **talked out of** it, and on average the two cancel out.

### 3.3 What they found

- **Voting alone accounts for most of the improvement** that earlier studies credited to debate.
- Debate costs much more, because every agent has to read everyone else's answers every round, but it doesn't reliably add accuracy.
- **A simple fix helps:** an agent that already agrees with the majority keeps its answer, and only the agents in the minority reconsider. The paper calls this **"MAD-Conformist"**. It stops a confident-sounding minority from talking the group out of a correct answer.

### 3.4 The paper's limits

- All the agents were copies of the same AI, not genuinely different experts.
- The questions had one right answer (like a quiz), not open-ended judgement calls.
- **The agents answered from memory only.** They couldn't look anything up.

That last point is why it mattered for us: **our project's agents look things up.**

---

## 4. Why this matters for our project

**FinPulseAI** reads the official financial reports that companies file with the U.S. government (the SEC). It covers 12 companies and is meant to give an evidence-based "health check" on each one.

What's built so far:
1. **Data:** financial reports and stock prices, collected and organized in a database (Snowflake).
2. **Tools:** a safe, read-only way for the AI to look up a company's numbers, such as revenue, profit, cash flow and risks.
3. **Search:** a way to find relevant passages in the "risk factors" section of each annual report.

**What was planned next (Phase 4):** a team of AI agents.
- A **Research** agent gathers the facts.
- A **Bull** agent (the optimist) and a **Bear** agent (the pessimist) **argue** over several rounds.
- A **Judge** agent decides.
- A **Verifier** checks the numbers.

The Bull-vs-Bear argument **is multi-agent debate**, the exact thing this paper questions. So the paper wasn't just background reading for us. It tested a design decision we were about to build into the project, and we checked it before committing to it.

---

## 5. What we did: the experiment

We rebuilt the paper's experiment inside our own project, using our own data.

### 5.1 The questions

We created **120 multiple-choice questions** about our 12 companies. Examples:

- *"Was Boeing's revenue in Q1 of fiscal 2025 higher or lower than in Q1 of fiscal 2024?"*
- *"In the four quarters from fiscal 2023 Q2 to fiscal 2024 Q1, in how many did Carvana report a loss?"* (0, 1, 2, 3 or 4)
- *"In fiscal 2024 Q4, was Carvana's operating cash flow larger than its net income?"*

There are two sets of 60:
- **Easy set:** one or two lookups, such as "was it higher or lower?" or "which quarter was the best?"
- **Hard set:** questions that need adding, averaging or careful reading, such as the difference between a company's own fiscal quarters and calendar quarters.

To make the test fair:
- **Every correct answer was calculated directly from our database**, so the answer key is exact. We double-checked both sets: zero mistakes.
- **We spread the correct answers evenly across the options**, so always picking "A" or always "Higher" can't score well.

### 5.2 The setup

We copied the paper's setup as closely as we could:

- **5 agents**, the same number of rounds (2), and **the paper's own debate instructions** (from its appendix).
- **Randomness turned up**, so the five agents don't all give the same answer. If they always agreed, there would be nothing to vote or debate about.
- **Every strategy starts from the same first answers.** That way, any difference comes only from the strategy, not from luck.

We compared four strategies:

| Strategy | In plain words |
|---|---|
| **Single agent** (the "before") | One agent answers on its own. |
| **Majority vote** | Five agents answer separately; most common answer wins. |
| **Debate** | Five agents see each other's answers and may change their minds, for 1 or 2 rounds; then majority wins. |
| **Conformist debate** | Like debate, but agents who already agree with the majority keep their answer; only the minority reconsiders. |

### 5.3 Two versions of the test

- **Part A, from memory:** agents had **no access to our data** and had to recall the numbers. This matches the paper's setting, where agents make mistakes, so there is something for voting or debate to fix.
- **Part B, with our tools:** agents could **look up the real numbers** in our database, exactly as our finished product will.

For each strategy we measured **accuracy**, **waiting time** and **cost (tokens)**.

---

## 6. The results

### 6.1 Part A, from memory (60 easy questions)

| Strategy | Accuracy | Wait per question | Tokens per question |
|---|---|---|---|
| Single agent (before) | **72.0%** | 3.3 s | 871 |
| Majority vote, 5 agents | **75.0%** | 4.2 s | 4,356 |
| Debate, 1 round | 73.3% | 7.7 s | 13,584 |
| Debate, 2 rounds | 73.3% | 11.6 s | 24,369 |
| Conformist debate, 2 rounds | **75.0%** | 6.4 s | 5,987 |

**What this shows:**
- **Voting helped:** 72% → 75%.
- **Debate did not beat voting.** It scored slightly lower (73.3%) while using **5.6 times the tokens** and making you wait **almost 3 times as long**.
- **Conformist debate tied with voting** for about the same cost.

This is the paper's result, reproduced with a different AI on a different subject (company finances).

### 6.2 Why debate didn't help: fixes and breaks cancel out

We tracked every time an agent changed its answer during the debate:

| | Wrong → right ("fixed") | Right → wrong ("broken") |
|---|---|---|
| Plain debate | **25** | **22** |
| Conformist debate | 9 | 5 |

The **average agent's accuracy** across rounds: **72.0% → 72.7% → 73.0%**. Almost flat.

So agents did change their minds, often, but nearly as many changed from right to wrong as from wrong to right. **That is the paper's "fair game" idea showing up in our own data.** Conformist debate breaks fewer correct answers because the majority isn't allowed to be talked out of its answer.

**A real example (question 28, about Carvana's losses):** 4 of the 5 agents had the right answer. In plain debate, the one wrong agent's reasoning persuaded the others and the group ended up **wrong**. In conformist debate, the four correct agents kept their answer and the group stayed **right**.

### 6.3 Part B, with our tools

| | Easy set | Hard set |
|---|---|---|
| Single agent | **100%** | **99.3%** |
| Majority vote | 100% | 100% |
| Debate, 2 rounds | 100% | 100% |
| Tokens per question: single agent | 12,504 | 24,722 |
| Tokens per question: debate, 2 rounds | 237,632 (**19×**) | 403,869 (**16×**) |

**What this shows:**
- **When agents could look up the facts, a single agent was already right almost every time.**
- The only two misses (hard set) weren't wrong picks. The answers were **cut off** because we had capped how long a reply could be. Voting covered both. Across all **1,800** answers given with tools, no agent chose a wrong option.
- **Debate had nothing left to fix**, so it only added cost: about **19 times the tokens** on the easy set.

### 6.4 The biggest difference in the whole study

| Change | Effect on accuracy |
|---|---|
| Adding debate on top of voting | **about 0 points** (it slightly hurt) |
| Adding voting on top of a single agent | **+3 points** (72% → 75%) |
| **Letting the agent look up the real data** | **+28 points** (72% → 100%) |

**Giving the AI the facts made far more difference than any way of organizing a discussion.**

---

## 7. Why we got these results

1. **The agents in a debate are copies of each other.** They share the same knowledge and the same blind spots. When one makes a mistake from memory, the others often can't tell, so the discussion moves answers around rather than toward the truth. Persuasive wording can win even when it's wrong (question 28).
2. **Voting works because mistakes are partly random.** With randomness turned on, each agent goes wrong in slightly different ways. Taking the most common answer filters out some one-off mistakes, without any agent influencing another.
3. **Conformist debate protects the majority.** If most agents are already right, they can't be talked out of it, so there are fewer broken answers.
4. **Tools remove the reason to debate.** Debate is meant to fix mistakes. When an agent reads the exact number from our database, there's no mistake to fix. Each debate round still makes every agent re-read everyone's answers and all the data they looked up, which is why the cost multiplied.
5. **Why debate is so expensive:** in each round, every agent has to read all the other agents' full answers. Five agents, two rounds, everyone reading everyone: the amount of text grows quickly, and AI usage is billed by the amount of text.

---

## 8. What we changed in our project

We updated the Phase 4 plan (`docs/roadmap.md`) based on these results:

| Part | Old plan | New plan | Why |
|---|---|---|---|
| **Bull and Bear agents** | Argue back and forth over several rounds | Each writes **one** case from the same evidence | Rounds added cost, not accuracy. The two viewpoints are still useful for explaining the result to a reader. |
| **Judge** | Asked once; states its own confidence | Asked **5 times**, majority answer wins. Confidence = how often they agree (5 of 5 = high, 3 of 5 = low) | Voting is what actually helped, and agreement is a measured confidence, not a guess. |
| **Verifier** | An AI checks the numbers | **Ordinary code** checks every number against the database | The data is exact, so a simple program can check it perfectly. |
| **Any step where agents revise answers** | Everyone may change | **Conformist rule:** the majority keeps its answer | It breaks fewer correct answers. |
| **Testing** | Not planned yet | Re-run these 120 questions after every change (about $0.40 per run) | A ready-made check that changes don't make answers worse. |

---

## 9. What we learned along the way

- **Our first test was too easy to show anything.** With tools, everything scored 100%, so there were no mistakes to compare. We added the "from memory" version (Part A) to recreate the conditions the paper studied.
- **Check why an answer is missing, not just whether it's wrong.** Our first from-memory runs capped how long a reply could be. Many answers were cut off before the final answer, and we counted them as wrong. We found this, raised the limit, and re-ran.
- **Watch the cost.** All of our runs together cost about **$5.93** in AI usage. The live demo costs under 1 cent per run.

---

## 10. What we can't claim (limitations)

- **The sample is small.** 60 questions per test, so 75% vs. 73.3% is a difference of **one question**. We're claiming that debate **didn't beat** voting, not that it's clearly worse.
- **One AI model.** All agents were copies of Claude Haiku 5.5. Different models working together might behave differently.
- **Quiz-style questions.** Our questions have one exact answer. A company "health verdict" involves judgement, where discussion might help more. That's one reason we kept the Bull and Bear viewpoints.
- **The hard set from memory was not completed.** That run was hit by the length-cap problem above, and we chose not to spend more on re-running it.

---

## 11. The demo (what the audience will see)

The demo is a web page (`presentation/demo_app.py`) that replays our saved results for free and can also run a few new questions live.

1. **Replay question 28:** watch plain debate talk the group into the wrong answer, while conformist debate keeps it right.
2. **Live, from memory:** ask five agents the Boeing revenue question with no data access. In our testing, **all five got it wrong**.
3. **Live, with tools:** same question, data access on. In our testing, **all five got it right**.

Steps 2 and 3 make the whole point in about a minute: **if every agent starts from the same wrong memory, voting and debate can't fix it, but looking up the facts can.**

---

## 12. One-sentence summary

> Having several AI agents argue didn't produce better answers than simply letting them vote, and letting a single agent look up the real data mattered far more than either, so FinPulseAI will vote instead of debate and will always ground its answers in the data.
