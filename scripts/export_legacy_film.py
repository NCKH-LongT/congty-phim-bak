"""Export frozen Film Studio plans and locally stored media without calling AI Film.

Usage: python scripts/export_legacy_film.py /data/ai-neo.sqlite3 COMPANY_UUID /data/export-name
The destination must not already exist. Keep the export private: it contains scripts and prompts.
"""

import argparse
import hashlib
import json
import shutil
import sqlite3
from pathlib import Path
from uuid import UUID


JOB_TABLES = ("studio_requests", "studio_evidence", "asset_versions", "studio_film_targets")
PLAN_TABLES = ("studio_user_directives", "studio_film_operations", "studio_attempt_requests")


def _rows(db, table, column, identifiers):
    if not identifiers or table not in {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}:
        return []
    if column not in {row[1] for row in db.execute(f"PRAGMA table_info({table})")}:
        return []
    marks = ",".join("?" for _ in identifiers)
    return [dict(row) for row in db.execute(f"SELECT * FROM {table} WHERE {column} IN ({marks})", identifiers)]


def export_legacy(db_path, company_id, destination):
    company_id = str(UUID(company_id))
    db_path, destination = Path(db_path).resolve(), Path(destination).resolve()
    if destination.exists():
        raise ValueError("Thư mục xuất đã tồn tại; chọn một tên mới để tránh ghi đè.")
    if not db_path.is_file():
        raise ValueError("Không tìm thấy database.")
    destination.mkdir(parents=True, mode=0o700)
    destination.chmod(0o700)
    try:
        with sqlite3.connect(db_path.as_uri() + "?mode=ro", uri=True) as db:
            db.row_factory = sqlite3.Row
            plans = _rows(db, "studio_plans", "company_id", [company_id])
            manifest = {"company_id": company_id, "plans": [], "files": [], "missing_files": []}
            for plan in plans:
                plan_id = plan["id"]
                jobs = _rows(db, "workflow_jobs", "plan_id", [plan_id])
                job_ids = [job["id"] for job in jobs]
                record = {"plan": plan, "jobs": jobs}
                for table in JOB_TABLES:
                    record[table] = _rows(db, table, "job_id", job_ids)
                for table in PLAN_TABLES:
                    record[table] = _rows(db, table, "plan_id", [plan_id])
                operation_ids = [item["id"] for item in record["studio_film_operations"]]
                record["billing_image_purchases"] = _rows(db,"billing_image_purchases","op_id",operation_ids)
                path = destination / "plans" / f"{plan_id}.json"
                path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
                path.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
                path.chmod(0o600)
                manifest["plans"].append({"id": plan_id, "title": plan["title"],
                                          "frozen_at": plan.get("frozen_at", ""),
                                          "record": str(path.relative_to(destination)),
                                          "sha256": hashlib.sha256(path.read_bytes()).hexdigest()})
                for asset in record["asset_versions"]:
                    name = asset.get("file_name") or ""
                    if not name:
                        continue
                    source = db_path.parent / "artifacts" / company_id / name
                    artifact_root = (db_path.parent / "artifacts" / company_id).resolve()
                    if (name != Path(name).name or not source.is_file()
                            or not source.resolve().is_relative_to(artifact_root)):
                        manifest["missing_files"].append({"asset_id": asset["id"], "file_name": name})
                        continue
                    digest = hashlib.sha256(source.read_bytes()).hexdigest()
                    if asset.get("sha256") and digest != asset["sha256"]:
                        raise ValueError(f"Hash asset {asset['id']} không khớp; dừng xuất.")
                    target = destination / "media" / asset["id"] / name
                    target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
                    shutil.copyfile(source, target)
                    target.chmod(0o600)
                    manifest["files"].append({"asset_id": asset["id"],
                                              "path": str(target.relative_to(destination)),
                                              "sha256": digest})
        output = destination / "manifest.json"
        output.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
        output.chmod(0o600)
        return manifest
    except Exception:
        shutil.rmtree(destination)
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("db")
    parser.add_argument("company_id")
    parser.add_argument("destination")
    args = parser.parse_args()
    result = export_legacy(args.db, args.company_id, args.destination)
    print(json.dumps({"plans": len(result["plans"]), "files": len(result["files"]),
                      "missing_files": len(result["missing_files"])}))


if __name__ == "__main__":
    main()
