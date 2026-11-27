"""Shot assets, approved takes and editing metadata."""

class ShotAssetsMixin:
    def shot_assets(self, owner_id, company_id, shot_id):
        with self.connect() as connection:
            self._owned(connection, owner_id, company_id)
            if not connection.execute("SELECT 1 FROM shots WHERE id=? AND company_id=?", (shot_id, company_id)).fetchone():
                from ai_neo.store import NotFound
                raise NotFound
            return connection.execute("""SELECT v.* FROM shot_asset_refs r JOIN asset_versions v ON v.id=r.asset_id
                                         WHERE r.shot_id=? ORDER BY v.kind,v.version""", (shot_id,)).fetchall()

    def link_shot_asset(self, owner_id, company_id, shot_id, asset_id, unlink=False):
        with self.connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            self._owned(connection, owner_id, company_id)
            if not connection.execute("SELECT 1 FROM shots WHERE id=? AND company_id=?", (shot_id, company_id)).fetchone():
                from ai_neo.store import NotFound
                raise NotFound
            if not connection.execute("SELECT 1 FROM asset_versions WHERE id=? AND company_id=?", (asset_id, company_id)).fetchone():
                from ai_neo.store import NotFound
                raise NotFound
            if unlink:
                cursor = connection.execute("DELETE FROM shot_asset_refs WHERE shot_id=? AND asset_id=?", (shot_id, asset_id))
            else:
                cursor = connection.execute("INSERT OR IGNORE INTO shot_asset_refs(shot_id,asset_id) VALUES (?,?)", (shot_id, asset_id))
            if cursor.rowcount:
                connection.execute("UPDATE shots SET revision=revision+1,status='draft' WHERE id=?", (shot_id,))
                self._refresh_lead(connection, shot_id)

    def approved_takes(self, owner_id, company_id):
        with self.connect() as connection:
            self._owned(connection, owner_id, company_id)
            return connection.execute("""SELECT v.*,j.title AS job_title FROM video_takes v
                                         JOIN workflow_jobs j ON j.id=v.job_id
                                         WHERE v.company_id=? AND v.status='approved' AND v.file_name!=''
                                         ORDER BY v.rowid DESC LIMIT 100""", (company_id,)).fetchall()

    def shot_take(self, owner_id, company_id, shot_id):
        with self.connect() as connection:
            self._owned(connection, owner_id, company_id)
            return connection.execute("""SELECT v.*,l.shot_revision FROM shot_take_links l
                                         JOIN video_takes v ON v.id=l.take_id JOIN shots s ON s.id=l.shot_id
                                         WHERE s.id=? AND s.company_id=?""", (shot_id, company_id)).fetchone()

    def link_shot_take(self, owner_id, company_id, shot_id, take_id):
        with self.connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            self._owned(connection, owner_id, company_id)
            shot = connection.execute("SELECT revision,status FROM shots WHERE id=? AND company_id=?",
                                      (shot_id, company_id)).fetchone()
            take = connection.execute("SELECT status,file_name FROM video_takes WHERE id=? AND company_id=?",
                                      (take_id, company_id)).fetchone()
            if not shot or not take:
                from ai_neo.store import NotFound
                raise NotFound
            if shot["status"] != "approved" or take["status"] != "approved" or not take["file_name"]:
                raise ValueError("Chỉ gắn take đã duyệt vào shot đã duyệt")
            connection.execute("""INSERT INTO shot_take_links(shot_id,take_id,shot_revision) VALUES (?,?,?)
                                  ON CONFLICT(shot_id) DO UPDATE SET take_id=excluded.take_id,
                                  shot_revision=excluded.shot_revision,linked_at=CURRENT_TIMESTAMP""",
                               (shot_id, take_id, shot["revision"]))

    def shot_editing(self, owner_id, company_id, shot_id):
        with self.connect() as connection:
            self._owned(connection, owner_id, company_id)
            row = connection.execute("""SELECT x.* FROM shot_editing x JOIN shots s ON s.id=x.shot_id
                                        WHERE x.shot_id=? AND s.company_id=?""", (shot_id, company_id)).fetchone()
            return dict(row) if row else {"subtitle_text":"", "music_cue":"", "sfx_cue":""}

    def save_shot_editing(self, owner_id, company_id, shot_id, subtitle, music, sfx):
        if len(subtitle) > 2000 or len(music) > 2000 or len(sfx) > 2000:
            raise ValueError("Nội dung hậu kỳ quá dài")
        with self.connect() as connection:
            self._owned(connection, owner_id, company_id)
            if not connection.execute("SELECT 1 FROM shots WHERE id=? AND company_id=?", (shot_id, company_id)).fetchone():
                from ai_neo.store import NotFound
                raise NotFound
            connection.execute("""INSERT INTO shot_editing(shot_id,subtitle_text,music_cue,sfx_cue)
                                  VALUES (?,?,?,?) ON CONFLICT(shot_id) DO UPDATE SET
                                  subtitle_text=excluded.subtitle_text,music_cue=excluded.music_cue,
                                  sfx_cue=excluded.sfx_cue,updated_at=CURRENT_TIMESTAMP""",
                               (shot_id, subtitle.strip(), music.strip(), sfx.strip()))
