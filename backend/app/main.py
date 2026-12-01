import json
import re
from contextlib import asynccontextmanager
from io import BytesIO
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import Body, Depends, FastAPI, File, HTTPException, Query, Response, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import datasets as ds
from app.ai_service import ask_groq, generate_dashboard_insights
from app.auth import current_user, router as auth_router
from app.cleaning import _validate_operations, clean_dataframe
from app.codegen import generate_cleaning_code
from app.config import settings
from app.dashboard_builder import build_dashboard_data
from app.data_analysis import build_dataset_context, explain_change, run_query
from app.db import create_all_tables, get_db
from app.exporter import build_csv_bytes, build_excel_bytes
from app.file_loader import SUPPORTED_EXTENSIONS, LoadError, load_dataframe
from app.models import Dataset, Recipe, SavedChart, User, as_utc, utcnow
from app.profiling import profile_dataframe
from app.quality import check_data_quality
from app.report_pdf import build_pdf_report
from app.trust import build_cleaning_report
from app.visualization import build_custom_chart, build_visualization_data


# --------------------------------------------------
# 1. Settings and request models
# --------------------------------------------------

NON_NEGATIVE_COLUMNS = ["customer_age", "quantity"]

SAMPLE_FILENAME = "datalens_sample_sales.csv"
SAMPLE_PATH = Path(__file__).resolve().parent / "sample_data" / SAMPLE_FILENAME

ROLE_KEYS = {
    "revenue", "quantity", "order_id", "product",
    "returned", "discount", "customer", "date",
}

MAX_SAVED_CHARTS_PER_DATASET = 30
MAX_RECIPES_PER_USER = 50
MAX_JSON_BYTES = 300_000
UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


class QuestionRequest(BaseModel):
    question: str
    version: str = "cleaned"
    history: List[Dict[str, str]] = Field(default_factory=list)


class CustomChartRequest(BaseModel):
    chart_type: str
    x_column: str
    y_column: Optional[str] = None
    aggregation: str = "sum"
    filters: List[Dict[str, Any]] = Field(default_factory=list)
    top_n: int = 10


class SavedChartRequest(BaseModel):
    title: str = Field(default="My chart", max_length=200)
    chart: Dict[str, Any]


class SettingsRequest(BaseModel):
    role_overrides: Dict[str, Optional[str]] = Field(default_factory=dict)


class RecipeRequest(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    operations: Dict[str, Any]


# --------------------------------------------------
# 2. FastAPI application
# --------------------------------------------------

@asynccontextmanager
async def lifespan(_app):
    if settings.auto_create_tables:
        create_all_tables()
    yield


app = FastAPI(
    title="DataLens API",
    description="AI-powered Data Quality and Analytics Copilot",
    version="0.5.0",
    lifespan=lifespan,
)


@app.middleware("http")
async def block_unknown_origins(request, call_next):
    """A browser tab from another site cannot make changes in a user's name."""
    if request.method in UNSAFE_METHODS:
        origin = request.headers.get("origin")
        if origin and origin.rstrip("/") not in settings.allowed_origins:
            return JSONResponse(
                {"detail": "Request blocked: unknown origin."}, status_code=403
            )
    return await call_next(request)


app.add_middleware(
    CORSMiddleware,
    allow_origins=list(settings.allowed_origins),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["Content-Disposition"],
)

app.include_router(auth_router)


# --------------------------------------------------
# 3. Helpers
# --------------------------------------------------

def clean_roles(value) -> Dict[str, Optional[str]]:
    if not isinstance(value, dict):
        raise HTTPException(status_code=400, detail="Roles must be an object.")

    return {
        str(key): (str(item) if item else None)
        for key, item in value.items()
        if str(key) in ROLE_KEYS
    }


def parse_roles(raw: Optional[str]) -> Dict[str, Optional[str]]:
    """Parse the column choices sent by the Confirm columns panel."""
    if not raw:
        return {}

    try:
        value = json.loads(raw)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid roles value.")

    return clean_roles(value)


def effective_roles(dataset, raw: Optional[str]):
    """Column choices in the request, else the ones saved on the dataset."""
    if raw is None:
        return clean_roles(dataset.role_overrides or {})
    return parse_roles(raw)


def check_json_size(value, label):
    if len(json.dumps(value, default=str)) > MAX_JSON_BYTES:
        raise HTTPException(status_code=413, detail=f"That {label} is too large to save.")


def safe_file_stem(name):
    stem = re.sub(r"[^A-Za-z0-9._-]+", "_", Path(name or "dataset").stem)
    return stem.strip("._")[:60] or "dataset"


def quality_after(dataset):
    """Quality of the cleaned data (None when not cleaned)."""
    if not dataset.cleaning_operations:
        return None

    key = (dataset.id, ds.version_token(dataset))
    cached = ds.quality_cache.get(key)

    if cached is None:
        df, _ = ds.get_df(dataset, "cleaned")
        cached = check_data_quality(df, non_negative_columns=NON_NEGATIVE_COLUMNS)
        ds.quality_cache.set(key, cached)

    return cached


def register_dataset(db: Session, user: User, df, filename, load_info, contents):
    """Profile a loaded file and store it for this user."""
    profile = profile_dataframe(df)
    quality = check_data_quality(df, non_negative_columns=NON_NEGATIVE_COLUMNS)

    dataset = ds.create_dataset(
        db, user, filename, contents, df, load_info, profile, quality
    )
    return ds.dataset_detail(dataset)


def frame_stats(df):
    return {
        "rows": len(df),
        "columns": len(df.columns),
        "missing_values": int(df.isna().sum().sum()),
        "duplicate_rows": int(df.duplicated().sum()),
    }


def run_cleaning(dataset, operations):
    """Returns (original, cleaned, changes). Bad options become a 422."""
    original = ds.load_original(dataset)

    try:
        cleaned_df, changes = clean_dataframe(original, operations)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error))
    except (TypeError, KeyError) as error:
        raise HTTPException(
            status_code=422,
            detail=f"Invalid cleaning configuration: {error}",
        )

    return original, cleaned_df, changes


