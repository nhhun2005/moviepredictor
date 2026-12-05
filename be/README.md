# Movie Predictor Inference Backend

A lightweight FastAPI and Scikit-learn Machine Learning inference service that performs two independent predictions for a movie:

1. **Revenue Prediction (Model A)**: Inflation-adjusted box office revenue in USD (2010 reference year), obtained by applying `numpy.expm1` once to the predicted `log_revenue_adj`.
2. **Hot Movie Classification (Model B)**: Binary classification (`is_hot`) and probability (`hot_probability`) predicting whether `revenue_adj >= 75th percentile` in a centered five-year release window (`±2` years, inclusive of ties).

Both models receive the exact same 28-feature input `pandas.DataFrame`. Model B does not consume Model A's output, and `is_hot` is never derived from `predicted_revenue`.

### Building features directly from a request

The canonical implementation is `app/ml/feature_builder.py` (this repository uses the `app` package, not a top-level `be/ml` package). Supply the loaded `DirectorHistoryService` to build directly from a validated request:

```python
builder = FeatureBuilder(schema, model_info, director_history=history_service)
features = builder.build_features(prediction_request)
```

The lookup uses the original director name and strictly earlier release years before mapping unknown categorical names to `other`. Explicit `builder.build_features(request, history_stats)` remains supported for existing callers. The output follows `model_info["features"]` order; no release year, target values, or frontend display fields are included.

---

## Architecture

Layered monolith separating HTTP routing, schema validation, feature transformation, director history lookup, artifact loading, and inference:

```text
HTTP Request
    ↓
API Router (synchronous routes)
    ↓
Pydantic Validation (PredictionRequest)
    ↓
Prediction Service
    ↓
Feature Builder
    ├── Categorical Mapping (company_top, director_top, actor_top; fallback "other")
    ├── Budget Transformation (log1p(budget_adj))
    ├── Genre Multi-Hot Encoding (schema-driven genre_* columns)
    └── Director History Service (dir_prior_n, dir_prior_mean_logrev)
    ↓
Single-row Pandas DataFrame (28 ordered features)
    ├── Revenue Model (Pipeline -> ColumnTransformer + TransformedTargetRegressor(RandomForestRegressor))
    └── Hot Model (Pipeline -> ColumnTransformer + RandomForestClassifier)
    ↓
PredictionResponse
```

---

## Technology Stack & Pinned Versions

Tested runtime environment (`Python 3.12.16`):

| Package | Version |
| --- | --- |
| `fastapi` | `0.115.12` |
| `uvicorn` | `0.34.2` |
| `pydantic` | `2.11.5` |
| `pydantic-settings` | `2.9.1` |
| `scikit-learn` | `1.6.1` |
| `numpy` | `2.2.6` |
| `scipy` | `1.15.3` |
| `pandas` | `2.2.3` |
| `joblib` | `1.4.2` |
| `threadpoolctl` | `3.6.0` |

Development / test dependencies (`requirements-dev.txt`):

| Package | Version |
| --- | --- |
| `pytest` | `8.3.5` |
| `httpx` | `0.28.1` |

---

## Project Structure

```text
be/
├── app/
│   ├── __init__.py
│   ├── main.py                       # create_app() factory, lifespan, CORS, logging
│   ├── config.py                     # Pydantic Settings rooted at be/
│   ├── routers/
│   │   ├── __init__.py
│   │   ├── health.py                 # GET /health, GET /ready
│   │   ├── metadata.py               # GET /api/v1/metadata
│   │   └── prediction.py             # POST /api/v1/predictions
│   ├── schemas/
│   │   ├── __init__.py
│   │   └── prediction.py             # Request/Response/Metadata Pydantic schemas
│   ├── services/
│   │   ├── __init__.py
│   │   ├── director_history_service.py
│   │   └── prediction_service.py
│   └── ml/
│       ├── __init__.py
│       ├── feature_builder.py
│       └── model_loader.py
├── models/                           # Pre-trained artifacts (mounted ro in Docker)
├── data/                             # movies_clean.csv (mounted ro in Docker)
├── tests/
│   ├── conftest.py
│   ├── test_feature_builder.py
│   ├── test_director_history.py
│   ├── test_model_loader.py
│   ├── test_prediction_api.py
│   └── test_model_integration.py
├── requirements.txt
├── requirements-dev.txt
├── Dockerfile
├── .dockerignore
├── .gitignore
├── .env.example
└── README.md
```

---

## Required Artifacts & Inspection Facts

The backend validates these five required files once during FastAPI lifespan startup:

