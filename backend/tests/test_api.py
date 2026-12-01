"""API level checks for a logged-in user: upload, sample data, cleaning, report, export."""
import io

import pandas as pd
import pytest
from openpyxl import load_workbook
from pypdf import PdfReader

OPS = {
    "remove_duplicates": True,
    "merge_case_columns": ["channel", "segment", "category"],
    "standardize_columns": ["customer"],
    "date_columns": ["order_date"],
    "missing_values": {"discount_pct": {"strategy": "constant", "value": 0}},
}


def test_sample_dataset_loads_with_a_realistic_report(sample):
    assert sample["profile"]["overview"]["total_rows"] >= 200
    assert sample["quality_report"]["quality_score"] < 90      # it is messy on purpose
    assert sample["load_info"]["notes"]


def test_cleaning_preview_does_not_change_anything(user_client, sample):
    did = sample["dataset_id"]
    preview = user_client.post(f"/api/v1/datasets/{did}/clean/preview", json=OPS).json()
    assert preview["after"]["rows"] < preview["before"]["rows"]
    assert user_client.get(f"/api/v1/datasets/{did}/clean/report").json() == {"available": False}


def test_apply_cleaning_then_read_the_report(user_client, sample):
    did = sample["dataset_id"]
    assert user_client.post(f"/api/v1/datasets/{did}/clean/apply", json=OPS).status_code == 200
    report = user_client.get(f"/api/v1/datasets/{did}/clean/report").json()
    assert report["available"] is True
    assert report["rows"]["after"] == report["rows"]["before"] - report["rows"]["removed"]
    assert report["duplicate_rows"]["after"] == 0
    assert report["change_log"] and report["assumptions"]


def test_semicolon_csv_upload(user_client):
    raw = "name;price\nAnna;5,5\nBen;7,1\n".encode()
    response = user_client.post("/api/v1/datasets/upload", files={"file": ("a.csv", raw, "text/csv")})
    assert response.status_code == 200
    assert response.json()["profile"]["overview"]["total_columns"] == 2


def test_excel_upload(user_client):
    buffer = io.BytesIO()
    pd.DataFrame({"a": [1, 2], "b": ["x", "y"]}).to_excel(buffer, index=False, engine="openpyxl")
    response = user_client.post("/api/v1/datasets/upload", files={"file": ("a.xlsx", buffer.getvalue(), "application/octet-stream")})
    assert response.status_code == 200 and response.json()["load_info"]["format"] == "excel"


def test_export_python_code_endpoint(user_client, sample):
    did = sample["dataset_id"]
    response = user_client.post(f"/api/v1/datasets/{did}/clean/code", json={"remove_duplicates": True, "drop_columns": ["product_id"]})
    assert response.status_code == 200
    code = response.json()["code"]
    assert "pd.read_csv('datalens_sample_sales.csv')" in code and "drop_duplicates" in code
    compile(code, "<exported>", "exec")


def test_new_steps_flow_through_preview_and_report(user_client, sample):
    did = sample["dataset_id"]
    ops = {"drop_rows": [{"column": "quantity", "op": "<", "value": 0}],
           "rename_columns": {"line_total": "Revenue"}, "drop_columns": ["product_id"]}
    preview = user_client.post(f"/api/v1/datasets/{did}/clean/preview", json=ops).json()
    assert preview["after"]["rows"] < preview["before"]["rows"]
    assert preview["changes"]["rename_columns"]["renamed"] == {"line_total": "Revenue"}

    assert user_client.post(f"/api/v1/datasets/{did}/clean/apply", json=ops).status_code == 200
    report = user_client.get(f"/api/v1/datasets/{did}/clean/report").json()
    assert {"Rows removed", "Columns removed", "Columns renamed"} <= {e["action"] for e in report["change_log"]}
    assert any("line_total (now Revenue)" in c["column"] for c in report["column_checks"])


def test_bad_recipe_is_a_422(user_client, sample):
    bad = user_client.post(f"/api/v1/datasets/{sample['dataset_id']}/clean/preview", json={"rename_columns": {"order_id": "channel"}})
    assert bad.status_code == 422 and "more than once" in bad.json()["detail"]


def test_start_over_removes_cleaning(user_client, sample):
    did = sample["dataset_id"]
    user_client.post(f"/api/v1/datasets/{did}/clean/apply", json={"remove_duplicates": True})
    assert user_client.get(f"/api/v1/datasets/{did}/clean/report").json()["available"] is True
    assert user_client.delete(f"/api/v1/datasets/{did}/clean").status_code == 200
    assert user_client.get(f"/api/v1/datasets/{did}/clean/report").json() == {"available": False}
    assert user_client.get(f"/api/v1/datasets/{did}/dashboard").json()["using_cleaned"] is False


def test_export_excel_and_csv(user_client, sample):
    did = sample["dataset_id"]
    user_client.post(f"/api/v1/datasets/{did}/clean/apply", json=OPS)

    excel = user_client.get(f"/api/v1/datasets/{did}/export?format=xlsx")
    assert excel.status_code == 200 and "spreadsheetml" in excel.headers["content-type"]
    assert "-cleaned.xlsx" in excel.headers["content-disposition"]
    book = load_workbook(io.BytesIO(excel.content))
    assert "Cleaning log" in book.sheetnames

    csv = user_client.get(f"/api/v1/datasets/{did}/export?format=csv")
    assert csv.status_code == 200 and csv.content.startswith(b"\xef\xbb\xbf")
    assert len(pd.read_csv(io.BytesIO(csv.content), encoding="utf-8-sig")) == book["Cleaned data"].max_row - 1


def test_export_rejects_unknown_format(user_client, sample):
    assert user_client.get(f"/api/v1/datasets/{sample['dataset_id']}/export?format=pdf").status_code == 400


def test_pdf_report_endpoint(user_client, sample):
    did = sample["dataset_id"]
    user_client.post(f"/api/v1/datasets/{did}/clean/apply", json=OPS)
    response = user_client.get(f"/api/v1/datasets/{did}/report/pdf")
    assert response.status_code == 200 and response.headers["content-type"] == "application/pdf"
    assert response.content.startswith(b"%PDF") and "datalens-report.pdf" in response.headers["content-disposition"]
    text = "\n".join(p.extract_text() for p in PdfReader(io.BytesIO(response.content)).pages)
    assert "Data cleaning report" in text and "Did any totals change?" in text


def test_pdf_report_without_cleaning(user_client, sample):
    response = user_client.get(f"/api/v1/datasets/{sample['dataset_id']}/report/pdf")
    assert response.status_code == 200
    text = "\n".join(p.extract_text() for p in PdfReader(io.BytesIO(response.content)).pages)
    assert "No cleaning was applied" in text


def test_health_checks_the_database(client):
    assert client.get("/health").json() == {"status": "healthy"}
