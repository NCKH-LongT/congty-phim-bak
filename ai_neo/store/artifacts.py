"""Artifact files and versioned asset history."""

import hashlib
from ai_neo.store.common import new_id, NotFound


class ArtifactsMixin:
    def save_artifact(self, company_id, job_id, content, extension):
        # Serialize file creation with company deletion, so an in-flight worker
        # cannot recreate an artifact directory after its company is removed.
        with self.connect() as connection:
            connection.execute('BEGIN IMMEDIATE')
            if not connection.execute('SELECT 1 FROM companies WHERE id=?', (company_id,)).fetchone():
                raise NotFound
            folder = self.path.parent / "artifacts" / company_id
            folder.mkdir(parents=True, exist_ok=True)
            name = f"{job_id}_{new_id()}.{extension}"
            path = folder / name
            path.write_bytes(content)
            return f"/companies/{company_id}/artifacts/{name}"

    def record_asset_version(self, job, reference, prompt):
        """Catalog every generated image with an immutable reference and source prompt."""
        kind = job["step_kind"]
        if kind not in ("character", "background", "prop") or not job.get("company_id") or not job.get("id"):
            return None
        file_name = reference.rsplit("/", 1)[-1] if reference.startswith(f"/companies/{job['company_id']}/artifacts/") else ""
        source_url = reference if not file_name else ""
        digest = ""
        if file_name:
            path = self.path.parent / "artifacts" / job["company_id"] / file_name
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
        asset_id = new_id()
        with self.connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            version = connection.execute("""SELECT COALESCE(MAX(version),0)+1 FROM asset_versions
                                            WHERE job_id=? AND kind=?""", (job["id"], kind)).fetchone()[0]
            connection.execute("""INSERT INTO asset_versions(id,company_id,job_id,kind,version,file_name,source_url,
                                  sha256,prompt,model_name) VALUES (?,?,?,?,?,?,?,?,?,?)""",
                               (asset_id, job["company_id"], job["id"], kind, version, file_name,
                                source_url, digest, prompt[:12000], job["model_name"]))
        return asset_id

    def asset_versions(self, owner_id, company_id, job_id=None):
        with self.connect() as connection:
            self._owned(connection, owner_id, company_id)
            if job_id:
                return connection.execute("""SELECT * FROM asset_versions WHERE company_id=? AND job_id=?
                                             ORDER BY rowid DESC""", (company_id, job_id)).fetchall()
            return connection.execute("""SELECT * FROM asset_versions WHERE company_id=?
                                         ORDER BY rowid DESC LIMIT 200""", (company_id,)).fetchall()

    def artifact(self, owner_id, company_id, name):
        job_id = name.split("_", 1)[0]
        with self.connect() as connection:
            self._owned(connection, owner_id, company_id)
            if connection.execute(
                "SELECT 1 FROM workflow_jobs WHERE id = ? AND company_id = ?",
                (job_id, company_id),
            ).fetchone() is None:
                raise NotFound
        path = self.path.parent / "artifacts" / company_id / name
        if not path.is_file():
            raise NotFound
        return path
