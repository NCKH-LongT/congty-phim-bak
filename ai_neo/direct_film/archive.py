"""Consistent workflow SQLite backup with media integrity checks."""

import hashlib
import json
import shutil
import sqlite3
from contextlib import closing
from pathlib import Path
from uuid import uuid4

from .vault import WorkflowVault


def _digest(path):
    value = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024*1024),b""):
            value.update(block)
    return value.hexdigest()


def _safe_file(folder, relative):
    if not isinstance(relative,str) or not relative or Path(relative).is_absolute():
        raise ValueError("Đường dẫn media trong kho chưa hợp lệ.")
    path = folder / relative
    if not path.resolve().is_relative_to(folder.resolve()) or not path.is_file():
        raise ValueError("Thiếu file media của workflow.")
    return path


def verify_archive(archive):
    archive = Path(archive).resolve()
    metadata = json.loads((archive/"backup-manifest.json").read_text(encoding="utf-8"))
    WorkflowVault(archive.parent,metadata["company_id"],metadata["revision_id"])
    for entry in metadata["files"]:
        if _digest(_safe_file(archive,entry["path"])) != entry["sha256"]:
            raise ValueError("Hash file trong bản backup không khớp.")
    db_path = archive/"workflow.sqlite3"
    with closing(sqlite3.connect(db_path.as_uri()+"?mode=ro",uri=True)) as db:
        if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise ValueError("SQLite trong bản backup chưa toàn vẹn.")
        for relative,digest in db.execute("SELECT relative_path,sha256 FROM artifacts"):
            if _digest(_safe_file(archive,relative)) != digest:
                raise ValueError("Asset workflow chưa khớp hash trong SQLite.")
    return metadata


def backup_revision(data_root, company_id, revision_id, destination):
    vault = WorkflowVault(data_root,company_id,revision_id)
    if not vault.db_path.is_file():
        raise ValueError("Không tìm thấy kho workflow cần sao lưu.")
    destination = Path(destination).resolve()
    if destination.exists():
        raise ValueError("Thư mục backup đã tồn tại; chọn tên mới.")
    destination.mkdir(parents=True,mode=0o700)
    destination.chmod(0o700)
    try:
        vault.backup(destination/"workflow.sqlite3")
        manifest = _safe_file(vault.folder,"manifest.json")
        shutil.copyfile(manifest,destination/"manifest.json")
        with closing(sqlite3.connect(destination/"workflow.sqlite3")) as db:
            paths = [row[0] for row in db.execute("SELECT relative_path FROM artifacts")]
        for relative in paths:
            source = _safe_file(vault.folder,relative)
            target = destination/relative
            target.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
            shutil.copyfile(source,target)
            target.chmod(0o600)
        files = ["workflow.sqlite3","manifest.json",*paths]
        data = {"company_id":vault.company_id,"revision_id":vault.revision_id,
                "files":[{"path":relative,"sha256":_digest(destination/relative)}
                         for relative in files]}
        output = destination/"backup-manifest.json"
        output.write_text(json.dumps(data,sort_keys=True),encoding="utf-8")
        output.chmod(0o600)
        verify_archive(destination)
        return data
    except Exception:
        shutil.rmtree(destination)
        raise


def restore_revision(archive, data_root):
    metadata = verify_archive(archive)
    vault = WorkflowVault(data_root,metadata["company_id"],metadata["revision_id"])
    if vault.folder.exists():
        raise ValueError("Kho workflow đích đã tồn tại; không ghi đè dữ liệu hiện có.")
    vault.folder.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
    temporary = vault.folder.with_name("restore-"+uuid4().hex)
    try:
        temporary.mkdir(mode=0o700)
        for entry in metadata["files"]:
            source = _safe_file(Path(archive).resolve(),entry["path"])
            target = temporary/entry["path"]
            target.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
            shutil.copyfile(source,target)
            target.chmod(0o600)
        temporary.replace(vault.folder)
    except Exception:
        shutil.rmtree(temporary,ignore_errors=True)
        raise
    return vault.folder