- `models/revenue_model_final_director_history.pkl`
  - `Pipeline(steps=[('pre', ColumnTransformer(...)), ('model', TransformedTargetRegressor(regressor=RandomForestRegressor(n_estimators=400, n_jobs=-1, ...), transformer=StandardScaler()))])`
- `models/hot_model_final_director_history.pkl`
  - `Pipeline(steps=[('pre', ColumnTransformer(...)), ('model', RandomForestClassifier(n_estimators=400, n_jobs=-1, class_weight='balanced', ...))])`
  - Binary `classes_`: `[0, 1]`
- `models/model_info_director_history.json`
  - `tag`: `"director_history"`, `best_regression`: `"RF"`, `best_classification`: `"RF"`, `features`: 28 ordered columns
- `models/schema.json`
  - 26 base features (`feature_columns`, excluding the 2 director history features), categorical vocabularies (`companies`, `directors`, `actors`, `genres`), `release_month` `[1..12]`, observed ranges (`runtime_range`: `[26, 338]`, `budget_adj_range_usd`: `[6310.011496, 425000000.0]`), and `hot_definition`.
- `data/movies_clean.csv`
  - 3,819 rows (`train`: 3,316, `test`: 503), fallback training mean `log_revenue_adj`: `17.63736743350107`.

### Why `data/movies_clean.csv` Is Required (and Only 4 Columns Are Loaded)

The `director_history` model variant depends on two dynamic runtime features computed from prior movies by the requested director:

- `dir_prior_n`: Number of historical movies by `director` strictly before `release_year` (`release_year < query_year`, excluding `"unknown"`), across all eligible dataset splits (`train` and `test`). Uses the original `director` string (not the mapped `director_top` top-30 bucket).
- `dir_prior_mean_logrev`: Mean `log_revenue_adj` of those prior movies, or the training-split (`split == "train"`) fallback mean when no prior movies exist or `director == "unknown"`.

At startup, `DirectorHistoryService` reads **only** the four required columns (`director_main`, `release_year`, `log_revenue_adj`, `split`) via `pd.read_csv(..., usecols=...)` and keeps them in memory. Prediction requests use that snapshot. Training data management uses a separate PostgreSQL connection.

### Training data

Run `docker compose up -d --build` from the repo root, or set `DATABASE_URL` when running the API outside Docker. On startup, the API imports `DATASET_PATH` into `movies_clean`, preserving the source splits, and imports any available `tmdb_content.csv` and `movielens_links_matched.csv` beside it. Imports are transactional and recorded per dataset in `training_imports`.

- `POST /api/v1/training/movies` accepts the prediction input fields plus `title` and actual `revenue_adj` (2010 USD). It returns the local row ID. API clients may supply a stable UUID as `request_id` to safely retry the same submission. The backend generates log values, categorical buckets and genre indicators. It computes the new HOT label at insertion using the 75th percentile of known movies released within ±2 years, including the new movie. Historical labels stay as imported.
- `GET /api/v1/training/movies.csv` returns `movies_train.csv` with the original cleaned dataset columns and every row marked `train`. Optional source metadata such as votes and overview is blank for manually entered movies. Generate the two director-history features during retraining, as with the original clean dataset.

---

## Model Input Contract

Ordered 28 features from `models/model_info_director_history.json`:

1. Categorical (`4`): `company_top`, `director_top`, `actor_top`, `release_month`
2. Numerical (`4`): `log_budget_adj`, `runtime`, `dir_prior_n`, `dir_prior_mean_logrev`
3. Genre Multi-Hot (`20`): `genre_Action`, `genre_Adventure`, `genre_Animation`, `genre_Comedy`, `genre_Crime`, `genre_Documentary`, `genre_Drama`, `genre_Family`, `genre_Fantasy`, `genre_Foreign`, `genre_History`, `genre_Horror`, `genre_Music`, `genre_Mystery`, `genre_Romance`, `genre_Science_Fiction`, `genre_TV_Movie`, `genre_Thriller`, `genre_War`, `genre_Western`

All preprocessing (`OneHotEncoder(handle_unknown='ignore')`, `StandardScaler`, `TransformedTargetRegressor`) lives inside the serialized Scikit-learn pipelines and is never duplicated in application code. `release_year` is used solely for director history filtering and is never passed into either model.

---

## Local Setup & Startup

Create a `.env` file if custom settings are needed (see `.env.example`):

```dotenv
APP_ENV=development
MODEL_DIR=models
DATASET_PATH=data/movies_clean.csv
MODEL_TAG=director_history
LOG_LEVEL=INFO
CORS_ORIGINS=[]
```

