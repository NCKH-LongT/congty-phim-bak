"""Timeline export preparation, render claims and passcode approvals."""

import json
from ai_neo.production.common import _id
from ai_neo.production.common import _file_sha256


class ExportsMixin:
    def prepare_episode_export(self, owner_id, company_id, episode_id):
        with self.connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            self._owned(connection, owner_id, company_id)
            if not connection.execute("SELECT 1 FROM episodes WHERE id=? AND company_id=?", (episode_id, company_id)).fetchone():
                from ai_neo.store import NotFound
                raise NotFound
            shots = connection.execute("""SELECT s.id,s.number,s.status,s.revision,l.shot_revision,
                                                 v.id AS take_id,v.status AS take_status,v.file_name,
                                                 COALESCE(x.subtitle_text,'') AS subtitle_text,
                                                 COALESCE(f.srt,'') AS subtitle_srt,
                                                 COALESCE(x.music_cue,'') AS music_cue,
                                                 COALESCE(x.sfx_cue,'') AS sfx_cue
                                          FROM shots s LEFT JOIN shot_take_links l ON l.shot_id=s.id
                                          LEFT JOIN video_takes v ON v.id=l.take_id
                                          LEFT JOIN shot_editing x ON x.shot_id=s.id
                                          LEFT JOIN film_srt_shot_links fl ON fl.shot_id=s.id
                                          LEFT JOIN film_srt_exports f ON f.company_id=fl.company_id AND f.job_id=fl.job_id
                                          WHERE s.episode_id=? ORDER BY s.number""", (episode_id,)).fetchall()
            if not shots:
                raise ValueError("Tập chưa có shot")
            clips = []
            for shot in shots:
                if (shot["status"] != "approved" or shot["revision"] != shot["shot_revision"]
                        or shot["take_status"] != "approved" or not shot["file_name"]):
                    raise ValueError(f"Shot {shot['number']} cần bản script và take đã duyệt mới nhất")
                path = self.path.parent / "videos" / company_id / shot["file_name"]
                if not path.is_file():
                    raise ValueError(f"Take của shot {shot['number']} không còn trên máy")
                clips.append({"shot_id":shot["id"], "shot_revision":shot["revision"],
                              "take_id":shot["take_id"], "file_name":shot["file_name"],
                              "sha256":_file_sha256(path),
                              "subtitle":shot["subtitle_text"], "subtitle_srt":shot["subtitle_srt"],
                              "music_cue":shot["music_cue"],
                              "sfx_cue":shot["sfx_cue"]})
            manifest = json.dumps({"schemaVersion":1,"clips":clips}, ensure_ascii=False, separators=(",", ":"))
            previous = connection.execute("""SELECT id FROM timeline_exports WHERE episode_id=? AND manifest_json=?
                                             AND status IN ('queued','rendering','review','approved')
                                             ORDER BY revision DESC LIMIT 1""", (episode_id, manifest)).fetchone()
            if previous:
                return previous["id"]
            revision = connection.execute("SELECT COALESCE(MAX(revision),0)+1 FROM timeline_exports WHERE episode_id=?",
                                          (episode_id,)).fetchone()[0]
            export_id = _id()
            connection.execute("""INSERT INTO timeline_exports(id,company_id,episode_id,revision,manifest_json)
                                  VALUES (?,?,?,?,?)""", (export_id, company_id, episode_id, revision, manifest))
            return export_id

    def episode_exports(self, owner_id, company_id, episode_id):
        with self.connect() as connection:
            self._owned(connection, owner_id, company_id)
            return connection.execute("""SELECT * FROM timeline_exports WHERE company_id=? AND episode_id=?
                                         ORDER BY revision DESC""", (company_id, episode_id)).fetchall()

    def timeline_export(self, owner_id, company_id, export_id):
        with self.connect() as connection:
            self._owned(connection, owner_id, company_id)
            row = connection.execute("SELECT * FROM timeline_exports WHERE id=? AND company_id=?",
                                     (export_id, company_id)).fetchone()
            if not row:
                from ai_neo.store import NotFound
                raise NotFound
            return row

    def claim_timeline_export(self):
        from ai_neo.resource_limits import resource_gate
        with self.connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(f"SELECT * FROM timeline_exports WHERE status='queued' AND {resource_gate('timeline_exports.company_id')} AND EXISTS (SELECT 1 FROM companies c WHERE c.id=timeline_exports.company_id AND c.studio_profile='') ORDER BY rowid LIMIT 1").fetchone()
            if row:
                connection.execute("UPDATE timeline_exports SET status='rendering',updated_at=CURRENT_TIMESTAMP WHERE id=?", (row["id"],))
            return dict(row) if row else None

    def finish_timeline_export(self, export_id, file_name="", srt_name="", cue_name="", actual_duration=0, error=""):
        with self.connect() as connection:
            connection.execute("""UPDATE timeline_exports SET status=?,file_name=?,srt_name=?,cue_name=?,
                                  actual_duration=?,error_text=?,updated_at=CURRENT_TIMESTAMP
                                  WHERE id=? AND status='rendering'""",
                               ("error" if error else "review", file_name, srt_name, cue_name,
                                actual_duration, error[:1000], export_id))

    def recover_timeline_exports(self):
        with self.connect() as connection:
            connection.execute("UPDATE timeline_exports SET status='queued' WHERE status='rendering'")

    def approve_timeline_export(self, owner_id, company_id, export_id, passcode):
        with self.connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            self._owned(connection, owner_id, company_id)
            row = connection.execute("SELECT status,file_name FROM timeline_exports WHERE id=? AND company_id=?",
                                     (export_id, company_id)).fetchone()
            if not row:
                from ai_neo.store import NotFound
                raise NotFound
            if row["status"] != "review" or not row["file_name"]:
                raise ValueError("Bản dựng chưa sẵn sàng để duyệt")
            manifest = connection.execute("SELECT manifest_json FROM timeline_exports WHERE id=?", (export_id,)).fetchone()
            for clip in json.loads(manifest["manifest_json"])["clips"]:
                shot = connection.execute("SELECT revision,status FROM shots WHERE id=? AND company_id=?",
                                          (clip["shot_id"], company_id)).fetchone()
                take = connection.execute("SELECT status FROM video_takes WHERE id=? AND company_id=?",
                                          (clip["take_id"], company_id)).fetchone()
                if not shot or shot["status"] != "approved" or shot["revision"] != clip["shot_revision"] or not take or take["status"] != "approved":
                    raise ValueError("Shot hoặc take đã đổi; cần dựng bản mới trước khi duyệt")
            if not self._check_passcode(connection, owner_id, passcode):
                return False
            connection.execute("UPDATE timeline_exports SET status='approved',updated_at=CURRENT_TIMESTAMP WHERE id=?",
                               (export_id,))
            return True
