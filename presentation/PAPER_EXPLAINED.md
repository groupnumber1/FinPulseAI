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
| **"From memory"** | Answering using only what the AI absorbed during its training, with no way to look anything up. Like a closed-book exam. (See question 1 in section 12.) |
| **Temperature** | A setting for how much randomness the AI uses when it picks its words. 0 = nearly the same answer every time; 1 = thinks it through fresh each time. We used 1.0. (See question 2 in section 12.) |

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

## 12. Questions we asked ourselves (and the answers)

These are the questions that came up while preparing. If they confused us, they'll probably come up in Q&A too.

### 1. What "memory" are we talking about?

**What the AI learned during its training**, not a saved file, a database, or the chat history.

Before release, a model like Claude Haiku 5.5 is trained on a huge amount of text: websites, books, news. It doesn't store that text like a hard drive. It absorbs patterns, the way you remember a headline without having the article in front of you. So it may vaguely "remember" whether Boeing's revenue went up, but that memory can be fuzzy, mixed up with another quarter, or missing if the report came out after its training ended.

| | Part A: from memory | Part B: with tools |
|---|---|---|
| What the agent has | The question + what it absorbed in training | The question + our tools, which fetch exact numbers from our database |
| Like a student who… | takes a closed-book exam | takes an open-book exam |
| Result | 72% | 100% |

It does **not** mean the agents remember earlier questions (each question starts fresh) or share anything with each other. In debate rounds they see each other's answers only because we paste those answers into the next request.

### 2. What is temperature, and why did we use 1?

The AI writes one word at a time, choosing from a ranked list of likely next words. Temperature decides how it picks:

| Temperature | Behaviour |
|---|---|
| **0** | Almost always takes the top choice. Ask 5 times, get nearly the same answer 5 times. |
| **0.5** | Usually the top choice, sometimes the second. |
| **1.0** | Picks in proportion to the odds, so answers can differ between tries. |

On Anthropic's service the range is 0 to 1, and **1.0 is the default**. We used it because **voting and debate only mean something if the agents can disagree.** At 0, five agents would give the same answer, the vote would just repeat it, and there'd be nothing to debate. It worked: the five agents scored differently on their own (72.0% ± 3.2), so there were real splits to vote on.

The downside: each agent is slightly less reliable, and results vary from run to run. That's why the live demo may not give exactly the same result twice.

### 3. Are we applying debate in our project, or voting, or conformist debate?

There are two separate things:

- **The experiment:** we built **all four** strategies (single, vote, debate, conformist) to test the paper's claim on our data. This is the "practical implementation of the paper's technique".
- **The product (Phase 4):** based on the results, FinPulseAI uses **voting**, not debate.

| Part of FinPulseAI | What we apply |
|---|---|
| **Judge** | Asked 5 times; majority wins. **This is the main thing we take from the paper.** |
| **Bull and Bear** | Each writes **one** case; no back-and-forth rounds. |
| **Conformist rule** | A backup only: if we ever add a step where agents revise answers, the majority keeps its answer. Right now there's no such step. |
| **Debate rounds** | **Not used.** Tested; cost more, didn't help. |

Phase 4 isn't built yet. These decisions are recorded in `docs/roadmap.md`.

### 4. Does voting win, or does conformist debate win too?

**Voting wins.** Conformist debate **tied** with it but didn't beat it.

| From memory | Accuracy | Tokens per question | Wait |
|---|---|---|---|
| **Majority vote** | **75.0%** | **4,356** | **4.2 s** |
| Conformist debate, 2 rounds | 75.0% | 5,987 | 6.4 s |
| Plain debate, 2 rounds | 73.3% | 24,369 | 11.6 s |

Same accuracy, but the vote is cheaper, faster and simpler. **Conformist isn't an improvement on voting. It's a repair for debate**: it stops debate from breaking correct answers (5 broken instead of 22), which brings it back up to the vote's level. With tools, all three scored 100%.

### 5. Who votes 5 times?

**Nobody different. It's the same Judge, asked the same question 5 separate times.** Each answer counts as one vote.

| Ask # | Judge's verdict |
|---|---|
| 1 | Healthy |
| 2 | Healthy |
| 3 | Healthy |
| 4 | At risk |
| 5 | Healthy |

Result: **Healthy, with 4 out of 5 confidence.** The answers can differ because of temperature (question 2). If the case is clear, all 5 agree. If it's borderline, they split, and we know it's uncertain.

It's not five different AI models, not Bull and Bear voting, and not users voting. It's exactly what our experiment did: "Agent 1" to "Agent 5" were the same Claude model called 5 separate times.

**Two everyday comparisons:**
- **The "Regenerate" button.** You know how ChatGPT or Claude gives a slightly different answer when you click Regenerate? Imagine 5 tabs with the same question, pressing Enter in all at once, and counting the answers.
- **The weather forecast.** "70% chance of rain" often means forecasters ran the same weather model many times with tiny variations, and 7 of 10 runs showed rain. "4 out of 5 say Healthy" works the same way: confidence from counting, not guessing.

### 6. Do the 5 runs happen one after another?

