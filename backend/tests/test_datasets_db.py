"""Accounts own their data: history, privacy, persistence, recipes and saved charts."""
import io
from dataclasses import replace

import pandas as pd
import pytest
from sqlalchemy import select

from app import datasets as ds
from app.models import Dataset, Recipe, SavedChart
from app.storage import get_storage
from conftest import new_client, signup

OPS = {"remove_duplicates": True, "merge_case_columns": ["channel"], "date_columns": ["order_date"],
       "drop_rows": [{"column": "quantity", "op": "<", "value": 0}]}


# ---------------- everything needs a login ----------------

PROTECTED = [
    ("get", "/api/v1/datasets"), ("post", "/api/v1/datasets/sample"), ("get", "/api/v1/datasets/abc"),
    ("delete", "/api/v1/datasets/abc"), ("get", "/api/v1/datasets/abc/dashboard"),
    ("post", "/api/v1/datasets/abc/ask"), ("get", "/api/v1/datasets/abc/export"),
    ("get", "/api/v1/datasets/abc/report/pdf"), ("get", "/api/v1/datasets/abc/clean/report"),
    ("post", "/api/v1/datasets/abc/clean/apply"), ("get", "/api/v1/datasets/abc/saved-charts"),
    ("get", "/api/v1/recipes"), ("post", "/api/v1/recipes"), ("put", "/api/v1/datasets/abc/settings"),
]


@pytest.mark.parametrize("method,path", PROTECTED)
def test_every_data_endpoint_needs_login(client, method, path):
    response = getattr(client, method)(path, **({"json": {}} if method in ("post", "put") else {}))
    assert response.status_code == 401


def test_upload_needs_login(client):
    assert client.post("/api/v1/datasets/upload", files={"file": ("a.csv", b"a\n1\n", "text/csv")}).status_code == 401


# ---------------- privacy between users ----------------

OTHERS_DATASET = [
    ("get", "{}"), ("delete", "{}"), ("get", "{}/dashboard"), ("get", "{}/charts"), ("get", "{}/export"),
    ("get", "{}/report/pdf"), ("get", "{}/clean/report"), ("delete", "{}/clean"), ("get", "{}/saved-charts"),
    ("get", "{}/versions/original"),
    ("post", "{}/clean/preview"), ("post", "{}/clean/apply"), ("post", "{}/clean/code"), ("post", "{}/clean/download"),
    ("post", "{}/ask"), ("post", "{}/saved-charts"), ("put", "{}/settings"), ("post", "{}/charts/custom"),
]


@pytest.mark.parametrize("method,template", OTHERS_DATASET)
def test_another_users_dataset_is_a_404_everywhere(user_client, other_client, sample, method, template):
    path = "/api/v1/datasets/" + template.format(sample["dataset_id"])
    payload = {"question": "hi", "operations": {}, "chart": {}, "role_overrides": {}, "chart_type": "bar", "x_column": "channel"}
    body = {"json": payload if method in ("post", "put") else None}
    if template.endswith(("clean/preview", "clean/apply", "clean/code", "clean/download")):
        body = {"json": {}}
    response = getattr(other_client, method)(path, **{k: v for k, v in body.items() if v is not None})
    assert response.status_code == 404, (method, path, response.text)
    # and the owner is unaffected
    assert user_client.get(f"/api/v1/datasets/{sample['dataset_id']}").status_code == 200


def test_history_shows_only_my_datasets(user_client, other_client, sample):
    other_client.post("/api/v1/datasets/sample")
    mine = user_client.get("/api/v1/datasets").json()["datasets"]
    theirs = other_client.get("/api/v1/datasets").json()["datasets"]
    assert [d["dataset_id"] for d in mine] == [sample["dataset_id"]]
    assert len(theirs) == 1 and theirs[0]["dataset_id"] != sample["dataset_id"]


