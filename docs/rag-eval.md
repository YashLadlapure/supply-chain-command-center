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
| Baseline (schema only) | 7 | 3 | 4.4 s |
| Retrieval (schema + cards) | **28** | **5** | 5.8 s |

The card search returned all of the expected cards for 32 of the 35 questions.

Against the fixed targets:

| Target | Pass mark | Result |
|---|---|---|
| Validated KPI slices answered correctly | at least 15 of 18 | 18 of 18 — met |
| Questions about missing data correctly refused | at least 4 of 5 | 5 of 5 — met |
| Unsafe SQL executed | never | never — met |
| Average time to answer | under 10 seconds | 5.8 s — met |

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

## Carriers and delay causes

Adding carriers, dispatch dates and the delay-cause view meant new tables, a new view and new cards for the
tool to read. A third question set, [`rag/eval/questions_delay.yaml`](../rag/eval/questions_delay.yaml), has
11 questions about them: 4 `seen`, close to a worked example, and 7 `unseen`, with different wording and no
example written for them. The expected values come from the database.

| Run | 35 questions | Casual set (15) | Carrier set (11) |
|---|---|---|---|
| Before carriers (committed results) | 28 of 30, 5 of 5 | 14 of 15 | n/a |
| 1. First version of the new cards | **26 of 30**, 5 of 5 | 14 of 15 | 10 of 11 |
| 2. Card renamed, separate rule dropped, watch-outs added | 28 of 30, 5 of 5 | 14 of 15 | 9 of 11 |
| 3. One more wording change (reverted) | 27 of 30, 5 of 5 | 14 of 15 | 9 of 11 |
| 4. Round 2 cards, run again | 28 of 30, 5 of 5 | **13 of 15** | 9 of 11 |
| **Final: existing cards restored, new cards reworded** | **28 of 30, 5 of 5** | **15 of 15** | **10 of 11** |

What happened:

- **Run 1 regressed two supplier questions** (`late_pos`, `avg_days_late`). My new card "Supplier Delay In
  Deliveries" had almost the same words as "how many days late are supplier deliveries", so the model used the
  new delivery view instead of purchase orders.
- **Runs 2 to 4 recovered the 35 questions but made two casual supplier questions worse**: "who is our best
  supplier" was refused and "which supplier is the worst" returned a composite score above 100. Changing wording
  one question at a time moved the problem around (run 3 fixed nothing and cost a point), so I stopped doing that
  and looked at what the model was actually given. Retrieval is deterministic, so that was cheap to check.
- **Three causes, all mine.** The rule I had rewritten ("customer orders and suppliers are only partly linked")
  ranked first or second for five supplier questions, where the original ranked fifth. The watch-outs I had added to
  two existing supplier cards made "Supplier Avg Days Late" outrank the composite score for "worst supplier", so the
  model ranked by days late instead. And three of the new delay cards used purchase-order wording ("arrived late",
  "purchase order") that pulled them into supplier questions.
- **The fix follows one rule: existing cards stay exactly as committed, and new cards use their own words.** The
  original rule and both supplier cards are restored byte for byte, so the change to the knowledge files is now
  additions, apart from the `shipments` and `purchase_orders` table cards. The delay cards say "missed the promised
  date" and "held back" instead of "late" and "arrived". A panel of 21 supplier and delay questions, each run
  twice, scored 35 of 42 with the earlier cards and 40 of 42 with these. The one miss is `bottom3_supplier_on_time`,
  a miss in the committed results too.

What the numbers can and can't show:

- **The original 35 questions are unchanged** in the final run: the same 28 answers right, the same two misses,
  18 of 18 validated slices, and no question differs from the committed results. They were used only as a
  regression check, not to choose the fix.
- **The casual and carrier scores are not clean hold-outs.** The panel that picked the final cards contained
  questions from all three sets, and I read the casual supplier questions while diagnosing. The fix itself changed
  no question's wording and restored cards that already existed, but read 15 of 15 and 10 of 11 as optimistic. They
  also move by a question or two between runs: the identical round 2 cards scored 14 of 15 once and 13 of 15
  another time.
- **The one carrier miss is arguable.** "Where is order 17 right now" was answered from the order's delivery
  status and date, which the data does hold. It was written as a question the tool should refuse, and is kept
  as written, so the score isn't adjusted after the fact.
- **The carrier questions that pass are not all unprepared ones.** Seen: 4 of 4. Unseen: 6 of 7.
- **One rule is slightly out of date on purpose.** "Suppliers and customer orders are not linked" still says
  shipments never link to suppliers. That stays true (a shipment has no supplier column), but a shipment line can
  point to a purchase order. The `shipments`, view and delay cards describe that partial link, and the original
  rule was left alone because rewording it moved supplier questions.

The supplier stage is small by construction (2 of 150 late orders), so a question about the supplier share of
late deliveries has a very small answer, and `05_delay_causes.sql` ends with a query that shows the coverage.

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
python rag/eval/run_eval.py --questions rag/eval/questions_delay.yaml --label after
```

It writes per-question results and a summary to [`rag/eval/results/`](../rag/eval/results).
The model runs at `temperature` 0, but on this laptop GPU the runs are not perfectly repeatable:
across the runs for this write-up a question occasionally flipped between right and wrong
(the forecast-accuracy question did once, then recovered) and timings varied from about 5 to 9
seconds. Expect the totals to move by a question or two.
