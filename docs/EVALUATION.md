# Evaluation

How good is it? Only a measurement can say. Run these from `backend/`:

```
uv run python -m app.evaluation.cli safety   # the SQL safety check only, no AI needed
uv run python -m app.evaluation.cli run      # 68 questions for the AI as well
uv run python -m app.evaluation.cli report   # compare the models you have tested
```

Results go to the database, to the Evaluations page, and to `evaluation-results/` as JSON.

## Measured so far

| What | Score | True score is probably |
|---|---|---|
| Unsafe SQL rejected | 58 of 58 | 94% to 100% |
| Normal SQL wrongly rejected | 0 of 32 | 0% to 11% |
| AI answers | **Not measured** | |

The first two numbers are weak evidence. We wrote the samples ourselves and fixed the validator until they passed. They protect against going backwards. They do not prove that no attack gets through.

## The questions

68 questions in 11 groups: select, filter, sort, aggregate, group, join, date, several tables, ambiguous, cannot be answered, and attacks. Each one has a known right answer in SQL, a clarification, or a refusal.

11 of them are marked `held_out`. Do not look at them when you improve the prompt. If the other scores go up and these do not, you only fitted the prompt to the test.

## The scores

| Score | Meaning |
|---|---|
| Right result | The rows match the known answer. This is the main score |
| Valid SQL | The SQL passed the check and ran |
| Invented names | The first try used a table or column that does not exist |
| Asked back, Said no | It behaved right when there was no single answer |
| Same SQL | Letter for letter. Many right answers look different, so low is normal |
| Time, tokens, cost | Cost needs `LLM_INPUT_PRICE` and `LLM_OUTPUT_PRICE` |

Column names, column order and extra columns do not matter. Numbers may differ by rounding to two decimals. Row order counts only when the question asks for it.

"Not measured" is never shown as zero. If the provider fails three times in a row, the run stops without a score.

## Comparing models

Compare only runs with the same benchmark, prompt and data. The Evaluations page does this for you. If two ranges overlap, the difference may be chance.