# --------------------------------------------------
# 4. Home and health-check endpoints
# --------------------------------------------------

@app.get("/")
def home():
    return {"message": "Welcome to DataLens API", "status": "running"}


@app.get("/health")
def health_check(db: Session = Depends(get_db)):
    db.execute(select(1))
    return {"status": "healthy"}


# --------------------------------------------------
# 5. Upload, sample data and the user's dataset history
# --------------------------------------------------

@app.post("/api/v1/datasets/upload")
def upload_file(
    file: UploadFile = File(...),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    filename = file.filename or ""

    if not filename.lower().endswith(SUPPORTED_EXTENSIONS):
        raise HTTPException(
            status_code=415,
            detail="Please upload a CSV or Excel (.xlsx) file.",
        )

    try:
        contents = file.file.read(settings.max_file_size + 1)
    finally:
        file.file.close()

    if not contents:
        raise HTTPException(status_code=400, detail="The uploaded file is empty.")

    if len(contents) > settings.max_file_size:
        raise HTTPException(
            status_code=413,
            detail=f"File too large. Maximum allowed size is {settings.max_file_size // (1024 * 1024)} MB.",
        )

    ds.check_quota(db, user)

    try:
        df, load_info = load_dataframe(contents, filename)
    except LoadError as error:
        raise HTTPException(status_code=400, detail=str(error))

    return register_dataset(db, user, df, filename, load_info, contents)


@app.post("/api/v1/datasets/sample")
def load_sample_dataset(
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    """Load the bundled, deliberately messy demo dataset."""

    if not SAMPLE_PATH.exists():
        raise HTTPException(
            status_code=404,
            detail="Sample dataset is not installed on the server.",
        )

    ds.check_quota(db, user)
    contents = SAMPLE_PATH.read_bytes()

    try:
        df, load_info = load_dataframe(contents, SAMPLE_FILENAME)
    except LoadError as error:
        raise HTTPException(status_code=500, detail=str(error))

    load_info["notes"] = [
        "This is demo data with missing values, duplicates, mixed date "
        "formats and inconsistent spellings added on purpose.",
        *load_info.get("notes", []),
    ]

    return register_dataset(db, user, df, SAMPLE_FILENAME, load_info, contents)


@app.get("/api/v1/datasets")
def list_datasets(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """The user's upload history, newest first."""
    rows = db.scalars(
        select(Dataset)
        .where(Dataset.user_id == user.id)
        .order_by(Dataset.created_at.desc())
    ).all()

    return {"datasets": [ds.dataset_summary(row) for row in rows]}


@app.get("/api/v1/datasets/{dataset_id}")
def get_dataset(
    dataset_id: str,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    return ds.dataset_detail(ds.owned_dataset(db, user, dataset_id))


@app.delete("/api/v1/datasets/{dataset_id}")
def remove_dataset(
    dataset_id: str,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    dataset = ds.owned_dataset(db, user, dataset_id)
    ds.delete_dataset(db, dataset)
    return {"status": "success", "message": "Dataset deleted."}


# --------------------------------------------------
# 6. Clean dataset preview endpoint
# --------------------------------------------------

@app.post("/api/v1/datasets/{dataset_id}/clean/preview")
def preview_cleaning(
    dataset_id: str,
    operations: dict = Body(...),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    dataset = ds.owned_dataset(db, user, dataset_id)
    original, cleaned_df, changes = run_cleaning(dataset, operations)

    preview_rows = json.loads(
        cleaned_df.head(5).to_json(orient="records", date_format="iso")
    )

    return {
        "dataset_id": dataset_id,
        "status": "success",
        "before": frame_stats(original),
        "after": frame_stats(cleaned_df),
        "changes": changes,
        "preview": preview_rows,
    }


# --------------------------------------------------
# 7. Apply cleaning (saved on the dataset)
# --------------------------------------------------

@app.post("/api/v1/datasets/{dataset_id}/clean/apply")
def apply_cleaning(
    dataset_id: str,
    operations: dict = Body(...),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    dataset = ds.owned_dataset(db, user, dataset_id)
    check_json_size(operations, "set of cleaning steps")

    original, cleaned_df, changes = run_cleaning(dataset, operations)

    try:
        report = build_cleaning_report(original, cleaned_df, changes, operations)
    except Exception as error:
        print(f"Cleaning report error: {error}")
        report = None

    dataset.cleaning_operations = operations
    dataset.cleaning_report = report
    dataset.cleaned_at = utcnow()
    db.commit()

    # the cleaned data changed, so older cached results are stale
    ds.invalidate(dataset.id)
    ds.frames.set((dataset.id, "original"), original)
    ds.frames.set((dataset.id, ds.version_token(dataset)), cleaned_df)

    return {
        "dataset_id": dataset_id,
        "status": "success",
        "message": "Cleaning applied successfully.",
        "before": frame_stats(original),
        "after": frame_stats(cleaned_df),
        "changes": changes,
    }


# --------------------------------------------------
# 8. Retrieve original or cleaned dataset
# --------------------------------------------------

@app.get("/api/v1/datasets/{dataset_id}/versions/{version}")
def get_dataset_version(
    dataset_id: str,
    version: str,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    dataset = ds.owned_dataset(db, user, dataset_id)

    if version not in ("original", "cleaned"):
        raise HTTPException(status_code=400, detail="Version must be 'original' or 'cleaned'.")

    if version == "cleaned" and not dataset.cleaning_operations:
        raise HTTPException(
            status_code=404,
            detail="Cleaned dataset not available. Apply cleaning first.",
        )

    df, _ = ds.get_df(dataset, version)

    return {
        "dataset_id": dataset_id,
        "version": version,
        "status": "success",
        "statistics": frame_stats(df),
        "column_names": df.columns.tolist(),
        "preview": json.loads(df.head(5).to_json(orient="records", date_format="iso")),
    }


# --------------------------------------------------
# 9. Download cleaned CSV endpoint
# --------------------------------------------------

@app.post("/api/v1/datasets/{dataset_id}/clean/download")
def download_cleaned_csv(
    dataset_id: str,
    operations: dict = Body(...),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    dataset = ds.owned_dataset(db, user, dataset_id)
    original, cleaned_df, _ = run_cleaning(dataset, operations)

    csv_buffer = BytesIO(cleaned_df.to_csv(index=False).encode("utf-8-sig"))

    return StreamingResponse(
        csv_buffer,
        media_type="text/csv",
        headers={
            "Content-Disposition": 'attachment; filename="datalens_cleaned.csv"',
            "X-Cleaned-Rows": str(len(cleaned_df)),
            "X-Original-Rows": str(len(original)),
        },
    )


# --------------------------------------------------
# 10. Cleaning report, Python export and reset
# --------------------------------------------------

@app.get("/api/v1/datasets/{dataset_id}/clean/report")
def get_cleaning_report(
    dataset_id: str,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    dataset = ds.owned_dataset(db, user, dataset_id)

    if not dataset.cleaning_report:
        return {"available": False}

    return {"available": True, **dataset.cleaning_report}


@app.post("/api/v1/datasets/{dataset_id}/clean/code")
def export_cleaning_code(
    dataset_id: str,
    operations: dict = Body(...),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    """Python (pandas) script that repeats the chosen cleaning steps."""
    dataset = ds.owned_dataset(db, user, dataset_id)

    try:
        code = generate_cleaning_code(
            ds.load_original(dataset), operations, source_name=dataset.filename
        )
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error))

    return {"code": code}


@app.delete("/api/v1/datasets/{dataset_id}/clean")
def reset_cleaning(
    dataset_id: str,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    """Undo an applied cleaning. The uploaded original is never touched."""
    dataset = ds.owned_dataset(db, user, dataset_id)

    dataset.cleaning_operations = None
    dataset.cleaning_report = None
    dataset.cleaned_at = None
    db.commit()

    ds.invalidate(dataset.id)

    return {"status": "success", "message": "Cleaning removed. Using the original data."}


# --------------------------------------------------
# 11. Ask questions about dataset
# --------------------------------------------------

@app.post("/api/v1/datasets/{dataset_id}/ask")
def ask_dataset_question(
    dataset_id: str,
    request: QuestionRequest,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    question = request.question.strip()

    if not question:
        raise HTTPException(status_code=400, detail="Question cannot be empty.")

    dataset = ds.owned_dataset(db, user, dataset_id)
    df, using_cleaned = ds.get_df(dataset, request.version)

    # The dataset summary is built once, then reused for every question
    cache_key = (dataset.id, ds.version_token(dataset) if using_cleaned else "original")
    context = ds.context_cache.get(cache_key)

    if context is None:
        context = build_dataset_context(df)
        ds.context_cache.set(cache_key, context)

    def run_tool(name, arguments):
        if name == "run_query":
            return run_query(df, arguments)
        if name == "explain_change":
            return explain_change(df, arguments)
        return {"error": f"Unknown tool '{name}'."}

    try:
        result = ask_groq(
            question=question,
            context=context,
            history=request.history,
            tool_runner=run_tool,
        )

        return {
            "dataset_id": dataset_id,
            "version": "cleaned" if using_cleaned else "original",
            "requested_version": request.version,
            "question": question,
            "answer": result["answer"],
            "calculations": result["calculations"],
            "status": "success",
        }

    except Exception as error:
        raise HTTPException(
            status_code=500,
            detail=f"Unable to answer question: {str(error)}",
        )


# --------------------------------------------------
# 12. Dataset visualization endpoint
# --------------------------------------------------

@app.get("/api/v1/datasets/{dataset_id}/charts")
def get_dataset_charts(
    dataset_id: str,
    version: str = "cleaned",
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    dataset = ds.owned_dataset(db, user, dataset_id)
    df, using_cleaned = ds.get_df(dataset, version)

    try:
        result = build_visualization_data(df)

        return {
            "dataset_id": dataset_id,
            "version": "cleaned" if using_cleaned else "original",
            **result,
        }

    except Exception as error:
        raise HTTPException(
            status_code=500,
            detail=f"Unable to generate charts: {str(error)}",
        )


# --------------------------------------------------
# 13. AI Dashboard endpoint
# --------------------------------------------------
# roles    JSON of column choices from the "Confirm columns" panel.
#          When missing, the choices saved on the dataset are used.
# refresh  true = ignore the cache and rebuild

def compute_dashboard(dataset, version, role_overrides, refresh=False):
    """Build (or fetch from cache) the dashboard payload. Shared with the PDF."""

    df, using_cleaned = ds.get_df(dataset, version)

    cache_key = (
        dataset.id,
        ds.version_token(dataset) if using_cleaned else "original",
        json.dumps(role_overrides, sort_keys=True),
    )

    if not refresh:
        cached = ds.dashboard_cache.get(cache_key)
        if cached is not None:
            return cached

    try:
        visualization = build_dashboard_data(df, role_overrides)

        try:
            dashboard_ai = generate_dashboard_insights(
                charts=visualization["charts"],
                summary=visualization["summary"],
                version="cleaned" if using_cleaned else "original",
            )
        except Exception:
            dashboard_ai = None  # dashboard still works without AI

        payload = {
            "dataset_id": str(dataset.id),
            "version": "cleaned" if using_cleaned else "original",
            "using_cleaned": using_cleaned,
            **visualization,
            "dashboard_ai": dashboard_ai,
            "role_overrides": role_overrides,
        }

        ds.dashboard_cache.set(cache_key, payload)
        return payload

    except Exception as error:
        raise HTTPException(
            status_code=500,
            detail=f"Unable to generate AI dashboard: {str(error)}",
        )


@app.get("/api/v1/datasets/{dataset_id}/dashboard")
def get_ai_dashboard(
    dataset_id: str,
    version: str = "cleaned",
    roles: Optional[str] = None,
    refresh: bool = False,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    dataset = ds.owned_dataset(db, user, dataset_id)
    return compute_dashboard(dataset, version, effective_roles(dataset, roles), refresh)


@app.put("/api/v1/datasets/{dataset_id}/settings")
def save_dataset_settings(
    dataset_id: str,
    body: SettingsRequest,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    """Remember the column meanings the user confirmed on the Charts page."""
    dataset = ds.owned_dataset(db, user, dataset_id)

    dataset.role_overrides = clean_roles(body.role_overrides)
    db.commit()

    return {"status": "success", "role_overrides": dataset.role_overrides}


# --------------------------------------------------
# 14. Custom interactive charts (and saving them)
# --------------------------------------------------

@app.post("/api/v1/datasets/{dataset_id}/charts/custom")
def create_custom_chart(
    dataset_id: str,
    request: CustomChartRequest,
    version: str = "cleaned",
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    dataset = ds.owned_dataset(db, user, dataset_id)
    df, _ = ds.get_df(dataset, version)

    try:
        chart = build_custom_chart(
            df=df,
            chart_type=request.chart_type,
            x_column=request.x_column,
            y_column=request.y_column,
            aggregation=request.aggregation,
            filters=request.filters,
            top_n=request.top_n,
        )

        return {
            "success": True,
            "dataset_id": dataset_id,
            "version": version,
            "chart": chart,
        }

    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error))

    except Exception as error:
        raise HTTPException(
            status_code=500,
            detail=f"Could not generate chart: {str(error)}",
        )


def saved_chart_out(row):
    return {
        "id": str(row.id),
        "title": row.title,
        "chart": row.chart,
        "created_at": as_utc(row.created_at).isoformat() if row.created_at else None,
    }


@app.get("/api/v1/datasets/{dataset_id}/saved-charts")
def list_saved_charts(
    dataset_id: str,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    dataset = ds.owned_dataset(db, user, dataset_id)
    rows = db.scalars(
        select(SavedChart)
        .where(SavedChart.dataset_id == dataset.id)
        .order_by(SavedChart.created_at)
    ).all()

    return {"charts": [saved_chart_out(row) for row in rows]}


@app.post("/api/v1/datasets/{dataset_id}/saved-charts", status_code=201)
def save_chart(
    dataset_id: str,
    body: SavedChartRequest,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    dataset = ds.owned_dataset(db, user, dataset_id)
    check_json_size(body.chart, "chart")

    existing = db.scalars(
        select(SavedChart.id).where(SavedChart.dataset_id == dataset.id)
    ).all()

    if len(existing) >= MAX_SAVED_CHARTS_PER_DATASET:
        raise HTTPException(
            status_code=409,
            detail=f"You can save up to {MAX_SAVED_CHARTS_PER_DATASET} charts per dataset.",
        )

    row = SavedChart(
        dataset_id=dataset.id,
        user_id=user.id,
        title=body.title.strip() or "My chart",
        chart=body.chart,
    )
    db.add(row)
    db.commit()

    return saved_chart_out(row)


@app.delete("/api/v1/datasets/{dataset_id}/saved-charts/{chart_id}")
def delete_saved_chart(
    dataset_id: str,
    chart_id: str,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    dataset = ds.owned_dataset(db, user, dataset_id)
    ident = ds.parse_uuid(chart_id)
    row = db.get(SavedChart, ident) if ident else None

    if row is None or row.dataset_id != dataset.id:
        raise HTTPException(status_code=404, detail="Chart not found.")

    db.delete(row)
    db.commit()

    return {"status": "success"}


# --------------------------------------------------
# 15. Export cleaned data and the PDF report
# --------------------------------------------------

@app.get("/api/v1/datasets/{dataset_id}/export")
def export_dataset(
    dataset_id: str,
    file_format: str = Query("xlsx", alias="format"),
    version: str = "cleaned",
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    """Download the cleaned data as Excel (with a change log) or CSV."""
    dataset = ds.owned_dataset(db, user, dataset_id)
    df, using_cleaned = ds.get_df(dataset, version)

    if file_format not in ("xlsx", "csv"):
        raise HTTPException(status_code=400, detail="Format must be 'xlsx' or 'csv'.")

    stem = safe_file_stem(dataset.filename)
    label = "cleaned" if using_cleaned else "original"

    if file_format == "csv":
        content = build_csv_bytes(df)
        media_type = "text/csv; charset=utf-8"
    else:
        report = dataset.cleaning_report if using_cleaned else None
        after = quality_after(dataset) if report else None

        content = build_excel_bytes(
            df,
            dataset.filename,
            using_cleaned,
            report=report,
            quality_before=(dataset.quality_report or {}).get("quality_score") if report else None,
            quality_after=after["quality_score"] if after else None,
        )
        media_type = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

    return Response(
        content=content,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{stem}-{label}.{file_format}"'},
    )


@app.get("/api/v1/datasets/{dataset_id}/report/pdf")
def download_pdf_report(
    dataset_id: str,
    roles: Optional[str] = None,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    """PDF with the cleaning report, KPIs, insights and every chart."""
    dataset = ds.owned_dataset(db, user, dataset_id)
    dashboard = compute_dashboard(dataset, "cleaned", effective_roles(dataset, roles))

    try:
        pdf = build_pdf_report({
            "filename": dataset.filename,
            "using_cleaned": dashboard["using_cleaned"],
            "dashboard": dashboard,
            "cleaning_report": dataset.cleaning_report,
            "quality_before": dataset.quality_report,
            "quality_after": quality_after(dataset),
        })
    except Exception as error:
        raise HTTPException(
            status_code=500,
            detail=f"Unable to create the report: {str(error)}",
        )

    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{safe_file_stem(dataset.filename)}-datalens-report.pdf"'
        },
    )


# --------------------------------------------------
# 16. Saved cleaning recipes (per account)
# --------------------------------------------------

def recipe_out(row):
    return {
        "id": str(row.id),
        "name": row.name,
        "operations": row.operations,
        "updated_at": as_utc(row.updated_at).isoformat() if row.updated_at else None,
    }


@app.get("/api/v1/recipes")
def list_recipes(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.scalars(
        select(Recipe).where(Recipe.user_id == user.id).order_by(Recipe.updated_at.desc())
    ).all()

    return {"recipes": [recipe_out(row) for row in rows]}


@app.post("/api/v1/recipes", status_code=201)
def save_recipe(
    body: RecipeRequest,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    """Saves a set of cleaning steps. Using an existing name updates that recipe."""
    name = re.sub(r"\s+", " ", body.name).strip()

    if not name:
        raise HTTPException(status_code=422, detail="Please give the recipe a name.")

    check_json_size(body.operations, "recipe")

    try:
        _validate_operations(body.operations)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error))

    row = db.scalar(select(Recipe).where(Recipe.user_id == user.id, Recipe.name == name))

    if row is None:
        count = len(db.scalars(select(Recipe.id).where(Recipe.user_id == user.id)).all())

        if count >= MAX_RECIPES_PER_USER:
            raise HTTPException(
                status_code=409,
                detail=f"You can save up to {MAX_RECIPES_PER_USER} recipes.",
            )

        row = Recipe(user_id=user.id, name=name, operations=body.operations)
        db.add(row)
    else:
        row.operations = body.operations
        row.updated_at = utcnow()

    db.commit()
    return recipe_out(row)


@app.delete("/api/v1/recipes/{recipe_id}")
def delete_recipe(
    recipe_id: str,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    ident = ds.parse_uuid(recipe_id)
    row = db.get(Recipe, ident) if ident else None

    if row is None or row.user_id != user.id:
        raise HTTPException(status_code=404, detail="Recipe not found.")

    db.delete(row)
    db.commit()

    return {"status": "success"}
