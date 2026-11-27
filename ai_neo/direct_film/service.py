"""Owner-facing code rendering in the private storage of an ISO revision."""

import json
import hashlib
import re
import sqlite3
import tempfile
from pathlib import Path
from uuid import uuid4

from ai_neo.errors import NotFound
from ai_neo.studio_pipeline.contracts import NODE_MAP
from .postproduction import render_code_shot, render_master, combine_shot_subtitles
from .postproduction import probe
from . import providers
from .vault import WorkflowVault
from .billing import hold as hold_direct_charge
from .secrets import reveal


class DirectFilmMixin:
    @staticmethod
    def _shot_key(vault, run_id, value):
        manifest = vault.shot_manifest(run_id)
        if not manifest:
            return ''
        keys = [item['shot_key'] for item in manifest]
        if not value and len(keys)==1:
            return keys[0]
        if value not in keys:
            raise ValueError('Chọn shot trong manifest đã duyệt trước khi tạo asset.')
        return value

    def _hold_direct_request(self, owner_id, vault, run_id, request_id):
        try:
            hold_direct_charge(self,owner_id,vault,run_id,request_id)
        except Exception as error:
            # The provider has not been contacted. Release this run reservation.
            vault.update_provider_request(run_id,request_id,"failed",actual_usd=0,
                                          error=str(error)[:500])
            raise

    def frozen_legacy_film_plans(self, owner_id, company_id):
        with self.connect() as db:
            self._owned(db,owner_id,company_id)
            return [dict(row) for row in db.execute("""SELECT id,title,created_at,frozen_at
                FROM studio_plans WHERE company_id=? AND frozen_at<>''
                ORDER BY created_at DESC,rowid DESC""",(company_id,))]

    def _direct_profile(self, owner_id, company_id, step_key):
        with self.connect() as db:
            self._owned(db,owner_id,company_id)
            row = db.execute("""SELECT p.* FROM film_model_assignments a
                JOIN film_model_profiles p ON p.id=a.profile_id
                WHERE a.company_id=? AND a.step_key=? AND p.enabled=1 AND p.price_confirmed=1""",
                (company_id,step_key)).fetchone()
        if not row:
            raise ValueError("Chưa gán model đã bật và xác nhận giá cho bước này.")
        profile = dict(row)
        profile["api_key"] = reveal(profile["api_key"])
        return profile

    def direct_film_vault(self, owner_id, company_id, revision_id=None, *, new_run=False):
        with self.connect() as db:
            self._owned(db, owner_id, company_id)
            company = db.execute("SELECT studio_profile FROM companies WHERE id=?", (company_id,)).fetchone()
            if not company or not company[0]:
                raise NotFound
            if revision_id is None:
                active = db.execute("SELECT active_revision_id FROM company_workflows WHERE company_id=?",
                                    (company_id,)).fetchone()
                revision_id = active[0] if active else None
            row = db.execute("""SELECT r.remote_id,r.phase,v.relative_path FROM iso_releases r
                LEFT JOIN workflow_vaults v ON v.revision_id=r.revision_id
                WHERE r.company_id=? AND r.revision_id=?""", (company_id,revision_id)).fetchone()
            if not row or row["phase"] not in ("active", "retained") or new_run and row["phase"] != "active":
                raise ValueError("Cần phát hành workflow n8n đang hoạt động trước khi tạo phim trực tiếp.")
            vault = WorkflowVault(self.path.parent, company_id, revision_id)
            if row["relative_path"] and row["relative_path"].replace('\\', '/') != vault.folder.relative_to(self.path.parent).as_posix():
                raise ValueError("Đường dẫn kho workflow đã thay đổi; cần quản trị viên kiểm tra.")
            vault.prepare(row["remote_id"])
            if not row["relative_path"]:
                db.execute("""INSERT OR IGNORE INTO workflow_vaults(company_id,revision_id,relative_path)
                    VALUES(?,?,?)""", (company_id,revision_id,vault.folder.relative_to(self.path.parent).as_posix()))
            return vault

    def create_direct_film_run(self, owner_id, company_id, title, brief, budget_usd=0,
                               aspect_ratio="9:16", review_mode="owner", content_category=""):
        self.check_guardrail(owner_id, company_id, 'direct_film_run', [title, brief])
        vault = self.direct_film_vault(owner_id,company_id,new_run=True)
        from ai_neo.iso.releases import source
        with self.connect() as db:
            spec = source(db, company_id, vault.revision_id)
        if any(step.get('category_role_slots') for step in spec['steps']) and content_category not in ('product', 'news'):
            raise ValueError('Workflow yêu cầu chọn loại nội dung: sản phẩm hoặc tin tức.')
        if review_mode == 'manager':
            self._ensure_direct_managers(owner_id,company_id)
        run_id = str(uuid4())
        vault.create_run(run_id,title,brief,NODE_MAP,budget_usd,aspect_ratio=aspect_ratio,
                         review_mode=review_mode,content_category=content_category)
        return vault.revision_id, run_id

    def _ensure_direct_managers(self, owner_id, company_id):
        """One accountable reviewer per production department; no assignment changes."""
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            self._owned(db,owner_id,company_id)
            names = tuple(node[2] for node in NODE_MAP.values())
            placeholders = ','.join('?' for _ in names)
            departments = db.execute(f"""SELECT id,name FROM departments WHERE company_id=? AND system_key=''
                AND id IN (SELECT department_id FROM roles WHERE id IN
                    (SELECT role_id FROM agents WHERE company_id=? AND studio_key IN ({placeholders})))""",
                (company_id,company_id,*names)).fetchall()
            for department in departments:
                role = db.execute("SELECT id FROM roles WHERE company_id=? AND department_id=? AND title='Trưởng phòng kiểm duyệt'",
                                  (company_id,department['id'])).fetchone()
                role_id = role[0] if role else str(uuid4())
                if not role:
                    db.execute("""INSERT INTO roles(id,company_id,department_id,title,responsibilities,position)
                        VALUES(?,?,?,?,?,?)""",(role_id,company_id,department['id'],'Trưởng phòng kiểm duyệt',
                        'Kiểm tra đầu ra, chứng cứ asset và ngân sách của từng bước; ghi quyết định duyệt hoặc yêu cầu làm lại.',98))
                agent = db.execute("SELECT id FROM agents WHERE company_id=? AND role_id=? AND status='active' LIMIT 1",
                                   (company_id,role_id)).fetchone()
                if not agent:
                    manager_id = str(uuid4())
                    db.execute("""INSERT INTO agents(id,company_id,role_id,name,appearance,prompt,studio_key)
                        VALUES(?,?,?,?,?,?,?)""",(manager_id,company_id,role_id,
                        'Trưởng phòng ' + department['name'],0,
                        'Kiểm tra sản phẩm đúng brief, không nhận đã xem ảnh/video nếu chỉ có metadata; thiếu bằng chứng thì từ chối.',
                        'direct_reviewer'))
                    self._wallet(db,manager_id,company_id)

    def migrate_legacy_film_plan(self, owner_id, company_id, plan_id, budget_usd=0,
                                 aspect_ratio="9:16", content_category=""):
        """Copy approved local work; leave missing external media for the direct workflow."""
        vault = self.direct_film_vault(owner_id,company_id,new_run=True)
        from ai_neo.iso.releases import source
        with self.connect() as db:
            spec = source(db, company_id, vault.revision_id)
        if any(step.get('category_role_slots') for step in spec['steps']) and content_category not in ('product', 'news'):
            raise ValueError('Workflow yêu cầu chọn loại nội dung: sản phẩm hoặc tin tức.')
        with vault.connect() as db:
            existing = db.execute("SELECT id,content_category FROM runs WHERE source_plan_id=?",(plan_id,)).fetchone()
            if existing and existing['content_category'] != content_category:
                raise ValueError('Kế hoạch đã chuyển với loại nội dung khác; không thay đổi run hiện có.')
        with self.connect() as db:
            self._owned(db,owner_id,company_id)
            plan = db.execute("SELECT * FROM studio_plans WHERE id=? AND company_id=? AND frozen_at<>''",
                              (plan_id,company_id)).fetchone()
            if not plan:
                raise ValueError("Kế hoạch cũ chưa đóng băng hoặc không thuộc công ty.")
            old_jobs = [dict(row) for row in db.execute("""SELECT id,node_key,status,result_text FROM workflow_jobs
                WHERE plan_id=? ORDER BY rowid""",(plan_id,))]
            images = {}
            for job in old_jobs:
                if job["node_key"] in ("characters","environment") and job["status"] == "done":
                    asset = db.execute("""SELECT file_name,sha256,model_name FROM asset_versions
                        WHERE job_id=? AND file_name<>'' ORDER BY version DESC LIMIT 1""",(job["id"],)).fetchone()
                    if asset:
                        images[job["node_key"]] = dict(asset)
        run_id = existing[0] if existing else str(uuid4())
        if not existing:
            try:
                vault.create_run(run_id,plan["title"],plan["brief"],NODE_MAP,budget_usd,
                                 source_plan_id=plan_id,emit_event=False,aspect_ratio=aspect_ratio,
                                 content_category=content_category)
            except sqlite3.IntegrityError:
                with vault.connect() as db:
                    previous = db.execute("SELECT id FROM runs WHERE source_plan_id=?",(plan_id,)).fetchone()
                if not previous:
                    raise
                run_id = previous[0]
        for job in old_jobs:
            key = job["node_key"]
            if key not in NODE_MAP or job["status"] != "done":
                continue
            if vault.step(run_id,key)["state"] == "done":
                continue
            if key in ("brief","story","episode","shots","package") and job["result_text"]:
                content = job["result_text"]
                artifact_id,_ = vault.save_artifact(run_id,key,
                    "brief" if key=="brief" else "shots" if key=="shots" else "script",
                    json.dumps({"text":content},ensure_ascii=False).encode(),"json","application/json",
                    metadata={"source":"legacy_approved","source_job_id":job["id"],"approved":True})
                result = {"text":content,"artifact_id":artifact_id}
            elif key in images:
                image = images[key]
                name = image["file_name"]
                if name != Path(name).name or not name.lower().endswith((".png",".jpg",".jpeg")):
                    continue
                path = self.path.parent / "artifacts" / company_id / name
                if not path.is_file():
                    continue
                content = path.read_bytes()
                if hashlib.sha256(content).hexdigest() != image["sha256"]:
                    continue
                extension = "png" if name.lower().endswith(".png") else "jpg"
                artifact_id,_ = vault.save_artifact(run_id,key,"images",content,extension,
                    "image/png" if extension=="png" else "image/jpeg",
                    metadata={"source":"legacy_approved","source_job_id":job["id"],"approved":True,
                              "model":image["model_name"]})
                result = {"artifact_id":artifact_id}
            else:
                continue
            with vault.connect() as db:
                db.execute("""UPDATE steps SET state='done',review_state='approved',result_json=?,
                    updated_at=CURRENT_TIMESTAMP WHERE run_id=? AND step_key=?""",
                    (json.dumps(result,ensure_ascii=False),run_id,key))
        with vault.connect() as db:
            emitted = db.execute("SELECT 1 FROM events WHERE run_id=? AND kind='run.started'",
                                 (run_id,)).fetchone()
        if not emitted:
            vault.emit(run_id,"run.started",{"source_plan_id":plan_id})
        return vault.revision_id, run_id

    def increase_direct_film_budget(self, owner_id, company_id, revision_id, run_id, new_usd):
        vault = self.direct_film_vault(owner_id,company_id,revision_id)
        vault.increase_budget(run_id,new_usd)

    def set_direct_film_aspect_ratio(self, owner_id, company_id, revision_id, run_id, aspect_ratio):
        vault = self.direct_film_vault(owner_id,company_id,revision_id)
        vault.set_aspect_ratio(run_id,aspect_ratio)

    def direct_film_runs(self, owner_id, company_id):
        vault = self.direct_film_vault(owner_id,company_id)
        return vault.revision_id, vault.runs()

    def direct_film_run(self, owner_id, company_id, revision_id, run_id):
        vault = self.direct_film_vault(owner_id,company_id,revision_id)
        return vault.run(run_id)

    def direct_film_activity(self, owner_id, company_id):
        """Project only live step metadata into office presence; keep film content in vaults."""
        with self.connect() as db:
            self._owned(db,owner_id,company_id)
            locations = [dict(row) for row in db.execute('''SELECT revision_id FROM workflow_vaults
                WHERE company_id=? ORDER BY created_at DESC LIMIT 20''',(company_id,))]
            managers = {row['worker_id']:row['manager_id'] for row in db.execute('''SELECT a.id AS worker_id,m.id AS manager_id
                FROM agents a JOIN roles r ON r.id=a.role_id
                JOIN roles mr ON mr.department_id=r.department_id AND mr.title='Trưởng phòng kiểm duyệt'
                JOIN agents m ON m.role_id=mr.id AND m.status='active'
                WHERE a.company_id=? AND a.status='active' ''',(company_id,))}
        activity = {}
        for location in locations:
            vault = WorkflowVault(self.path.parent,company_id,location['revision_id'])
            if not vault.db_path.is_file():
                continue
            with vault.connect() as db:
                rows = db.execute('''SELECT s.agent_id,s.step_key,s.state,r.id AS run_id,r.title,r.review_mode
                    FROM steps s JOIN runs r ON r.id=s.run_id WHERE r.state<>'done'
                    AND s.agent_id<>'' AND s.state IN ('queued','running','review','waiting_internal','waiting_input')
                    ORDER BY s.updated_at DESC LIMIT 50''').fetchall()
            for row in rows:
                person = managers.get(row['agent_id']) if row['state']=='review' and row['review_mode']=='manager' else row['agent_id']
                if not person or person in activity:
                    continue
                label = {'queued':'Đã nhận bước phim','running':'Đang dựng phim','review':'Đang duyệt phim',
                         'waiting_internal':'Đang hỏi phòng liên quan','waiting_input':'Chờ chủ công ty làm rõ'}[row['state']]
                activity[person] = {'status':row['state'],'label':label,'title':row['title'],
                    'activity':f"{label}: {row['step_key']} · {row['title']}",
                    'run_id':row['run_id'],'step_key':row['step_key'],'kind':'direct_film'}
        return activity

    def answer_direct_film_question(self, owner_id, company_id, revision_id, run_id, question_id, answer):
        vault = self.direct_film_vault(owner_id,company_id,revision_id)
        return vault.answer_question(run_id,question_id,answer,owner=True)

    def remove_direct_shot_draft(self, owner_id, company_id, revision_id, run_id, step_key, artifact_id):
        vault = self.direct_film_vault(owner_id,company_id,revision_id)
        vault.remove_shot_draft(run_id,step_key,artifact_id)

    def upload_direct_film_asset(self, owner_id, company_id, revision_id, run_id, step_key, content, mime):
        vault = self.direct_film_vault(owner_id,company_id,revision_id)
        vault.run(run_id)
        formats = {"image/png":("png",b"\x89PNG\r\n\x1a\n"),
                   "image/jpeg":("jpg",b"\xff\xd8"),
                   "audio/mpeg":("mp3",None), "audio/wav":("wav",b"RIFF")}
        if mime not in formats or step_key not in ("characters","environment","music"):
            raise ValueError("Chỉ nhận ảnh nhân vật/bối cảnh hoặc nhạc MP3/WAV.")
        if step_key == "music" and not mime.startswith("audio/") or step_key != "music" and not mime.startswith("image/"):
            raise ValueError("Loại file không phù hợp bước sản xuất.")
        limit = 50_000_000 if step_key == "music" else 20_000_000
        if not isinstance(content, bytes) or not 0 < len(content) <= limit:
            raise ValueError("File vượt giới hạn hoặc rỗng.")
        extension, magic = formats[mime]
        if magic and not content.startswith(magic):
            raise ValueError("Nội dung file không khớp định dạng.")
        if extension == "mp3" and not (content.startswith(b"ID3") or content[:1] == b"\xff"):
            raise ValueError("File MP3 chưa hợp lệ.")
        kind = "audio" if step_key == "music" else "images"
        artifact_id, _ = vault.save_artifact(run_id,step_key,kind,content,extension,mime,
                                            metadata={"source":"owner_upload","approved":True})
        if vault.step(run_id,step_key)["state"] == "queued":
            vault.review_step(run_id,step_key,{"artifact_id":artifact_id,"source":"owner_upload"})
        return artifact_id

    def render_direct_code_shot(self, owner_id, company_id, revision_id, run_id, image_id, seconds, motion,
                                shot_key=''):
        vault = self.direct_film_vault(owner_id,company_id,revision_id)
        vault.require_queued(run_id,"takes",allow_review=True)
        shot_key = self._shot_key(vault,run_id,shot_key)
        run,_,_ = vault.run(run_id)
        image, path = vault.artifact(run_id,image_id)
        if image["kind"] != "images" or not json.loads(image["metadata_json"]).get("approved"):
            raise ValueError("Cần ảnh đã duyệt của run này.")
        with tempfile.TemporaryDirectory(prefix="code-shot-",dir=vault.folder) as folder:
            rendered = render_code_shot(path,Path(folder)/"shot.mp4",seconds,motion=motion,
                                        aspect_ratio=run["aspect_ratio"])
            artifact_id, _ = vault.save_artifact(run_id,"takes","takes",Path(rendered["path"]).read_bytes(),
                "mp4","video/mp4",metadata={"source":"ffmpeg_code","preview_only":True,
                "duration":rendered["duration"],"image_id":image_id,"shot_key":shot_key})
        vault.review_step(run_id,"takes",{"artifact_id":artifact_id,"source":"ffmpeg_code","preview_only":True})
        return artifact_id

    def render_direct_master(self, owner_id, company_id, revision_id, run_id, shot_ids,
                             *, music_ids=None, subtitle_id=None, subtitle_ids=None):
        vault = self.direct_film_vault(owner_id,company_id,revision_id)
        vault.require_queued(run_id,"master")
        run,_,_ = vault.run(run_id)
        if not 1 <= len(shot_ids) <= 100:
            raise ValueError("Chọn 1–100 shot đã có trong run.")
        clips = []
        manifest = vault.shot_manifest(run_id)
        if manifest and len(shot_ids)!=len(manifest):
            raise ValueError('Cần đúng một shot đã duyệt cho mỗi mục trong manifest.')
        ordered_keys = []
        for artifact_id in shot_ids:
            row, path = vault.artifact(run_id,artifact_id)
            metadata = json.loads(row['metadata_json'])
            if (row["kind"] != "takes" or row["mime"] != "video/mp4"
                    or not metadata.get("approved") or metadata.get('superseded')):
                raise ValueError("Danh sách shot chứa file không hợp lệ.")
            ordered_keys.append(json.loads(row['metadata_json']).get('shot_key'))
            clips.append(path)
        if manifest and ordered_keys != [item['shot_key'] for item in manifest]:
            raise ValueError('Shot ghép chưa theo đúng thứ tự manifest.')
        music = None
        if music_ids:
            if len(music_ids) != len(clips):
                raise ValueError("Mỗi shot cần một cue nhạc hoặc để trống toàn bộ.")
            music = []
            music_keys = []
            for artifact_id in music_ids:
                row, path = vault.artifact(run_id,artifact_id)
                metadata = json.loads(row['metadata_json'])
                if row["kind"] != "audio" or not metadata.get("approved") or metadata.get('superseded'):
                    raise ValueError("Cue nhạc không thuộc run này.")
                music_keys.append(json.loads(row['metadata_json']).get('shot_key'))
                music.append(path)
            if manifest and music_keys != ordered_keys:
                raise ValueError('Cue nhạc chưa khớp thứ tự shot.')
        with tempfile.TemporaryDirectory(prefix="master-",dir=vault.folder) as folder:
            folder = Path(folder)
            subs = None
            if subtitle_id and subtitle_ids:
                raise ValueError("Chọn phụ đề tổng hoặc SRT theo shot, không chọn cả hai.")
            if subtitle_ids:
                if len(subtitle_ids) != len(clips):
                    raise ValueError("Số SRT theo shot phải bằng số shot đã chọn.")
                parts = []
                subtitle_keys = []
                for artifact_id in subtitle_ids:
                    row,path = vault.artifact(run_id,artifact_id)
                    metadata = json.loads(row['metadata_json'])
                    if row["kind"] != "subtitles" or row["mime"] != "application/x-subrip" or not metadata.get("approved") or metadata.get('superseded'):
                        raise ValueError("SRT theo shot chưa được duyệt.")
                    subtitle_keys.append(json.loads(row['metadata_json']).get('shot_key'))
                    parts.append(path)
                if manifest and subtitle_keys != ordered_keys:
                    raise ValueError('Phụ đề chưa khớp thứ tự shot.')
                durations = [probe(path)[0] for path in clips]
                subs = folder/"combined.srt"
                subs.write_text(combine_shot_subtitles(parts,durations),encoding="utf-8")
            elif subtitle_id:
                row, subs = vault.artifact(run_id,subtitle_id)
                metadata = json.loads(row['metadata_json'])
                if row["kind"] != "subtitles" or row["mime"] != "application/x-subrip" or not metadata.get("approved") or metadata.get('superseded'):
                    raise ValueError("Phụ đề chưa được chủ duyệt.")
            result = render_master(clips,folder/"master.mp4",subtitle_srt=subs,music=music,
                                   aspect_ratio=run["aspect_ratio"])
            artifact_id, _ = vault.save_artifact(run_id,"master","exports",Path(result["path"]).read_bytes(),
                "mp4","video/mp4",metadata={"source":"ffmpeg","review_required":True,
                "duration":result["duration"],"shot_ids":shot_ids,"music_ids":music_ids or [],
                "subtitle_id":subtitle_id,"subtitle_ids":subtitle_ids or []})
        with vault.connect() as db:
            db.execute("UPDATE runs SET state='review' WHERE id=?",(run_id,))
        vault.review_step(run_id,"master",{"artifact_id":artifact_id,"source":"ffmpeg"})
        return artifact_id

    def request_direct_transcription(self, owner_id, company_id, revision_id, run_id, take_id,
                                     script_lines, caption_mode=False):
        vault = self.direct_film_vault(owner_id,company_id,revision_id)
        vault.require_queued(run_id,"edit",allow_review=True)
        row, _ = vault.artifact(run_id,take_id)
        if row["kind"] != "takes" or row["mime"] != "video/mp4":
            raise ValueError("Whisper cần một shot MP4 trong run này.")
        if vault.shot_manifest(run_id) and not json.loads(row['metadata_json']).get('shot_key'):
            raise ValueError('Shot chưa gắn mục trong manifest.')
        lines = [str(line).strip() for line in script_lines if str(line).strip()]
        if len(lines)>200 or sum(map(len,lines))>20000:
            raise ValueError("Kịch bản phụ đề quá dài.")
        job_id = str(uuid4())
        with vault.connect() as db:
            db.execute("""INSERT INTO transcription_jobs(id,run_id,take_id,script_json,caption_mode)
                VALUES(?,?,?,?,?)""",(job_id,run_id,take_id,json.dumps(lines,ensure_ascii=False),int(caption_mode)))
        return job_id

    def direct_transcription_jobs(self, owner_id, company_id, revision_id, run_id):
        vault = self.direct_film_vault(owner_id,company_id,revision_id)
        vault.run(run_id)
        with vault.connect() as db:
            return [dict(row) for row in db.execute("""SELECT * FROM transcription_jobs
                WHERE run_id=? ORDER BY rowid DESC""",(run_id,))]

    def approve_direct_subtitle(self, owner_id, company_id, revision_id, run_id, job_id, text):
        vault = self.direct_film_vault(owner_id,company_id,revision_id)
        if not isinstance(text,str) or not 1 <= len(text) <= 200000 or '-->' not in text:
            raise ValueError("Phụ đề SRT chưa hợp lệ.")
        if not re.search(r"\d{2}:\d{2}:\d{2},\d{3} --> \d{2}:\d{2}:\d{2},\d{3}",text):
            raise ValueError("Mốc thời gian SRT chưa hợp lệ.")
        with vault.connect() as db:
            row = db.execute('''SELECT j.state,a.metadata_json FROM transcription_jobs j
                JOIN artifacts a ON a.id=j.take_id WHERE j.id=? AND j.run_id=?''',
                             (job_id,run_id)).fetchone()
            if not row or row[0] not in ("review","approved"):
                raise ValueError("Whisper chưa có bản nháp để duyệt.")
            review_mode = db.execute("SELECT review_mode FROM runs WHERE id=?",(run_id,)).fetchone()[0]
        artifact_id, _ = vault.save_artifact(run_id,"edit","subtitles",text.encode(),"srt",
            "application/x-subrip",metadata={"source":"owner_edit","approved":review_mode=='owner',
            "transcription_job":job_id,"shot_key":json.loads(row['metadata_json']).get('shot_key','')})
        with vault.connect() as db:
            db.execute("""UPDATE transcription_jobs SET state='approved',srt_artifact_id=?,
                updated_at=CURRENT_TIMESTAMP WHERE id=? AND run_id=?""",(artifact_id,job_id,run_id))
        vault.review_step(run_id,"edit",{"artifact_id":artifact_id,"source":"whisper_local"})
        return artifact_id

    def submit_direct_video(self, owner_id, company_id, revision_id, run_id, prompt, seconds,
                            *, image_id=None, shot_key=''):
        """Explicit one-shot submission. Ambiguous POST is never retried automatically."""
        self.check_guardrail(owner_id, company_id, 'video_prompt', prompt)
        vault = self.direct_film_vault(owner_id,company_id,revision_id)
        vault.require_queued(run_id,"takes",allow_review=True)
        shot_key = self._shot_key(vault,run_id,shot_key)
        vault.run(run_id)
        profile = self._direct_profile(owner_id,company_id,"takes")
        if profile["provider"] == "code":
            raise ValueError("Model FFmpeg dùng nút Dựng shot bằng code.")
        image = mime = None
        if image_id:
            asset, path = vault.artifact(run_id,image_id)
            if asset["kind"] != "images" or not json.loads(asset["metadata_json"]).get("approved"):
                raise ValueError("Ảnh tham chiếu chưa được duyệt.")
            image, mime = path.read_bytes(), asset["mime"]
        url, body, headers = providers.video_create(profile,prompt,seconds,image=image,image_mime=mime)
        estimate = round(profile["price_usd"]*int(seconds),6)
        request_id = vault.reserve_provider_request(run_id,"takes",profile["provider"],profile["model_name"],
            {"prompt":prompt,"seconds":int(seconds),"image_id":image_id,"profile_id":profile["id"],
             "shot_key":shot_key},estimate)
        self._hold_direct_request(owner_id,vault,run_id,request_id)
        vault.update_provider_request(run_id,request_id,"sent")
        try:
            result = providers.request_json(url,body,headers,timeout=120)
            job_id = providers.video_job_id(profile["provider"],result)
        except providers.ProviderRejected as error:
            state = "failed" if error.status < 500 else "uncertain"
            vault.update_provider_request(run_id,request_id,state,error=str(error),
                                          actual_usd=0 if state == "failed" else None)
            raise ValueError(str(error)) from error
        except Exception as error:
            vault.update_provider_request(run_id,request_id,"uncertain",error=str(error)[:500])
            raise
        vault.update_provider_request(run_id,request_id,"queued",job_id=job_id,
                                      receipt={"provider_job_id":job_id,"status":"queued"})
        return request_id

    def poll_direct_video(self, owner_id, company_id, revision_id, run_id, request_id):
        vault = self.direct_film_vault(owner_id,company_id,revision_id)
        record = vault.provider_request(run_id,request_id)
        if record["state"] == "succeeded":
            artifact_id = json.loads(record["receipt_json"]).get("artifact_id")
            result = json.loads(vault.step(run_id,"takes")["result_json"])
            if artifact_id and artifact_id not in (result.get("artifact_ids") or [result.get("artifact_id")]):
                vault.review_step(run_id,"takes",{"artifact_id":artifact_id,
                                                   "source":record["provider"]})
            return artifact_id
        if not record["provider_job_id"]:
            raise ValueError("Task chưa có mã provider; cần đối soát trước khi thử lại.")
        with vault.connect() as db:
            existing = db.execute("SELECT id FROM artifacts WHERE provider_request_id=? AND run_id=?",
                                  (request_id,run_id)).fetchone()
        if existing:
            vault.update_provider_request(run_id,request_id,"succeeded",
                receipt={"provider_job_id":record["provider_job_id"],"status":"succeeded",
                         "artifact_id":existing[0]})
            result = json.loads(vault.step(run_id,"takes")["result_json"])
            if existing[0] not in (result.get("artifact_ids") or [result.get("artifact_id")]):
                vault.review_step(run_id,"takes",{"artifact_id":existing[0],
                                                   "source":record["provider"]})
            return existing[0]
        profile = self._direct_profile(owner_id,company_id,"takes")
        request = json.loads(record["request_json"])
        if profile["id"] != request["profile_id"] or profile["model_name"] != record["model"]:
            raise ValueError("Model đã đổi; cần đối soát task với cấu hình cũ.")
        result = providers.video_poll(profile,record["provider_job_id"])
        state, inline, media_url = providers.video_result(profile["provider"],result)
        if state != "succeeded":
            vault.update_provider_request(run_id,request_id,state,
                receipt={"provider_job_id":record["provider_job_id"],"status":state},
                error=str(result.get("error") or "")[:500] if state == "failed" else "",
                actual_usd=0 if state == "failed" else None)
            return None
        try:
            media = inline or providers.download_video(media_url,profile["provider"])
            if media[4:8] != b"ftyp":
                raise ValueError("Provider chưa trả MP4 hợp lệ.")
            with tempfile.TemporaryDirectory(prefix="video-qc-",dir=vault.folder) as folder:
                path = Path(folder)/"take.mp4"
                path.write_bytes(media)
                duration, streams = probe(path)
            if "video" not in streams:
                raise ValueError("Provider trả file thiếu track hình.")
            artifact_id, _ = vault.save_artifact(run_id,"takes","takes",media,"mp4","video/mp4",
                request_id=request_id,metadata={"source":profile["provider"],"preview_only":False,
                "duration":duration,"prompt":request["prompt"],"image_id":request.get("image_id"),
                "shot_key":request.get('shot_key','')})
        except (ValueError,TypeError) as error:
            vault.update_provider_request(run_id,request_id,"running",error=str(error)[:500])
            raise
        vault.update_provider_request(run_id,request_id,"succeeded",
            receipt={"provider_job_id":record["provider_job_id"],"status":"succeeded","artifact_id":artifact_id})
        if vault.step(run_id,"takes")["state"] in ("queued","review"):
            vault.review_step(run_id,"takes",{"artifact_id":artifact_id,"source":profile["provider"]})
        return artifact_id

    def create_direct_music(self, owner_id, company_id, revision_id, run_id, prompt, shot_key=''):
        self.check_guardrail(owner_id, company_id, 'music_prompt', prompt)
        vault = self.direct_film_vault(owner_id,company_id,revision_id)
        vault.require_queued(run_id,"music",allow_review=True)
        shot_key = self._shot_key(vault,run_id,shot_key)
        vault.run(run_id)
        profile = self._direct_profile(owner_id,company_id,"music")
        if profile["provider"] != "lyria":
            raise ValueError("Bước nhạc cần model Lyria.")
        if not isinstance(prompt,str) or not 1 <= len(prompt.strip()) <= 12000:
            raise ValueError("Nhập prompt nhạc nền cho phân đoạn.")
        request_id = vault.reserve_provider_request(run_id,"music","lyria",profile["model_name"],
            {"prompt":prompt,"profile_id":profile["id"],"shot_key":shot_key},profile["price_usd"])
        self._hold_direct_request(owner_id,vault,run_id,request_id)
        vault.update_provider_request(run_id,request_id,"sent")
        try:
            result = providers.lyria_create(profile,prompt)
            media = providers.lyria_audio(result)
            if media.startswith(b"RIFF") and media[8:12] == b"WAVE":
                extension,mime = "wav","audio/wav"
            elif media.startswith(b"ID3") or media[:1] == b"\xff":
                extension,mime = "mp3","audio/mpeg"
            else:
                raise ValueError("Lyria trả audio chưa xác định định dạng; cần đối soát.")
            with tempfile.TemporaryDirectory(prefix="music-qc-",dir=vault.folder) as folder:
                path = Path(folder)/("music."+extension)
                path.write_bytes(media)
                duration, streams = probe(path)
            if "audio" not in streams:
                raise ValueError("Lyria trả file thiếu audio.")
            artifact_id, _ = vault.save_artifact(run_id,"music","audio",media,extension,mime,
                request_id=request_id,metadata={"source":"lyria","duration":duration,"prompt":prompt,
                "shot_key":shot_key})
        except providers.ProviderRejected as error:
            vault.update_provider_request(run_id,request_id,"failed" if error.status<500 else "uncertain",
                                          error=str(error),actual_usd=0 if error.status<500 else None)
            raise ValueError(str(error)) from error
        except Exception as error:
            vault.update_provider_request(run_id,request_id,"uncertain",error=str(error)[:500])
            raise
        vault.update_provider_request(run_id,request_id,"succeeded",
            receipt={"status":"succeeded","artifact_id":artifact_id,
                     "provider_job_id":str(result.get("id") or "")[:200]})
        vault.review_step(run_id,"music",{"artifact_id":artifact_id,"source":"lyria"})
        return request_id, artifact_id

    def approve_direct_film_step(self, owner_id, company_id, revision_id, run_id, step_key):
        vault = self.direct_film_vault(owner_id,company_id,revision_id)
        vault.approve_step(run_id,step_key)
        if step_key == "master":
            with vault.connect() as db:
                db.execute("UPDATE runs SET state='done' WHERE id=?",(run_id,))

    def retry_direct_film_step(self, owner_id, company_id, revision_id, run_id, step_key):
        vault = self.direct_film_vault(owner_id,company_id,revision_id)
        vault.retry_waiting_step(run_id,step_key)

    def retry_direct_manager_review(self, owner_id, company_id, revision_id, run_id, step_key):
        vault = self.direct_film_vault(owner_id,company_id,revision_id)
        vault.retry_manager_review(run_id,step_key)

    def reconcile_direct_manager_review(self, owner_id, company_id, revision_id, run_id, step_key):
        vault = self.direct_film_vault(owner_id,company_id,revision_id)
        result = vault.reconcile_manager_review(run_id,step_key)
        if step_key=='master' and result in ('approved','already_applied'):
            with vault.connect() as db:
                db.execute("UPDATE runs SET state='done' WHERE id=?",(run_id,))
        return result