Relative `MODEL_DIR` and `DATASET_PATH` paths are resolved against `be/` regardless of the working directory.

Install dependencies using **Python 3.12** explicitly (if the host default is Python 3.14, it is incompatible with the pinned runtime and ML packages):

```bash
cd be
python3.12 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
```

Start the API server with a single Uvicorn worker:

```bash
cd be
.venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 1
```

Swagger UI is available at `http://localhost:8000/docs`.

---

## API Documentation

- `GET /health`: Application liveness (`200 {"status": "ok"}`). Remains `200` even if inference readiness is degraded.
- `GET /ready`: Inference readiness (`200 {"status": "ready"}` when artifacts are loaded and validated; `503` if unavailable, after an inference integrity failure, or after an unexpected internal inference error).
- `GET /api/v1/metadata`: Exposes `companies`, `directors` (union of schema vocabulary and historical `director_main` names excluding `"unknown"`), `actors`, `genres`, `release_months`, observed `runtime_range`, observed `budget_adj_range_usd`, `budget_currency` (`"USD"`), `budget_reference_year` (`2010`), `hot_definition`, and informational `notes`. Observed ranges are informational only and are not enforced as validation limits.
- `POST /api/v1/predictions`: Validates `PredictionRequest` (strict positive integers for `runtime`, `release_year`, `release_month` `1..12`, rejecting booleans, floats, and numeric strings; finite `budget_adj > 0` rejecting booleans; stripped non-empty strings; schema-validated deduplicated `genres`), computes features + director history, and runs independent inference on both models.
  - Status codes: `200` (success), `422` (invalid input / non-finite JSON values / unsupported genre), `503` (service unavailable / integrity failure), `500` (unexpected internal error without stack trace exposure).
  - Failure & recovery: Both an inference integrity failure (`503`) and an unexpected internal inference error (`500`) mark the service unready (`app.state.ready = False`), causing subsequent `/ready`, `/api/v1/metadata`, and `/api/v1/predictions` calls to return `503`. Restart the server process/container to reload artifacts and recover readiness.

### Sample `curl` Request

```bash
curl -X POST "http://localhost:8000/api/v1/predictions" \
  -H "Content-Type: application/json" \
  -d '{
    "company": "Warner Bros.",
    "director": "Christopher Nolan",
    "actor": "Christian Bale",
    "budget_adj": 150000000,
    "runtime": 120,
    "release_month": 6,
    "release_year": 2027,
    "genres": ["Action", "Adventure"]
  }'
```

---

## Running Tests

Run the full unit and real-model integration test suite from `be/`:

```bash
cd be
.venv/bin/python -m pytest -v
```

Note: Passing the real-model integration parity tests verifies artifact loading, preprocessing, and inference pipeline parity; it does not measure predictive accuracy.

---

## Docker Build & Run

The `Dockerfile` uses `python:3.12-slim`, copies only `requirements.txt` and `app/`, runs as non-root UID `10001`, exposes port `8000`, and starts one Uvicorn worker. Model files and datasets are **not** bundled into the image and must be mounted read-only at runtime.

Build:

```bash
cd be
docker build -t moviepredictor-be:latest .
```

Run with read-only volume mounts:

```bash
cd be
docker run --rm -p 8000:8000 \
  -v "$(pwd)/models:/app/models:ro" \
  -v "$(pwd)/data:/app/data:ro" \
  moviepredictor-be:latest
```

---

## Model Compatibility & CPU Behavior Limitations

- **Training environment uncertainty**: The serialized `.pkl` artifacts embed `scikit-learn==1.6.1`, which matches the pinned runtime version. However, the original training Python, NumPy, and SciPy versions are not recorded in `model_info_director_history.json` or `schema.json`. Scikit-learn `InconsistentVersionWarning` warnings are **never** suppressed so any future version drift remains visible in logs.
- **CPU thread usage (`n_jobs=-1`)**: Both serialized Random Forest estimators (400 trees each) preserve their original `n_jobs=-1` setting without modification. On multi-core hosts or shared containers, each inference call can spawn parallel worker threads across available CPU cores. If thread contention occurs in production, constrain BLAS/OpenMP threads via container environment variables (e.g., `-e OMP_NUM_THREADS=2 -e OPENBLAS_NUM_THREADS=2` or `--cpus` limits) without altering the serialized model parameters, and keep `--workers 1`.
- **Budget scale**: `budget_adj` must be supplied already inflation-adjusted in USD (reference year `2010`); automatic CPI conversion is intentionally not performed.
