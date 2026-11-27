"""Private SQLite and media directory for one published n8n revision."""

import hashlib
import json
import math
import os
import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path
from uuid import UUID, uuid4


SCHEMA_VERSION = 10
SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
 id TEXT PRIMARY KEY, title TEXT NOT NULL, brief TEXT NOT NULL,
 state TEXT NOT NULL DEFAULT 'draft', budget_usd REAL NOT NULL DEFAULT 0,
 aspect_ratio TEXT NOT NULL DEFAULT '16:9',
 content_category TEXT NOT NULL DEFAULT '',
 source_plan_id TEXT NOT NULL DEFAULT '',
 review_mode TEXT NOT NULL DEFAULT 'owner' CHECK(review_mode IN ('owner','manager')),
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS steps (
 run_id TEXT NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
 step_key TEXT NOT NULL, attempt INTEGER NOT NULL DEFAULT 0,
 state TEXT NOT NULL DEFAULT 'blocked', request_json TEXT NOT NULL DEFAULT '{}',
 result_json TEXT NOT NULL DEFAULT '{}', review_state TEXT NOT NULL DEFAULT 'pending',
 agent_id TEXT NOT NULL DEFAULT '', error TEXT NOT NULL DEFAULT '', review_retry_count INTEGER NOT NULL DEFAULT 0,
 updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
 PRIMARY KEY(run_id,step_key)
);
CREATE TABLE IF NOT EXISTS provider_requests (
 id TEXT PRIMARY KEY, run_id TEXT NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
 step_key TEXT NOT NULL, attempt INTEGER NOT NULL, provider TEXT NOT NULL,
 model TEXT NOT NULL, idempotency_key TEXT NOT NULL UNIQUE,
 state TEXT NOT NULL DEFAULT 'prepared', provider_job_id TEXT NOT NULL DEFAULT '',
 reserved_usd REAL NOT NULL DEFAULT 0, actual_usd REAL,
 request_json TEXT NOT NULL DEFAULT '{}', receipt_json TEXT NOT NULL DEFAULT '{}', error TEXT NOT NULL DEFAULT '',
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
 UNIQUE(run_id,step_key,attempt)
);
CREATE TABLE IF NOT EXISTS artifacts (
 id TEXT PRIMARY KEY, run_id TEXT NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
 step_key TEXT NOT NULL, kind TEXT NOT NULL, relative_path TEXT NOT NULL UNIQUE,
 sha256 TEXT NOT NULL, bytes INTEGER NOT NULL, mime TEXT NOT NULL,
 provider_request_id TEXT REFERENCES provider_requests(id),
 metadata_json TEXT NOT NULL DEFAULT '{}', created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE UNIQUE INDEX IF NOT EXISTS one_artifact_per_provider_request
 ON artifacts(provider_request_id) WHERE provider_request_id IS NOT NULL;
CREATE TABLE IF NOT EXISTS events (
 id TEXT PRIMARY KEY, run_id TEXT NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
 kind TEXT NOT NULL, payload_json TEXT NOT NULL, receipt_json TEXT NOT NULL DEFAULT '',
 state TEXT NOT NULL DEFAULT 'pending', tries INTEGER NOT NULL DEFAULT 0,
 available INTEGER NOT NULL DEFAULT 0,
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS commands (
 command_id TEXT PRIMARY KEY, run_id TEXT NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
 step_key TEXT NOT NULL, attempt INTEGER NOT NULL, agent_id TEXT NOT NULL,
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS review_decisions (
 run_id TEXT NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
 step_key TEXT NOT NULL, attempt INTEGER NOT NULL,
 reviewer_id TEXT NOT NULL, decision TEXT NOT NULL CHECK(decision IN ('approved','rejected')),
 reason TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
 PRIMARY KEY(run_id,step_key,attempt)
);
CREATE TABLE IF NOT EXISTS live_state (id INTEGER PRIMARY KEY CHECK(id=1), revision INTEGER NOT NULL DEFAULT 0);
INSERT OR IGNORE INTO live_state(id,revision) VALUES(1,0);
CREATE TABLE IF NOT EXISTS transcription_jobs (
 id TEXT PRIMARY KEY, run_id TEXT NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
 take_id TEXT NOT NULL REFERENCES artifacts(id), script_json TEXT NOT NULL DEFAULT '[]',
 caption_mode INTEGER NOT NULL DEFAULT 0, state TEXT NOT NULL DEFAULT 'queued',
 srt_artifact_id TEXT REFERENCES artifacts(id), error TEXT NOT NULL DEFAULT '',
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
 updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS shot_manifest (
 run_id TEXT NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
 shot_key TEXT NOT NULL, prompt TEXT NOT NULL, seconds REAL NOT NULL,
 source_attempt INTEGER NOT NULL, position INTEGER NOT NULL,
 PRIMARY KEY(run_id,shot_key), UNIQUE(run_id,position)
);
CREATE TABLE IF NOT EXISTS film_questions (
 id TEXT PRIMARY KEY, run_id TEXT NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
 step_key TEXT NOT NULL, question TEXT NOT NULL, options_json TEXT NOT NULL DEFAULT '[]',
 target_department_id TEXT NOT NULL DEFAULT '', target_agent_id TEXT NOT NULL DEFAULT '',
 status TEXT NOT NULL CHECK(status IN ('pending','running','answered','waiting_owner','uncertain')),
 answer TEXT NOT NULL DEFAULT '', provider_request_id TEXT NOT NULL DEFAULT '',
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, answered_at TEXT
);
CREATE INDEX IF NOT EXISTS film_questions_pending ON film_questions(status,created_at);
"""


def _uuid(value):
    try:
        parsed = UUID(str(value))
    except (TypeError, ValueError, AttributeError):
        raise ValueError("Mã công ty, workflow hoặc run phải là UUID.") from None
    if str(parsed) != str(value).lower():
        raise ValueError("Mã UUID chưa ở dạng chuẩn.")
    return str(parsed)


class WorkflowVault:
    """Business data stays in this revision; the global database stores only its locator."""

    def __init__(self, data_root, company_id, revision_id):
        self.company_id = _uuid(company_id)
        self.revision_id = _uuid(revision_id)
        self.root = (Path(data_root).resolve() / "workflows")
        self.folder = self.root / self.company_id / self.revision_id
        self.db_path = self.folder / "workflow.sqlite3"

    def prepare(self, n8n_workflow_id=""):
        self.folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        if not self.folder.resolve().is_relative_to(self.root):
            raise ValueError("Đường dẫn workflow không hợp lệ.")
        self.folder.chmod(0o700)
        with self.connect() as db:
            db.executescript(SCHEMA)
            for table, column, definition in (("runs","budget_usd","REAL NOT NULL DEFAULT 0"),
                                               ("runs","aspect_ratio","TEXT NOT NULL DEFAULT '16:9'"),
                                               ("runs","content_category","TEXT NOT NULL DEFAULT ''"),
                                               ("runs","source_plan_id","TEXT NOT NULL DEFAULT ''"),
                                               ("runs","review_mode","TEXT NOT NULL DEFAULT 'owner'"),
                                               ("provider_requests","request_json","TEXT NOT NULL DEFAULT '{}'"),
                                               ("steps","agent_id","TEXT NOT NULL DEFAULT ''"),
                                               ("steps","error","TEXT NOT NULL DEFAULT ''"),
                                               ("steps","review_retry_count","INTEGER NOT NULL DEFAULT 0"),
                                               ("events","state","TEXT NOT NULL DEFAULT 'pending'"),
                                               ("events","tries","INTEGER NOT NULL DEFAULT 0"),
                                               ("events","available","INTEGER NOT NULL DEFAULT 0")):
                if column not in {row["name"] for row in db.execute(f"PRAGMA table_info({table})")}:
                    db.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")
            db.execute("""CREATE UNIQUE INDEX IF NOT EXISTS one_migration_per_legacy_plan
                ON runs(source_plan_id) WHERE source_plan_id<>''""")
            for table in ('runs','steps','provider_requests','artifacts','events','transcription_jobs','review_decisions','shot_manifest','film_questions'):
                for action in ('INSERT','UPDATE','DELETE'):
                    db.execute(f'''CREATE TRIGGER IF NOT EXISTS live_{table}_{action.lower()}
                        AFTER {action} ON {table} BEGIN
                        UPDATE live_state SET revision=revision+1 WHERE id=1;
                        END''')
            db.execute(f"PRAGMA user_version={SCHEMA_VERSION}")
        self.db_path.chmod(0o600)
        manifest = self.folder / "manifest.json"
        content = {"schema_version": SCHEMA_VERSION, "company_id": self.company_id,
                   "revision_id": self.revision_id, "n8n_workflow_id": str(n8n_workflow_id)}
        if manifest.exists():
            existing = json.loads(manifest.read_text(encoding="utf-8"))
            if existing not in (content,*(dict(content,schema_version=n) for n in (1,2,3,4,5,6,7,8,9))):
                raise ValueError("Manifest workflow khác bản đã phát hành.")
        if not manifest.exists() or existing != content:
            temporary = manifest.with_name("manifest." + uuid4().hex + ".tmp")
            try:
                temporary.write_text(json.dumps(content, sort_keys=True), encoding="utf-8")
                temporary.chmod(0o600)
                temporary.replace(manifest)
            finally:
                temporary.unlink(missing_ok=True)
        return self.db_path

    def upgrade(self):
        """Migrate an existing vault without changing its pinned n8n workflow ID."""
        manifest = self.folder / 'manifest.json'
        if not self.db_path.is_file() or not manifest.is_file():
            raise ValueError('Kho workflow chưa được chuẩn bị.')
        with closing(sqlite3.connect(self.db_path)) as db:
            if db.execute('PRAGMA user_version').fetchone()[0] >= SCHEMA_VERSION:
                return self.db_path
        saved = json.loads(manifest.read_text(encoding='utf-8'))
        return self.prepare(saved.get('n8n_workflow_id',''))

    @contextmanager
    def connect(self):
        if not self.folder.is_dir():
            raise ValueError("Kho workflow chưa được chuẩn bị.")
        db = sqlite3.connect(self.db_path, timeout=30)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA busy_timeout=30000")
        try:
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()

    def create_run(self, run_id, title, brief, step_keys, budget_usd=0, *, source_plan_id="", emit_event=True,
                   aspect_ratio="16:9", review_mode="owner", content_category=""):
        run_id = _uuid(run_id)
        if not title.strip() or not brief.strip() or len(brief) > 12000:
            raise ValueError("Tên phim hoặc brief chưa hợp lệ.")
        keys = tuple(step_keys)
        if len(keys) != 11 or len(set(keys)) != 11:
            raise ValueError("Workflow phim cần 11 bước duy nhất.")
        if not isinstance(budget_usd,(int,float)) or not math.isfinite(budget_usd) or not 0 <= budget_usd <= 10000:
            raise ValueError("Ngân sách phim phải từ 0 đến 10.000 USD.")
        if aspect_ratio not in ("9:16","16:9"):
            raise ValueError("Tỷ lệ phim cần là 9:16 hoặc 16:9.")
        if review_mode not in ("owner","manager"):
            raise ValueError("Chế độ duyệt phim chưa hợp lệ.")
        if content_category not in ('', 'product', 'news'):
            raise ValueError('Loại nội dung chưa hợp lệ.')
        if source_plan_id:
            source_plan_id = _uuid(source_plan_id)
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("INSERT INTO runs(id,title,brief,budget_usd,source_plan_id,aspect_ratio,review_mode,content_category) VALUES(?,?,?,?,?,?,?,?)",
                       (run_id,title.strip(),brief.strip(),budget_usd,source_plan_id,aspect_ratio,review_mode,content_category))
            db.executemany("INSERT INTO steps(run_id,step_key) VALUES(?,?)", ((run_id,key) for key in keys))
            if emit_event:
                db.execute("INSERT INTO events(id,run_id,kind,payload_json) VALUES(?,?,?,?)",
                           (str(uuid4()),run_id,"run.started","{}"))
        (self.folder / "runs" / run_id).mkdir(parents=True, exist_ok=True, mode=0o700)
        return run_id

    def reserve_provider_request(self, run_id, step_key, provider, model, request, estimated_usd):
        """Create one paid attempt before any network call; unknown outcomes stay reserved."""
        run_id = _uuid(run_id)
        base_key = step_key.removeprefix('review_')
        if base_key not in ("brief","story","episode","shots","characters","environment",
                            "package","takes","edit","music","master") or not 0 <= estimated_usd <= 10000:
            raise ValueError("Bước hoặc giá dự trù model chưa hợp lệ.")
        if not isinstance(request,dict) or len(json.dumps(request)) > 50000:
            raise ValueError("Phiếu model quá lớn.")
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            run = db.execute("SELECT budget_usd FROM runs WHERE id=?",(run_id,)).fetchone()
            if not run:
                raise ValueError("Run không thuộc workflow này.")
            held = db.execute("""SELECT COALESCE(SUM(CASE WHEN actual_usd IS NULL THEN reserved_usd ELSE actual_usd END),0)
                FROM provider_requests WHERE run_id=?""",(run_id,)).fetchone()[0]
            if held + estimated_usd > run[0]:
                raise ValueError("Ngân sách run không đủ cho giá dự trù của model.")
            attempt = db.execute("SELECT COALESCE(MAX(attempt),0)+1 FROM provider_requests WHERE run_id=? AND step_key=?",
                                 (run_id,step_key)).fetchone()[0]
            request_id = str(uuid4())
            db.execute("""INSERT INTO provider_requests
                (id,run_id,step_key,attempt,provider,model,idempotency_key,reserved_usd,request_json)
                VALUES(?,?,?,?,?,?,?,?,?)""",(request_id,run_id,step_key,attempt,provider,model,
                f"{self.revision_id}/{run_id}/{step_key}/{attempt}",estimated_usd,
                json.dumps(request,ensure_ascii=False)))
            return request_id

    def provider_request(self, run_id, request_id):
        with self.connect() as db:
            row = db.execute("SELECT * FROM provider_requests WHERE id=? AND run_id=?",
                             (_uuid(request_id),_uuid(run_id))).fetchone()
        if not row:
            raise ValueError("Biên nhận model không thuộc run này.")
        return dict(row)

    def provider_requests(self, run_id):
        with self.connect() as db:
            return [dict(row) for row in db.execute(
                """SELECT id,step_key,attempt,provider,model,state,provider_job_id,
                reserved_usd,actual_usd,error,created_at FROM provider_requests
                WHERE run_id=? ORDER BY rowid DESC""", (_uuid(run_id),))]

    def live_revision(self):
        with self.connect() as db:
            return db.execute("SELECT revision FROM live_state WHERE id=1").fetchone()[0]

    def review_decisions(self, run_id):
        with self.connect() as db:
            return [dict(row) for row in db.execute(
                "SELECT * FROM review_decisions WHERE run_id=? ORDER BY rowid DESC",(_uuid(run_id),))]

    def manager_decide(self, run_id, step_key, reviewer_id, decision, reason):
        if decision not in ('approved','rejected') or not reason.strip():
            raise ValueError("Quyết định kiểm duyệt chưa hợp lệ.")
        if decision == 'approved':
            self.approve_step(run_id,step_key,reviewer_id=reviewer_id,reason=reason)
            return
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            run = db.execute("SELECT review_mode FROM runs WHERE id=?",(_uuid(run_id),)).fetchone()
            step = db.execute("SELECT state,attempt FROM steps WHERE run_id=? AND step_key=?",(run_id,step_key)).fetchone()
            if not run or run[0]!='manager' or not step or step[0]!='review':
                raise ValueError("Bước không chờ trưởng phòng duyệt.")
            db.execute("INSERT INTO review_decisions(run_id,step_key,attempt,reviewer_id,decision,reason) VALUES(?,?,?,?,?,?)",
                       (run_id,step_key,step[1],reviewer_id,decision,reason[:2000]))
            db.execute("UPDATE steps SET state='waiting_model',review_state='rejected',error=?,updated_at=CURRENT_TIMESTAMP WHERE run_id=? AND step_key=?",
                       (reason[:500],run_id,step_key))
            db.execute("INSERT INTO events(id,run_id,kind,payload_json) VALUES(?,?,?,?)",
                       (str(uuid4()),run_id,'step.rejected',json.dumps({'step_key':step_key,'attempt':step[1]})))

    def update_provider_request(self, run_id, request_id, state, *, job_id="", receipt=None, error="", actual_usd=None):
        if state not in ("sent","queued","running","succeeded","failed","uncertain"):
            raise ValueError("Trạng thái lượt model chưa hợp lệ.")
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT state FROM provider_requests WHERE id=? AND run_id=?",
                             (_uuid(request_id),_uuid(run_id))).fetchone()
            if not row:
                raise ValueError("Biên nhận model không thuộc run này.")
            if row[0] in ("succeeded","failed") and state != row[0]:
                raise ValueError("Biên nhận đã chốt; không ghi đè.")
            db.execute("""UPDATE provider_requests SET state=?,provider_job_id=CASE WHEN ?<>'' THEN ? ELSE provider_job_id END,
                receipt_json=CASE WHEN ? IS NOT NULL THEN ? ELSE receipt_json END,error=?,
                actual_usd=COALESCE(?,actual_usd) WHERE id=?""",
                (state,job_id,job_id,json.dumps(receipt,ensure_ascii=False) if receipt is not None else None,
                 json.dumps(receipt,ensure_ascii=False) if receipt is not None else None,error,actual_usd,request_id))

    def runs(self):
        with self.connect() as db:
            return [dict(row) for row in db.execute(
                "SELECT id,title,state,source_plan_id,created_at FROM runs ORDER BY created_at DESC,rowid DESC")]

    def increase_budget(self, run_id, new_usd):
        if not isinstance(new_usd,(int,float)) or not math.isfinite(new_usd) or not 0 <= new_usd <= 10000:
            raise ValueError("Trần API phải từ 0 đến 10.000 USD.")
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT budget_usd FROM runs WHERE id=?",(_uuid(run_id),)).fetchone()
            if not row or new_usd <= row[0]:
                raise ValueError("Trần mới phải lớn hơn trần hiện tại.")
            db.execute("UPDATE runs SET budget_usd=? WHERE id=?",(new_usd,run_id))

    def set_aspect_ratio(self, run_id, aspect_ratio):
        if aspect_ratio not in ("9:16","16:9"):
            raise ValueError("Tỷ lệ phim cần là 9:16 hoặc 16:9.")
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if not db.execute("SELECT 1 FROM runs WHERE id=?",(_uuid(run_id),)).fetchone():
                raise ValueError("Run không thuộc workflow này.")
            if db.execute("""SELECT 1 FROM artifacts WHERE run_id=? AND kind IN ('takes','exports')
                UNION SELECT 1 FROM provider_requests WHERE run_id=? AND step_key='takes'""",
                (run_id,run_id)).fetchone():
                raise ValueError("Đã có clip hoặc lượt model video; không thể đổi tỷ lệ run này.")
            db.execute("UPDATE runs SET aspect_ratio=? WHERE id=?",(aspect_ratio,run_id))

    def emit(self, run_id, kind, payload=None):
        if kind not in ("run.started","step.done","step.rejected","assignment.changed"):
            raise ValueError("Loại sự kiện n8n chưa hỗ trợ.")
        event_id = str(uuid4())
        with self.connect() as db:
            if not db.execute("SELECT 1 FROM runs WHERE id=?",(_uuid(run_id),)).fetchone():
                raise ValueError("Run không thuộc workflow này.")
            db.execute("INSERT INTO events(id,run_id,kind,payload_json) VALUES(?,?,?,?)",
                       (event_id,run_id,kind,json.dumps(payload or {},ensure_ascii=False)))
        return event_id

    def run(self, run_id):
        run_id = _uuid(run_id)
        with self.connect() as db:
            row = db.execute("SELECT * FROM runs WHERE id=?", (run_id,)).fetchone()
            if not row:
                raise ValueError("Run không thuộc workflow này.")
            steps = [dict(item) for item in db.execute(
                "SELECT * FROM steps WHERE run_id=? ORDER BY rowid", (run_id,))]
            artifacts = [dict(item) for item in db.execute(
                "SELECT id,step_key,kind,mime,bytes,metadata_json,created_at FROM artifacts WHERE run_id=? ORDER BY rowid",
                (run_id,))]
        return dict(row), steps, artifacts

    def save_artifact(self, run_id, step_key, kind, content, extension, mime, *, request_id=None, metadata=None):
        run_id = _uuid(run_id)
        if kind not in ("brief", "script", "shots", "images", "takes", "audio", "subtitles", "exports"):
            raise ValueError("Thư mục asset chưa được hỗ trợ.")
        if extension not in ("png", "jpg", "mp4", "mp3", "wav", "srt", "vtt", "json"):
            raise ValueError("Loại tệp chưa được hỗ trợ.")
        if not isinstance(content, bytes) or not content or len(content) > 512_000_000:
            raise ValueError("Asset rỗng hoặc quá lớn.")
        with self.connect() as db:
            if not db.execute("SELECT 1 FROM steps WHERE run_id=? AND step_key=?", (run_id,step_key)).fetchone():
                raise ValueError("Bước không thuộc run này.")
            if request_id:
                if not db.execute("SELECT 1 FROM provider_requests WHERE id=? AND run_id=?", (request_id,run_id)).fetchone():
                    raise ValueError("Biên nhận model không thuộc run này.")
                existing = db.execute("SELECT id FROM artifacts WHERE provider_request_id=? AND run_id=?",
                                      (request_id,run_id)).fetchone()
                if existing:
                    return existing[0], self.artifact_path(run_id,existing[0])
        folder = self.folder / "runs" / run_id / kind
        folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        artifact_id = str(uuid4())
        relative = f"runs/{run_id}/{kind}/{artifact_id}.{extension}"
        target = self.folder / relative
        temporary = target.with_suffix(target.suffix + ".part")
        try:
            with temporary.open("xb") as handle:
                os.fchmod(handle.fileno(), 0o600)
                handle.write(content)
                handle.flush()
                os.fsync(handle.fileno())
            temporary.replace(target)
            digest = hashlib.sha256(content).hexdigest()
            with self.connect() as db:
                db.execute("INSERT INTO artifacts(id,run_id,step_key,kind,relative_path,sha256,bytes,mime,provider_request_id,metadata_json) VALUES(?,?,?,?,?,?,?,?,?,?)",
                    (artifact_id,run_id,step_key,kind,relative,digest,len(content),mime,request_id,json.dumps(metadata or {},ensure_ascii=False)))
            return artifact_id, target
        except BaseException:
            temporary.unlink(missing_ok=True)
            target.unlink(missing_ok=True)
            raise

    def artifact_path(self, run_id, artifact_id):
        run_id = _uuid(run_id)
        artifact_id = _uuid(artifact_id)
        with self.connect() as db:
            row = db.execute("SELECT relative_path,sha256 FROM artifacts WHERE id=? AND run_id=?", (artifact_id,run_id)).fetchone()
        if not row:
            raise ValueError("Không tìm thấy asset trong run.")
        path = self.folder / row["relative_path"]
        if not path.is_file():
            raise ValueError("Asset đã mất hoặc thay đổi.")
        digest = hashlib.sha256()
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
        if digest.hexdigest() != row["sha256"]:
            raise ValueError("Asset đã mất hoặc thay đổi.")
        return path

    def artifact(self, run_id, artifact_id):
        run_id = _uuid(run_id)
        artifact_id = _uuid(artifact_id)
        with self.connect() as db:
            row = db.execute("SELECT * FROM artifacts WHERE id=? AND run_id=?", (artifact_id,run_id)).fetchone()
        if not row:
            raise ValueError("Không tìm thấy asset trong run.")
        return dict(row), self.artifact_path(run_id, artifact_id)

    def step(self, run_id, step_key):
        with self.connect() as db:
            row = db.execute("SELECT * FROM steps WHERE run_id=? AND step_key=?",
                             (_uuid(run_id),step_key)).fetchone()
        if not row:
            raise ValueError("Bước không thuộc run này.")
        return dict(row)

    def shot_manifest(self, run_id):
        with self.connect() as db:
            return [dict(row) for row in db.execute('''SELECT shot_key,prompt,seconds,source_attempt,position
                FROM shot_manifest WHERE run_id=? ORDER BY position''',(_uuid(run_id),))]

    def questions(self, run_id):
        with self.connect() as db:
            return [dict(row) for row in db.execute('''SELECT * FROM film_questions WHERE run_id=?
                ORDER BY rowid DESC''',(_uuid(run_id),))]

    def ask_question(self, run_id, step_key, question, options, target_department_id='', target_agent_id=''):
        run_id = _uuid(run_id)
        if not isinstance(question,str) or not 10 <= len(question.strip()) <= 1000:
            raise ValueError('Câu hỏi của bước phim chưa hợp lệ.')
        options = [str(item).strip()[:120] for item in options if isinstance(item,str) and item.strip()][:3]
        if not options:
            options = ['Tiếp tục theo giả định hợp lý và ghi rõ giả định',
                       'Chỉ dùng dữ liệu đã kiểm chứng; ghi rõ phần còn thiếu']
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            step = db.execute('SELECT state FROM steps WHERE run_id=? AND step_key=?',(run_id,step_key)).fetchone()
            if not step or step['state']!='running':
                raise ValueError('Bước không ở trạng thái cần làm rõ.')
            prior = db.execute('SELECT COUNT(*) FROM film_questions WHERE run_id=? AND step_key=?',
                               (run_id,step_key)).fetchone()[0]
            if prior>=2 or not target_agent_id or db.execute('''SELECT 1 FROM film_questions
                WHERE run_id=? AND step_key=? AND target_department_id=?''',
                (run_id,step_key,target_department_id)).fetchone():
                status = 'waiting_owner'
            else:
                status = 'pending'
            question_id = str(uuid4())
            db.execute('''INSERT INTO film_questions(id,run_id,step_key,question,options_json,
                target_department_id,target_agent_id,status) VALUES (?,?,?,?,?,?,?,?)''',
                (question_id,run_id,step_key,question.strip(),json.dumps(options,ensure_ascii=False),
                 target_department_id,target_agent_id,status))
            db.execute('''UPDATE steps SET state=?,error=?,updated_at=CURRENT_TIMESTAMP
                WHERE run_id=? AND step_key=?''',
                ('waiting_internal' if status=='pending' else 'waiting_input',
                 'Đang hỏi phòng liên quan.' if status=='pending' else question.strip()[:500],run_id,step_key))
            return question_id,status

    def answer_question(self, run_id, question_id, answer, *, owner=False):
        run_id = _uuid(run_id)
        if not isinstance(answer,str) or not 1 <= len(answer.strip()) <= 4000:
            raise ValueError('Câu trả lời cần từ 1 đến 4.000 ký tự.')
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            question = db.execute('SELECT * FROM film_questions WHERE id=? AND run_id=?',
                                  (_uuid(question_id),run_id)).fetchone()
            if not question or question['status'] != ('waiting_owner' if owner else 'running'):
                raise ValueError('Câu hỏi không còn chờ trả lời.')
            step = db.execute('SELECT state,request_json FROM steps WHERE run_id=? AND step_key=?',
                              (run_id,question['step_key'])).fetchone()
            if not step or step['state'] != ('waiting_input' if owner else 'waiting_internal'):
                raise ValueError('Bước phim đã thay đổi trong lúc làm rõ.')
            packet = json.loads(step['request_json'])
            answers = packet.get('clarifications',[])
            answers.append({'question':question['question'],'answer':answer.strip(),
                            'source':'owner' if owner else 'internal','department_id':question['target_department_id']})
            db.execute('''UPDATE film_questions SET status='answered',answer=?,answered_at=CURRENT_TIMESTAMP
                WHERE id=?''',(answer.strip(),question_id))
            db.execute('''UPDATE steps SET state='queued',request_json=?,error='',updated_at=CURRENT_TIMESTAMP
                WHERE run_id=? AND step_key=?''',(json.dumps({'clarifications':answers},ensure_ascii=False),
                                                 run_id,question['step_key']))
            return question['step_key']

    def escalate_question(self, run_id, question_id, error=''):
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute("SELECT step_key FROM film_questions WHERE id=? AND run_id=? AND status='running'",
                             (_uuid(question_id),_uuid(run_id))).fetchone()
            if not row:
                return False
            db.execute("UPDATE film_questions SET status='waiting_owner',answer=? WHERE id=?",
                       (str(error)[:500],question_id))
            db.execute("UPDATE steps SET state='waiting_input',error=?,updated_at=CURRENT_TIMESTAMP WHERE run_id=? AND step_key=?",
                       (str(error)[:500] or 'Phòng liên quan chưa giải quyết được.',run_id,row['step_key']))
            return True

    @staticmethod
    def _validate_shots(items):
        if not isinstance(items,list) or not 1 <= len(items) <= 100:
            raise ValueError('Shot list cần 1–100 shot có cấu trúc.')
        seen = set()
        for item in items:
            if not isinstance(item,dict) or set(item)!={'key','prompt','seconds'}:
                raise ValueError('Mỗi shot cần key, prompt và thời lượng.')
            key,prompt,seconds = item['key'],item['prompt'],item['seconds']
            if (not isinstance(key,str) or not key.startswith('S') or not key[1:].isdigit()
                    or len(key)>8 or key in seen or not isinstance(prompt,str)
                    or not 10 <= len(prompt.strip()) <= 2000 or type(seconds) not in (int,float)
                    or not 1 <= seconds <= 60):
                raise ValueError('Shot list có key, prompt hoặc thời lượng chưa hợp lệ.')
            seen.add(key)

    @staticmethod
    def _require_asset_coverage(db, run_id, step_key, result):
        manifest = [row[0] for row in db.execute('''SELECT shot_key FROM shot_manifest
            WHERE run_id=? ORDER BY position''',(run_id,))]
        if not manifest or step_key not in ('takes','edit','music','master'):
            return
        if step_key=='master':
            asset = db.execute('SELECT metadata_json FROM artifacts WHERE id=? AND run_id=? AND step_key=?',
                               (result.get('artifact_id'),run_id,step_key)).fetchone()
            if not asset:
                raise ValueError('Master chưa có asset hợp lệ.')
            metadata = json.loads(asset[0])
            shot_ids = metadata.get('shot_ids') or []
            if len(shot_ids)!=len(manifest):
                raise ValueError('Master chưa có đủ shot theo manifest.')
            found = []
            for asset_id in shot_ids:
                row = db.execute('SELECT metadata_json FROM artifacts WHERE id=? AND run_id=? AND kind=?',
                                 (asset_id,run_id,'takes')).fetchone()
                found.append(json.loads(row[0]).get('shot_key') if row else None)
            if found != manifest:
                raise ValueError('Master ghép sai thứ tự shot trong manifest.')
            return
        kind = {'takes':'takes','edit':'subtitles','music':'audio'}[step_key]
        found = []
        for asset_id in result.get('artifact_ids') or [result.get('artifact_id')]:
            row = db.execute('''SELECT metadata_json FROM artifacts WHERE id=? AND run_id=?
                AND step_key=? AND kind=?''',(asset_id,run_id,step_key,kind)).fetchone()
            found.append(json.loads(row[0]).get('shot_key') if row else None)
        if sorted(found,key=str)!=sorted(manifest):
            raise ValueError('Chưa đủ đúng một asset cho mỗi shot trong manifest.')

    def require_queued(self, run_id, step_key, *, allow_review=False):
        step = self.step(run_id,step_key)
        if step["state"] != "queued" and not (allow_review and step["state"] == "review"):
            raise ValueError("n8n chưa mở bước này hoặc bước đang chờ duyệt.")
        return step

    def review_step(self, run_id, step_key, result):
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            step = db.execute("SELECT state,result_json FROM steps WHERE run_id=? AND step_key=?",
                              (_uuid(run_id),step_key)).fetchone()
            if not step or step[0] not in ("queued","running","review"):
                raise ValueError("Bước chưa được n8n mở để giao kết quả.")
            if step_key in ("takes","music","edit") and step[0] == "review":
                previous = json.loads(step["result_json"])
                artifact_ids = list(previous.get("artifact_ids") or [previous.get("artifact_id")])
                artifact_ids = [item for item in artifact_ids if item]
                if result.get("artifact_id") and result["artifact_id"] not in artifact_ids:
                    artifact_ids.append(result["artifact_id"])
                result = {**result,"artifact_ids":artifact_ids}
            elif step_key in ("takes","music","edit") and result.get("artifact_id"):
                result = {**result,"artifact_ids":[result["artifact_id"]]}
            db.execute("""UPDATE steps SET state='review',review_state='pending',result_json=?,error='',
                updated_at=CURRENT_TIMESTAMP WHERE run_id=? AND step_key=?""",
                (json.dumps(result,ensure_ascii=False),run_id,step_key))

    def remove_shot_draft(self, run_id, step_key, artifact_id):
        """Remove one draft from owner review; retain the file as an audit artifact."""
        if step_key not in ('takes','edit','music'):
            raise ValueError('Chỉ có thể thay clip, phụ đề hoặc cue nhạc trong bản nháp.')
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            step = db.execute('''SELECT s.state,s.result_json,r.review_mode FROM steps s
                JOIN runs r ON r.id=s.run_id WHERE s.run_id=? AND s.step_key=?''',
                (_uuid(run_id),step_key)).fetchone()
            if not step or step['state']!='review' or step['review_mode']!='owner':
                raise ValueError('Chỉ chủ công ty được thay asset trước khi duyệt bước.')
            result = json.loads(step['result_json'])
            ids = list(result.get('artifact_ids') or [result.get('artifact_id')])
            if artifact_id not in ids:
                raise ValueError('Asset không nằm trong bản nháp đang chờ duyệt.')
            row = db.execute('SELECT metadata_json FROM artifacts WHERE id=? AND run_id=? AND step_key=?',
                             (_uuid(artifact_id),run_id,step_key)).fetchone()
            if not row:
                raise ValueError('Asset không thuộc bước này.')
            remaining = [item for item in ids if item!=artifact_id]
            metadata = json.loads(row['metadata_json'])
            metadata['superseded'] = True
            db.execute('UPDATE artifacts SET metadata_json=? WHERE id=?',
                       (json.dumps(metadata,ensure_ascii=False),artifact_id))
            packet = ({'artifact_id':remaining[-1],'artifact_ids':remaining} if remaining else {})
            db.execute('''UPDATE steps SET state=?,result_json=?,error='',updated_at=CURRENT_TIMESTAMP
                WHERE run_id=? AND step_key=?''',
                ('review' if remaining else 'queued',json.dumps(packet),run_id,step_key))

    def approve_step(self, run_id, step_key, *, reviewer_id="", reason=""):
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            step = db.execute("SELECT * FROM steps WHERE run_id=? AND step_key=?",
                              (_uuid(run_id),step_key)).fetchone()
            if not step or step["state"] != "review":
                raise ValueError("Bước chưa có kết quả chờ duyệt.")
            run = db.execute("SELECT review_mode FROM runs WHERE id=?",(run_id,)).fetchone()
            if run[0]=='manager' and not reviewer_id:
                raise ValueError("Run tự động cần trưởng phòng duyệt và ghi biên bản.")
            if run[0]=='owner' and reviewer_id:
                raise ValueError("Run này do chủ công ty duyệt.")
            if db.execute("""SELECT 1 FROM provider_requests WHERE run_id=? AND step_key=?
                AND state IN ('prepared','sent','queued','running','uncertain')""",
                (run_id,step_key)).fetchone():
                raise ValueError("Còn lượt model chưa có biên nhận cuối; đối soát trước khi duyệt bước.")
            result = json.loads(step["result_json"])
            if not result.get("artifact_id"):
                raise ValueError("Chưa có asset thật cho bước này.")
            if step_key=='shots' and 'shots' not in result:
                origin = db.execute('SELECT metadata_json FROM artifacts WHERE id=? AND run_id=?',
                                    (result['artifact_id'],run_id)).fetchone()
                if origin and json.loads(origin[0]).get('source')=='direct_text_model':
                    raise ValueError('Shot list model chưa có manifest theo từng shot; cần làm lại bước shots.')
            if step_key=='shots' and 'shots' in result:
                self._validate_shots(result['shots'])
                existing = db.execute('SELECT 1 FROM shot_manifest WHERE run_id=? LIMIT 1',(run_id,)).fetchone()
                if existing:
                    raise ValueError('Shot manifest đã chốt; cần tạo run mới nếu đổi shot list.')
                db.executemany('''INSERT INTO shot_manifest(run_id,shot_key,prompt,seconds,source_attempt,position)
                    VALUES(?,?,?,?,?,?)''',((run_id,item['key'],item['prompt'].strip(),item['seconds'],step['attempt'],index)
                    for index,item in enumerate(result['shots'])))
            self._require_asset_coverage(db,run_id,step_key,result)
            asset_ids = result.get("artifact_ids") or [result["artifact_id"]]
            for artifact_id in asset_ids:
                artifact = db.execute("SELECT metadata_json FROM artifacts WHERE id=? AND run_id=? AND step_key=?",
                                      (artifact_id,run_id,step_key)).fetchone()
                if not artifact:
                    raise ValueError("Asset của bước đã mất hoặc sai run.")
                if step_key in ("characters","environment","takes","music","edit","master"):
                    metadata = json.loads(artifact[0])
                    metadata["approved"] = True
                    db.execute("UPDATE artifacts SET metadata_json=? WHERE id=?",
                               (json.dumps(metadata,ensure_ascii=False),artifact_id))
            db.execute("""UPDATE steps SET state='done',review_state='approved',updated_at=CURRENT_TIMESTAMP
                WHERE run_id=? AND step_key=?""",(run_id,step_key))
            if reviewer_id:
                db.execute("INSERT INTO review_decisions(run_id,step_key,attempt,reviewer_id,decision,reason) VALUES(?,?,?,?,?,?)",
                           (run_id,step_key,step['attempt'],reviewer_id,'approved',reason[:2000]))
            db.execute("INSERT INTO events(id,run_id,kind,payload_json) VALUES(?,?,?,?)",
                       (str(uuid4()),run_id,"step.done",json.dumps({"step_key":step_key,
                        "attempt":step["attempt"],"artifact_id":result["artifact_id"]})))

    def retry_waiting_step(self, run_id, step_key):
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT state,review_state,attempt FROM steps WHERE run_id=? AND step_key=?",
                             (_uuid(run_id),step_key)).fetchone()
            if not row or row[0] != "waiting_model":
                raise ValueError("Bước này không chờ cấu hình model.")
            latest = db.execute("""SELECT state,actual_usd FROM provider_requests WHERE run_id=? AND step_key=?
                ORDER BY attempt DESC LIMIT 1""",(run_id,step_key)).fetchone()
            if latest and not (latest['state']=='failed' and latest['actual_usd']==0) and row['review_state']!='rejected':
                raise ValueError("Bước có lượt provider; đối soát trước khi thử lại.")
            if db.execute("""SELECT 1 FROM provider_requests WHERE run_id=? AND step_key IN (?,?)
                AND state IN ('prepared','sent','queued','running','uncertain')""",
                          (run_id,step_key,'review_'+step_key)).fetchone():
                raise ValueError("Còn lượt model chưa đối soát; không thể thử lại.")
            db.execute("""UPDATE steps SET state='queued',attempt=attempt+CASE WHEN review_state='rejected' THEN 1 ELSE 0 END,
                review_state='pending',updated_at=CURRENT_TIMESTAMP WHERE run_id=? AND step_key=?""",(run_id,step_key))

    def retry_manager_review(self, run_id, step_key):
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute("""SELECT s.state,s.error,s.attempt,r.review_mode FROM steps s JOIN runs r ON r.id=s.run_id
                WHERE s.run_id=? AND s.step_key=?""",(_uuid(run_id),step_key)).fetchone()
            if not row or row['review_mode']!='manager' or row['state']!='review' or not row['error']:
                raise ValueError('Bước không có lỗi kiểm duyệt để thử lại.')
            latest = db.execute('''SELECT state,actual_usd FROM provider_requests WHERE run_id=? AND step_key=?
                ORDER BY attempt DESC LIMIT 1''',(run_id,'review_'+step_key)).fetchone()
            if latest and (latest['state']!='failed' or latest['actual_usd']!=0):
                raise ValueError('Đã có lượt model kiểm duyệt; cần đối soát trước khi thử lại.')
            db.execute("UPDATE steps SET error='',review_retry_count=review_retry_count+CASE WHEN ? IS NULL THEN 0 ELSE 1 END,updated_at=CURRENT_TIMESTAMP WHERE run_id=? AND step_key=?",
                       (latest['state'] if latest else None,run_id,step_key))

    def reconcile_manager_review(self, run_id, step_key):
        """Apply an already saved decision without another provider request."""
        run_id = _uuid(run_id)
        with self.connect() as db:
            row = db.execute('''SELECT s.state,s.attempt,s.review_retry_count,r.review_mode FROM steps s
                JOIN runs r ON r.id=s.run_id WHERE s.run_id=? AND s.step_key=?''',(run_id,step_key)).fetchone()
            if not row or row['review_mode']!='manager':
                raise ValueError('Bước này không dùng trưởng phòng tự động.')
            if row['state']=='done':
                return 'already_applied'
            if row['state']!='review':
                raise ValueError('Bước không chờ trưởng phòng duyệt.')
            receipt = db.execute('''SELECT state,receipt_json FROM provider_requests WHERE run_id=?
                AND step_key=? AND attempt=?''',
                (run_id,'review_'+step_key,row['attempt']+1+row['review_retry_count'])).fetchone()
        if not receipt or receipt['state']!='succeeded' or not receipt['receipt_json']:
            raise ValueError('Chưa có biên nhận quyết định cuối; đối soát provider trước, không tự gửi lại.')
        data = json.loads(receipt['receipt_json'])
        decision,reason,reviewer = data.get('decision'),data.get('reason'),data.get('reviewer_id')
        if decision not in ('approved','rejected') or not isinstance(reason,str) or not reason.strip() or not reviewer:
            raise ValueError('Biên nhận cũ thiếu quyết định; admin cần đối soát thủ công.')
        self.manager_decide(run_id,step_key,reviewer,decision,reason)
        return decision

    def backup(self, destination):
        """Consistent SQLite snapshot; media files are exported separately."""
        destination = Path(destination)
        destination.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        with closing(sqlite3.connect(self.db_path)) as source, closing(sqlite3.connect(destination)) as target:
            source.backup(target)
            if target.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise ValueError("Bản sao workflow chưa toàn vẹn.")
        destination.chmod(0o600)
        return destination
