# H&M Personalised Fashion Recommender

> 🚧 **Work in progress.** Phases 1 (problem, validation and metrics) and 2 (EDA) are closed; Phase 3 (evaluation and baselines) is under way.

For every customer, recommend the **12 articles they are most likely to buy in the next 7 days**, using H&M's real purchase history: **31.8M transactions, 1.37M customers and 105K articles** (Sep 2018 – Sep 2020).

**Stack:** Python · SQL · PostgreSQL on AWS RDS · AWS S3 · IAM · pandas · psycopg 3 · boto3

**Project website (in Spanish), updated phase by phase:** <https://musero55.github.io/hm-retail-recomender/>

Detailed documentation, in Spanish, lives in [`docs/`](docs/).

## The business problem

Each customer only sees a tiny part of a 105K-article catalogue, and what isn't shown isn't sold. The output is a weekly personalised selection: for example, an email to Fashion News subscribers (~35% of customers) or a "For you" section in the app. The same model serves both channels.

Why 7 days and 12 articles: fashion moves fast, 12 items fit in an email or a carousel, so results can be compared with a public reference.

## Formulation

- **Implicit feedback:** there are only purchases, no ratings or clicks. "Didn't buy" doesn't mean "doesn't like": the customer probably never saw it.
- **Ranking problem:** an ordered list of 12 articles per customer.
- **Hit:** an article in the list that the customer bought that week (distinct articles).

## Validation without leakage

```
──────────── training ─────────────┬─── validation ───┬───── test ──────┐
2018-09-20 ……………………… 2020-09-08  │  09-09 → 09-15   │  09-16 → 09-22  │
                                   │  (compare)       │  (once, at end) │
```

- Wednesday-to-Tuesday weeks, aligned with the last day of the dataset, so every week has 7 days and no data is lost.
- Never a random split or k-fold: the model would learn from the future.
- Every feature (popularity, recency, price…) is computed only with data before the cut-off date.
- **Technical barrier for the test week:** analysis runs through a read-only user (`hm_analyst`) on a `transactions_dev` view that excludes it, so the test week can't be looked at by accident.

## Metrics

| Metric | What it measures |
|---|---|
| **MAP@12** (main) | hits and their position in the list |
| Recall@12 | share of the purchases that appear in the 12 |
| HitRate@12 | % of customers with at least one hit |
| Coverage | % of the catalogue that gets recommended |

What matters is the improvement over the baselines, not the absolute value. Only customers who buy in the evaluated week are scored.

## Data infrastructure on AWS

- Raw CSV files in **S3**, with access managed through **IAM**.
- **PostgreSQL on RDS** with integer surrogate keys and indexes designed for recommendation queries, created after the load.
- Batch loading streamed from S3, idempotent for the dimension tables, with protection against an accidental full reload.
- Exploration runs as SQL aggregations inside PostgreSQL; only the results come into pandas.

Every technical decision is recorded in [`docs/ADR.md`](docs/ADR.md) (19 architecture decision records).

## Roadmap

- [x] Data infrastructure on AWS (S3, RDS, IAM) and load pipeline
- [x] Phase 1: business problem, temporal validation and metrics
- [x] Phase 2: exploratory data analysis ([summary](docs/fase2_eda.md))
- [ ] Phase 3: evaluation (`construir(fecha_corte)`, MAP@12) and baselines: popularity and repurchase *(in progress)*
- [ ] Candidate generation and a LightGBM LambdaRank ranker
- [ ] Evaluation against the baselines and error analysis

## Repository layout

| Path | Contents |
|---|---|
| `docs/` | ADRs, problem definition (`fase1_problema.md`), EDA summary (`fase2_eda.md`), data dictionary, assumptions and risks |
| `sql/` | Schema, post-load indexes and the read-only dev access |
| `src/` | Configuration, reproducibility (fixed seed) and `db/` (connection, S3 loader, dev access setup) |
| `notebooks/` | `00_table_exploration` (first look at the data), `01_eda_temporal` (time-based EDA), `02_eda_clientes` (customer history and repurchase), `03_baselines` (evaluation and baselines) |

## Known limitations

- `price` is normalised and is the price paid in each transaction: there are no euros, margins or list prices, so real ROI can't be computed.
- An offline hit doesn't prove the recommendation caused the sale. Measuring real impact would need an A/B test in production (a control group without recommendations).
- `customers.csv` is a final snapshot, which introduces a slight leakage; it is documented as a limitation.

## Data

[H&M Personalized Fashion Recommendations](https://www.kaggle.com/competitions/h-and-m-personalized-fashion-recommendations) (Kaggle). The data is not included in this repository.

## Setup

```bash
pip install -r requirements.txt
cp .env.example .env   # database and S3 connection settings
```