def test_history_summary_and_order(user_client):
    first = user_client.post("/api/v1/datasets/sample").json()["dataset_id"]
    user_client.post(f"/api/v1/datasets/{first}/clean/apply", json=OPS)
    second = user_client.post("/api/v1/datasets/upload", files={"file": ("tiny.csv", b"a,b\n1,2\n3,4\n", "text/csv")}).json()["dataset_id"]

    rows = user_client.get("/api/v1/datasets").json()["datasets"]
    assert [r["dataset_id"] for r in rows] == [second, first]                     # newest first
    old = rows[1]
    assert old["filename"] == "datalens_sample_sales.csv" and old["rows"] >= 200
    assert old["cleaned"] is True and old["cleaned_at"] and 0 < old["quality_score"] <= 100
    assert rows[0]["cleaned"] is False and rows[0]["rows"] == 2


def test_reopening_a_dataset_returns_the_same_profile_as_upload(user_client, sample):
    again = user_client.get(f"/api/v1/datasets/{sample['dataset_id']}").json()
    assert again["profile"] == sample["profile"] and again["quality_report"] == sample["quality_report"]
    assert again["filename"] == sample["filename"] and again["cleaned"] is False


def test_invalid_ids_are_404_not_500(user_client):
    for bad in ("nope", "123", "00000000-0000-0000-0000-000000000000", "../../etc/passwd"):
        assert user_client.get(f"/api/v1/datasets/{bad}").status_code == 404


# ---------------- data survives a restart ----------------

def test_data_and_cleaning_survive_losing_every_cache(user_client, sample):
    did = sample["dataset_id"]
    user_client.post(f"/api/v1/datasets/{did}/clean/apply", json=OPS)
    before = user_client.get(f"/api/v1/datasets/{did}/export?format=csv").content
    report = user_client.get(f"/api/v1/datasets/{did}/clean/report").json()

    ds.clear_caches()                                  # what a server restart does to memory

    assert user_client.get(f"/api/v1/datasets/{did}/export?format=csv").content == before
    assert user_client.get(f"/api/v1/datasets/{did}/clean/report").json() == report
    assert user_client.get(f"/api/v1/datasets/{did}/dashboard").json()["using_cleaned"] is True
    assert user_client.get(f"/api/v1/datasets/{did}/versions/cleaned").status_code == 200


def test_cleaning_is_rebuilt_from_the_original_not_stored_twice(user_client, sample, db_session):
    did = sample["dataset_id"]
    user_client.post(f"/api/v1/datasets/{did}/clean/apply", json=OPS)
    row = db_session.scalars(select(Dataset)).one()
    assert row.cleaning_operations == OPS
    files = [p for p in get_storage().root.rglob("*") if p.is_file()]
    assert len(files) == 1 and files[0].name == "datalens_sample_sales.csv"        # only the original is on disk


def test_new_cleaning_replaces_the_old_one_and_reset_goes_back(user_client, sample):
    did = sample["dataset_id"]
    original_rows = sample["profile"]["overview"]["total_rows"]
    user_client.post(f"/api/v1/datasets/{did}/clean/apply", json={"remove_duplicates": True})
    a = user_client.get(f"/api/v1/datasets/{did}/versions/cleaned").json()["statistics"]["rows"]
    user_client.post(f"/api/v1/datasets/{did}/clean/apply", json={"remove_duplicates": True, "drop_rows": [{"column": "quantity", "op": "<", "value": 0}]})
    b = user_client.get(f"/api/v1/datasets/{did}/versions/cleaned").json()["statistics"]["rows"]
    assert a < original_rows and b < a

    user_client.delete(f"/api/v1/datasets/{did}/clean")
    assert user_client.get(f"/api/v1/datasets/{did}/versions/cleaned").status_code == 404
    assert user_client.get(f"/api/v1/datasets/{did}/versions/original").json()["statistics"]["rows"] == original_rows
    assert user_client.get(f"/api/v1/datasets/{did}").json()["cleaned"] is False


def test_missing_stored_file_is_a_clear_error(user_client, sample):
    for path in get_storage().root.rglob("*.csv"):
        path.unlink()
    ds.clear_caches()
    response = user_client.get(f"/api/v1/datasets/{sample['dataset_id']}/versions/original")
    assert response.status_code == 410 and "upload it again" in response.json()["detail"]


# ---------------- delete ----------------

