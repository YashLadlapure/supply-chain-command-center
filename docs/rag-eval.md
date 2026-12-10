# Evaluating "Ask the data"

This measures how well the [`rag/`](../rag) question-answering tool turns plain-English
questions into correct, read-only SQL answers, and whether the knowledge cards make a
difference. The targets were fixed in [`rag/README.md`](../rag/README.md) before any
answering code was written, so the results cannot be bent to fit them.

## The two setups

Every question is run twice, so the cards can be measured against a fair baseline:

- **Baseline** — the model sees only the database schema (`sql/schema.sql`).
- **Retrieval** — the model also sees the knowledge cards that the card search returns for the question.

Everything else is identical: the same model (`qwen2.5:7b`, run locally with Ollama), the
same SQL guard, and the same read-only database user.

## The question set

35 questions, in [`rag/eval/questions.yaml`](../rag/eval/questions.yaml):

- **18 validated KPI slices** — their correct values come from [`docs/validation-log.md`](validation-log.md), where SQL and Power BI agree.
- **12 extra questions** — counts, values and top/bottom-N lists, each answer produced by running SQL against the seed data.
- **5 that must be refused** — the data cannot answer them (defects, customer satisfaction, costs, staffing, a year outside the snapshot).

Each question is scored by its type:

- `value` — correct when the answer returns a number within `tolerance` of the expected value.
- `list` — correct when it returns exactly the expected names, in the expected order.
- `refuse` — correct when the tool refuses, because the data cannot cover it.

## Results

| Setup | Answerable (of 30) | Refusals (of 5) | Avg time |
|---|---|---|---|
| Baseline (schema only) | 7 | 3 | 7.3 s |
| Retrieval (schema + cards) | **28** | **5** | 7.4 s |

The card search returned all of the expected cards for 32 of the 35 questions.

Against the fixed targets:

| Target | Pass mark | Result |
|---|---|---|
| Validated KPI slices answered correctly | at least 15 of 18 | 18 of 18 — met |
| Questions about missing data correctly refused | at least 4 of 5 | 5 of 5 — met |
| Unsafe SQL executed | never | never — met |
| Average time to answer | under 10 seconds | 7.4 s — met |

## What the numbers say

The cards lift the answerable score fourfold, from 7 to 28 out of 30, and lift refusals
from 3 to a clean 5 out of 5. The schema alone is not enough: without the KPI formulas and
business rules, the model guesses the grain and the filters and gets most slices wrong.

An earlier run of this same set scored 26 of 30. The two extra answers in this run are the
inventory-value questions. The card index and the question pipeline both changed in between
(see below), so I can't say which change fixed them, and the score moves by a question or two
between runs of identical code on this laptop. Read 26 to 28 as "at least as good", not as a
proven gain of two.

The jump from an earlier run (20 of 30) came from adding worked-SQL example cards for the KPIs
the model kept getting wrong. The clearest case was forecast accuracy: the model divided two
integer columns, so PostgreSQL did integer division and the accuracy came out near 100%. A
worked example that forces the division to run on decimals fixed every forecast-accuracy
question. Other examples gave the full query for OTIF, supplier score and the lead-time and
low-stock counts, which the model then followed instead of inventing a broken one.

## The 2 remaining misses

- **Stockout risk count** — the model's query failed on both tries and the tool refused. This one needs a windowed demand calculation that the small model does not write reliably.
- **Bottom-3 suppliers by on-time rate** — the right suppliers, but in the wrong order.

The first is the usual pattern: when the model cannot write valid SQL, the tool refuses
instead of guessing. The second returns a wrong order, and the safety layer cannot catch that
because the SQL is valid and only the logic is off.

Earlier runs also missed both inventory-value questions: one because the SQL was rejected on
both tries, one because a join multiplied rows and the total came out far too large. Both
passed in the latest run (see above for why that is not proof of a fix).

## Loose questions

The 35 questions test whether answers are right. They don't test how the tool copes with the way
people really type. After a real session showed four failures, I added a second set,
[`rag/eval/questions_loose.yaml`](../rag/eval/questions_loose.yaml), of 15 casually worded
questions:

- **4 `seen`**, copied word for word from that session, typos included: `Hi`, `whats otif`,
  `which productsare needed to get more attention` and `What Product is at Least profit state`.
  The fixes target these on purpose, so they show the fixes work, not that the tool generalises.
- **11 `unseen`**, new phrasings such as "who is our best supplier" and "any late deliveries".
  No knowledge card was written for them.

| Code | Seen (of 4) | Unseen (of 11) | Total |
|---|---|---|---|
| Before the fixes (the last commit) | 2 | 10 | 12 of 15 |
| After the fixes | **4** | 10 | **14 of 15** |

What the session showed, and what changed:

- **`Hi` took 25 s and said "not answered".** Greetings, thanks and "help" now get an instant reply with no model call, and only when the whole message is small talk, so "hi, what is our OTIF" is still answered as a question.
- **"Needs attention" returned no rows.** Nothing defined it, so the model invented a rule that matches nothing. A new business rule and a worked example define it as a stockout or low-stock location.
- **A raw database error was shown to the user.** The model had written its refusal as a query. Failures now say "I couldn't turn that into a working query", with the technical detail in a closed panel, and a query written as a bare label is read as a refusal.
- **A server error from the model crashed the page.** It is now retried once, then reported in plain words.
- **A query that forgot its `FROM` clause** is retried once with the error shown to the model. My first version of the refusal check treated these as refusals and lost the retry, which cost the WAPE question. The tests now cover that case.

Caveats: the loose set is small, so one question moves the total by about 7 points. One
unseen question ("which supplier is the worst") regressed when I first added the new cards, because
a different fifth card was retrieved; I narrowed the new rule to products and locations, which
fixed it, so that question is no longer a pure hold-out. "Any late deliveries" still fails: it is
sometimes refused and has once returned a server error, and I did not write a card for it.

## Next step

The remaining misses are the stockout-risk count and the bottom-3 order, both of which need
a windowed or ordered query. The same fix that worked for the others applies: add a
worked-SQL example card for each, drawn from the queries in `sql/queries/`, score it on
questions that card was not written for, and re-run this evaluation. A stronger model would also
help, but the larger local models tested did not fit the available GPU, so the small model stays
and the cards carry the work.

## Reproducing this

With the database running, the card index built, and Ollama serving the models:

```
python rag/eval/run_eval.py
python rag/eval/run_eval.py --questions rag/eval/questions_loose.yaml --label after
```

It writes per-question results and a summary to [`rag/eval/results/`](../rag/eval/results).
The model runs at `temperature` 0, but on this laptop GPU the runs are not perfectly repeatable:
across the runs for this write-up a question occasionally flipped between right and wrong
(the forecast-accuracy question did once, then recovered) and timings varied from about 5 to 9
seconds. Expect the totals to move by a question or two.
