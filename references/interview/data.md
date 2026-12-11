# Data interview bank and rubric

Generalised question bank for data analyst, data scientist, data engineer and machine
learning engineer roles. Pick the track the JD matches. Levels: J = junior (0–2 years),
M = mid (2–5), S = senior (5+). Behavioural questions are in `behavioral.md`.

## Contents

1. Typical loops by track
2. Question bank by topic
3. Case and take-home tasks
4. Scoring rubric

## 1. Typical loops by track

- **Data analyst:** SQL test → Excel or BI exercise → business case → stakeholder round.
- **Data scientist:** SQL and Python → statistics and experimentation → ML concepts →
  product case → behavioural.
- **Data engineer:** SQL and Python coding → data modelling → pipeline or system design →
  behavioural.
- **ML engineer:** coding → ML fundamentals → ML system design → behavioural.

## 2. Question bank by topic

**SQL (all tracks)**
- (J) Joins (inner, left, anti-join); GROUP BY with HAVING; NULL handling.
- (J/M) Window functions: running totals, `ROW_NUMBER` for top N per group, `LAG` for period-over-period change.
- (M) Retention or cohort query; funnel conversion query; deduplicating events.
- (M) Query performance: indexes, partitions, avoiding SELECT * on large tables.

**Statistics and experimentation (analyst, scientist)**
- (J) Mean vs median; variance; distributions; correlation vs causation.
- (M) Hypothesis tests, p-values, confidence intervals, statistical power and sample size.
- (M) Design an A/B test: metric choice, randomisation unit, duration, guardrail metrics.
- (S) Pitfalls: peeking, multiple comparisons, novelty effects, Simpson's paradox, network effects.

**Python and data wrangling**
- (J) pandas: groupby, merge, pivot, missing values.
- (M) Vectorisation vs loops; memory with large files; reading data in chunks.

**Machine learning (scientist, ML engineer)**
- (J) Supervised vs unsupervised; train, validation and test splits; overfitting.
- (M) Bias–variance trade-off; regularisation; cross-validation.
- (M) Metrics: precision, recall, F1, ROC-AUC, PR-AUC; choosing one for imbalanced classes.
- (M) Feature engineering and data leakage.
- (M/S) Tree ensembles vs linear models vs neural networks; interpretability.
- (S) LLM applications: retrieval-augmented generation, evaluation, cost and latency trade-offs.

**Data engineering**
- (J/M) Batch vs streaming; ETL vs ELT.
- (M) Data modelling: star schema, facts and dimensions, slowly changing dimensions.
- (M) Orchestration (Airflow, Dagster), idempotent and backfillable jobs, data-quality checks.
- (S) Lakehouse formats (Parquet, Delta, Iceberg), partitioning, cost control.

**ML system design (S)**
- Design a recommendation system for a feed or shop.
- Design fraud or spam detection with delayed labels.
- Design model monitoring: data drift, performance decay, retraining triggers, rollback.

**Product and business sense (analyst, scientist)**
- A key metric dropped 10% week over week. How do you investigate?
- How would you measure the success of a new feature?
- Define a north-star metric for a marketplace and its counter-metrics.

## 3. Case and take-home tasks

- Clean a messy dataset, answer three business questions and present the findings.
- Build a baseline model, justify the metric, and explain the next steps.
- Design and build a small pipeline with tests and data-quality checks.

## 4. Scoring rubric

Score 1–4 per dimension (1 weak, 2 developing, 3 solid, 4 strong).

| Dimension | What "3 – solid" looks like |
|---|---|
| SQL and coding | Correct, readable queries and code; handles NULLs, duplicates and edge cases |
| Statistical reasoning | Right test or method; states assumptions and limitations |
| ML or pipeline depth | Sound choices for the track; explains trade-offs and failure modes |
| Business sense | Ties analysis to a decision and a metric; prioritises |
| Communication | Explains results simply; uses visuals or summaries appropriately |
| Rigour | Checks data quality, avoids leakage, validates results |

Interview-ready: average 3.0 or more, with no dimension below 2.