No. **All 5 are sent at the same time (in parallel)**, so you wait about as long as for one: the slowest of the five.

| How | Wait |
|---|---|
| One after another | 5 × ~3 s = ~15 s |
| **In parallel (what we do)** | ~3–4 s |

Our experiment shows it: a single agent took **3.3 s** per question, a vote of five **4.2 s**. Running at the same time also means none of the five can see the others' answers, which keeps the vote fair. Debate is slower (11.6 s) because each round must wait for every agent to finish before the next round can start.

Parallel saves **time**, not **money**: you still pay for 5 calls.

### 7. Won't asking the Judge 5 times cost more?

Yes, the Judge step costs more than one call, but it stays small.

1. **One call costs a fraction of a cent.** Rough estimate: if the Judge reads ~10,000 tokens and writes ~1,000, one call is ~$0.0015, five are ~$0.0075 (under 1 cent per company), and all 12 companies are about $0.09. *(Estimates; Phase 4 will log the real numbers.)*
2. **Caching makes the repeats cheaper.** All 5 calls send the same evidence, so after the first one, the AI service can re-read it at about a tenth of the normal input price.
3. **We only pay once per company per filing.** Verdicts are saved (planned in Phase 6), and companies file new numbers about four times a year.

Compare: debate made **every agent re-read everyone, every round**, which cost 19× the tokens in our experiment, and didn't help. If we need it even cheaper, we can use 3 samples, or ask twice and only ask more when the first two disagree.

### 8. What if all 5 give the wrong answer?

**Then the vote is wrong too.** Voting only fixes one-off slips, not mistakes all five share. We saw this: on the Boeing question, from memory, **all 5 agents said "lower" and the answer was "higher"**.

That's why FinPulseAI doesn't rely on voting alone:

| Layer | What it catches |
|---|---|
| **1. Tools** | The biggest shared mistake, misremembering numbers. The Boeing question went from 0/5 to 5/5. |
| **2. Verifier (code)** | Checks every cited number against the database, and rejects the verdict even if all 5 agreed. After a limited number of retries, it shows an error instead of a wrong verdict. |
| **3. Citations** | Every claim links to the filing it came from, so a person can check. |
| **4. The 120-question test** | Run after every change, so a change that makes the AI consistently wrong gets caught before release. |

**Still not covered:** the numbers can be right and the *judgement* still wrong (all 5 say "Healthy" for a company most analysts would call risky). Code can check numbers, not opinions. So we show both the Bull and Bear cases and the confidence. Even 5/5 means "the AI is consistent", not "guaranteed right".

### 9. So are the agents useless if they can all be wrong?

No. **All five being wrong happened only in the from-memory test, and FinPulseAI never runs that way.**

| Setup | How often all 5 were wrong |
|---|---|
| From memory (no data) | It happened (e.g. Boeing, 0 out of 5) |
| **With our tools** (how FinPulseAI runs) | **Never.** Across 1,800 answers, no agent chose a wrong option. |

An agent with tools is like a student taking an open-book exam: it can still occasionally misread something (that's what the code check is for), but it isn't guessing. The agents do the slow work, finding the numbers and writing the explanation, and the code double-checks them. No system is perfect, and a human analyst can be wrong too. The goal is that wrong answers are rare, caught, or clearly labelled as uncertain.

### 10. Isn't 75% far too low for finance?

**Yes, 75% would be unacceptable for finance. But it isn't our product's number.** It's the from-memory test, which we ran to show how bad guessing is.

| Test | Score |
|---|---|
| From memory (no data) | 72–75% |
| **With our tools** (how FinPulseAI runs) | **100%** easy, **99.3%** hard |

It's worse than it sounds: many easy questions have only 2 options, so a coin flip gets about 50%. From memory, the AI was only about 22 points better than a coin flip. **That's the lesson: never let an AI answer finance questions from memory.** Make it look up the real numbers, which is exactly what FinPulseAI's data layer and tools do.

### 11. Why does the demo show "cut off" for some agents on the hard set?

On two hard questions (q43 and q48), Agent 5 ran out of space. The run allowed at most **2,000 tokens** per reply, and the agent was still writing its comparison table when it hit the limit, so it never reached its final answer. It wasn't wrong; it just didn't vote.

- The group was still right: the vote was 4–0.
- In the debate rounds, the same agent answered correctly.
- We raised the limit to 6,000 for later runs.
- We didn't patch the saved results. The later rounds were built on the original answers, so swapping in new ones would mix two different setups.

The demo page labels these as "✂️ cut off (no final answer)". It's actually a good example of voting covering a one-off failure.

### 12. Why is there no "hard set, from memory" result?

We ran it, but with the 2,000-token limit. Many from-memory answers on the hard set were cut off before the final answer, so the scores measured the length limit, not the AI's knowledge. We dropped that run rather than spend more re-running it. It's listed as a limitation (section 10).

---

## 13. One-sentence summary

> Having several AI agents argue didn't produce better answers than simply letting them vote, and letting a single agent look up the real data mattered far more than either, so FinPulseAI will vote instead of debate and will always ground its answers in the data.