def test_deleting_a_dataset_removes_row_file_charts_and_cache(user_client, sample, db_session):
    did = sample["dataset_id"]
    user_client.post(f"/api/v1/datasets/{did}/saved-charts", json={"title": "t", "chart": {"data": []}})
    assert any(get_storage().root.rglob("*.csv"))

    assert user_client.delete(f"/api/v1/datasets/{did}").status_code == 200

    assert user_client.get(f"/api/v1/datasets/{did}").status_code == 404
    assert db_session.scalars(select(Dataset)).all() == [] and db_session.scalars(select(SavedChart)).all() == []
    assert not any(get_storage().root.rglob("*.csv"))
    assert len(ds.frames) == 0


# ---------------- limits ----------------

def test_dataset_limit_per_user(user_client, monkeypatch):
    monkeypatch.setattr(ds, "settings", replace(ds.settings, max_datasets_per_user=2))
    assert [user_client.post("/api/v1/datasets/sample").status_code for _ in range(3)] == [200, 200, 409]


def test_upload_size_limit_and_bad_files(user_client, monkeypatch):
    import app.main as main
    monkeypatch.setattr(main, "settings", replace(main.settings, max_file_size=50))
    big = user_client.post("/api/v1/datasets/upload", files={"file": ("a.csv", b"a,b\n" + b"1,2\n" * 100, "text/csv")})
    assert big.status_code == 413 and user_client.get("/api/v1/datasets").json()["datasets"] == []
    assert user_client.post("/api/v1/datasets/upload", files={"file": ("a.pdf", b"x", "application/pdf")}).status_code == 415
    assert user_client.post("/api/v1/datasets/upload", files={"file": ("a.csv", b"", "text/csv")}).status_code == 400


def test_nothing_is_stored_when_a_file_cannot_be_read(user_client):
    bad = user_client.post("/api/v1/datasets/upload", files={"file": ("a.csv", b"a,b\n", "text/csv")})
    assert bad.status_code == 400
    assert user_client.get("/api/v1/datasets").json()["datasets"] == [] and not any(get_storage().root.rglob("*"))


def test_excel_upload_is_stored_and_reloaded(user_client):
    buffer = io.BytesIO()
    pd.DataFrame({"a": [1, 2, 3], "b": ["x", "y", "z"]}).to_excel(buffer, index=False, engine="openpyxl")
    did = user_client.post("/api/v1/datasets/upload", files={"file": ("book.xlsx", buffer.getvalue(), "application/octet-stream")}).json()["dataset_id"]
    ds.clear_caches()
    stats = user_client.get(f"/api/v1/datasets/{did}/versions/original").json()
    assert stats["statistics"]["rows"] == 3 and stats["column_names"] == ["a", "b"]


# ---------------- saved column choices ----------------

def test_column_choices_are_saved_and_used_by_the_dashboard(user_client, sample):
    did = sample["dataset_id"]
    saved = user_client.put(f"/api/v1/datasets/{did}/settings", json={"role_overrides": {"revenue": "unit_price", "date": "", "bogus": "x"}})
    assert saved.json()["role_overrides"] == {"revenue": "unit_price", "date": None}

    assert user_client.get(f"/api/v1/datasets/{did}/dashboard").json()["role_overrides"] == {"revenue": "unit_price", "date": None}
    explicit = user_client.get(f"/api/v1/datasets/{did}/dashboard", params={"roles": '{"revenue": "quantity"}'}).json()
    assert explicit["role_overrides"] == {"revenue": "quantity"}

    user_client.put(f"/api/v1/datasets/{did}/settings", json={"role_overrides": {}})
    assert user_client.get(f"/api/v1/datasets/{did}/dashboard").json()["role_overrides"] == {}


# ---------------- saved charts ----------------

def test_saved_charts_crud_and_privacy(user_client, other_client, sample):
    did = sample["dataset_id"]
    chart = {"chart_type": "bar", "title": "Mine", "data": [{"channel": "A", "value": 3}]}
    made = user_client.post(f"/api/v1/datasets/{did}/saved-charts", json={"title": "Mine", "chart": chart})
    assert made.status_code == 201
    chart_id = made.json()["id"]

    listed = user_client.get(f"/api/v1/datasets/{did}/saved-charts").json()["charts"]
    assert [c["id"] for c in listed] == [chart_id] and listed[0]["chart"] == chart

    assert other_client.delete(f"/api/v1/datasets/{did}/saved-charts/{chart_id}").status_code == 404
    assert user_client.delete(f"/api/v1/datasets/{did}/saved-charts/{chart_id}").status_code == 200
    assert user_client.delete(f"/api/v1/datasets/{did}/saved-charts/{chart_id}").status_code == 404
    assert user_client.get(f"/api/v1/datasets/{did}/saved-charts").json()["charts"] == []


