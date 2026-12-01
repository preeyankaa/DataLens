"""
app/datasets.py

Everything about stored datasets:

  * ownership: a user can only ever see their own datasets (others get a 404)
  * the original file is kept in storage, the cleaned data is rebuilt from it
    plus the saved cleaning steps
  * small caches so repeated requests stay fast
"""

import hashlib
import json
import re
import uuid

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.cache import LRUCache
from app.cleaning import clean_dataframe
from app.config import settings
from app.file_loader import load_dataframe
from app.models import Dataset, as_utc
from app.storage import StorageError, get_storage

frames = LRUCache(16)            # (dataset_id, version_token) -> DataFrame
quality_cache = LRUCache(64)     # (dataset_id, version_token) -> quality report
context_cache = LRUCache(64)     # (dataset_id, version_token) -> AI summary JSON
dashboard_cache = LRUCache(48)   # (dataset_id, version_token, roles) -> dashboard

_ALL_CACHES = (frames, quality_cache, context_cache, dashboard_cache)


def invalidate(dataset_id):
    for cache in _ALL_CACHES:
        cache.discard_where(lambda key: key[0] == dataset_id)


def clear_caches():
    for cache in _ALL_CACHES:
        cache.clear()


# --------------------------------------------------
# lookup and ownership
# --------------------------------------------------

def parse_uuid(value):
    try:
        return uuid.UUID(str(value))
    except (ValueError, AttributeError, TypeError):
        return None


def owned_dataset(db: Session, user, dataset_id):
    """The dataset, if it belongs to this user. Otherwise a 404 (never a hint it exists)."""
    ident = parse_uuid(dataset_id)
    dataset = db.get(Dataset, ident) if ident else None

    if dataset is None or dataset.user_id != user.id:
        raise HTTPException(
            status_code=404,
            detail="Dataset not found. Please upload the file again.",
        )

    return dataset


def version_token(dataset):
    """Changes whenever the saved cleaning steps change."""
    operations = dataset.cleaning_operations

    if not operations:
        return "original"

    raw = json.dumps(operations, sort_keys=True, default=str).encode("utf-8")
    return hashlib.sha1(raw).hexdigest()[:12]


# --------------------------------------------------
# data access
# --------------------------------------------------

def load_original(dataset):
    key = (dataset.id, "original")
    df = frames.get(key)

    if df is None:
        try:
            contents = get_storage().load(dataset.storage_key)
        except StorageError:
            raise HTTPException(
                status_code=410,
                detail="The stored file is no longer available. Please upload it again.",
            )

        df, _ = load_dataframe(contents, dataset.filename)
        frames.set(key, df)

    return df


def get_df(dataset, version="cleaned"):
    """Returns (dataframe, using_cleaned). 'cleaned' falls back to the original."""
    if version not in ("original", "cleaned"):
        raise HTTPException(status_code=400, detail="Version must be 'original' or 'cleaned'.")

    original = load_original(dataset)

    if version == "cleaned" and dataset.cleaning_operations:
        key = (dataset.id, version_token(dataset))
        df = frames.get(key)

        if df is None:
            df, _ = clean_dataframe(original, dataset.cleaning_operations)
            frames.set(key, df)

        return df, True

    return original, False


# --------------------------------------------------
# create and delete
# --------------------------------------------------

def _safe_filename(name):
    return re.sub(r"[^A-Za-z0-9._-]+", "_", str(name or "upload"))[:100].strip("._") or "upload"


def check_quota(db: Session, user):
    limit = settings.max_datasets_per_guest if user.is_guest else settings.max_datasets_per_user
    count = db.scalar(select(func.count()).select_from(Dataset).where(Dataset.user_id == user.id))

    if count >= limit:
        raise HTTPException(
            status_code=409,
            detail=f"You have reached the limit of {limit} datasets. Delete one to add another.",
        )


def create_dataset(db: Session, user, filename, contents, df, load_info, profile, quality):
    check_quota(db, user)

    dataset_id = uuid.uuid4()
    key = f"{user.id}/{dataset_id}/{_safe_filename(filename)}"

    storage = get_storage()
    storage.save(key, contents)

    dataset = Dataset(
        id=dataset_id,
        user_id=user.id,
        filename=filename,
        storage_key=key,
        size_bytes=len(contents),
        row_count=int(len(df)),
        column_count=int(len(df.columns)),
        load_info=load_info,
        profile=profile,
        quality_report=quality,
        role_overrides={},
    )

    try:
        db.add(dataset)
        db.commit()
    except Exception:
        db.rollback()
        storage.delete(key)
        raise

    frames.set((dataset.id, "original"), df)
    return dataset


def delete_dataset(db: Session, dataset):
    dataset_id = dataset.id
    key = dataset.storage_key

    db.delete(dataset)
    db.commit()

    try:
        get_storage().delete(key)
    except Exception:
        pass

    invalidate(dataset_id)


# --------------------------------------------------
# what the API returns
# --------------------------------------------------

def dataset_detail(dataset):
    """Same shape as the upload response, so an old dataset can be reopened."""
    return {
        "dataset_id": str(dataset.id),
        "filename": dataset.filename,
        "status": "success",
        "load_info": dataset.load_info or {},
        "profile": dataset.profile or {},
        "quality_report": dataset.quality_report or {},
        "cleaned": bool(dataset.cleaning_operations),
        "created_at": as_utc(dataset.created_at).isoformat() if dataset.created_at else None,
    }


def dataset_summary(dataset):
    quality = dataset.quality_report or {}

    return {
        "dataset_id": str(dataset.id),
        "filename": dataset.filename,
        "rows": dataset.row_count,
        "columns": dataset.column_count,
        "size_bytes": dataset.size_bytes,
        "quality_score": quality.get("quality_score"),
        "cleaned": bool(dataset.cleaning_operations),
        "cleaned_at": as_utc(dataset.cleaned_at).isoformat() if dataset.cleaned_at else None,
        "created_at": as_utc(dataset.created_at).isoformat() if dataset.created_at else None,
    }