def test_saved_chart_limits(user_client, sample, monkeypatch):
    import app.main as main
    did = sample["dataset_id"]
    monkeypatch.setattr(main, "MAX_SAVED_CHARTS_PER_DATASET", 2)
    codes = [user_client.post(f"/api/v1/datasets/{did}/saved-charts", json={"title": str(i), "chart": {"a": i}}).status_code for i in range(3)]
    assert codes == [201, 201, 409]
    monkeypatch.setattr(main, "MAX_JSON_BYTES", 20)
    assert user_client.post(f"/api/v1/datasets/{did}/saved-charts", json={"title": "x", "chart": {"a": "y" * 100}}).status_code in (409, 413)


# ---------------- recipes ----------------

def test_recipes_crud_upsert_and_privacy(user_client, other_client):
    made = user_client.post("/api/v1/recipes", json={"name": "  Monthly   sales ", "operations": OPS})
    assert made.status_code == 201 and made.json()["name"] == "Monthly sales"

    again = user_client.post("/api/v1/recipes", json={"name": "Monthly sales", "operations": {"remove_duplicates": True}})
    assert again.json()["id"] == made.json()["id"]                                 # same name updates, never duplicates
    listed = user_client.get("/api/v1/recipes").json()["recipes"]
    assert len(listed) == 1 and listed[0]["operations"] == {"remove_duplicates": True}

    assert other_client.get("/api/v1/recipes").json()["recipes"] == []
    other_client.post("/api/v1/recipes", json={"name": "Monthly sales", "operations": {}})       # same name for another user is fine
    assert other_client.delete(f"/api/v1/recipes/{made.json()['id']}").status_code == 404
    assert user_client.delete(f"/api/v1/recipes/{made.json()['id']}").status_code == 200
    assert user_client.get("/api/v1/recipes").json()["recipes"] == []


def test_recipe_validation_and_limit(user_client, monkeypatch):
    assert user_client.post("/api/v1/recipes", json={"name": "bad", "operations": {"drop_columns": "a"}}).status_code == 422
    assert user_client.post("/api/v1/recipes", json={"name": "   ", "operations": {}}).status_code == 422
    import app.main as main
    monkeypatch.setattr(main, "MAX_RECIPES_PER_USER", 1)
    assert user_client.post("/api/v1/recipes", json={"name": "one", "operations": {}}).status_code == 201
    assert user_client.post("/api/v1/recipes", json={"name": "two", "operations": {}}).status_code == 409
    assert user_client.post("/api/v1/recipes", json={"name": "one", "operations": {"remove_duplicates": True}}).status_code == 201   # updating still works


def test_a_saved_recipe_can_clean_a_new_file(user_client):
    """The point of recipes: run last month's steps on this month's file."""
    recipe = {"remove_duplicates": True, "merge_case_columns": ["channel"], "drop_rows": [{"column": "units", "op": "<", "value": 0}]}
    user_client.post("/api/v1/recipes", json={"name": "r", "operations": recipe})

    csv = b"channel,units\nEmail,1\nemail ,2\nEmail,1\nSocial,-5\n"
    did = user_client.post("/api/v1/datasets/upload", files={"file": ("new.csv", csv, "text/csv")}).json()["dataset_id"]
    steps = user_client.get("/api/v1/recipes").json()["recipes"][0]["operations"]
    assert user_client.post(f"/api/v1/datasets/{did}/clean/apply", json=steps).status_code == 200
    cleaned = pd.read_csv(io.BytesIO(user_client.get(f"/api/v1/datasets/{did}/export?format=csv").content), encoding="utf-8-sig")
    assert cleaned["channel"].tolist() == ["Email", "Email"] and cleaned["units"].tolist() == [1, 2]
