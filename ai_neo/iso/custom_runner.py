"""Reviewed custom n8n dispatch with tenant-scoped, idempotent step callbacks.

n8n opens each step node. The existing office worker executes tasks and the
backend enforces approved predecessor tasks before claiming a dependent task.
"""

import hmac
import json
import time
from urllib.error import HTTPError
from urllib.request import Request, ProxyHandler, build_opener
from urllib.parse import urlsplit
from uuid import UUID, uuid4

from ai_neo.errors import NotFound
from ai_neo.n8n import client
from .company_builder import validate_blueprint
from .custom_graph import compile_graph, graph_hash

SCHEMA = '''
CREATE TABLE IF NOT EXISTS custom_workflow_releases (
 company_id TEXT PRIMARY KEY REFERENCES companies(id) ON DELETE CASCADE,
 build_id TEXT NOT NULL REFERENCES iso_company_builds(id) ON DELETE CASCADE,
 workflow_id TEXT NOT NULL DEFAULT '', webhook_path TEXT NOT NULL,
 callback_credential_id TEXT NOT NULL DEFAULT '', run_credential_id TEXT NOT NULL DEFAULT '',
 graph_hash TEXT NOT NULL DEFAULT '', state TEXT NOT NULL DEFAULT 'preparing'
 CHECK(state IN ('preparing','active','uncertain')),
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, published_at TEXT
);
CREATE TABLE IF NOT EXISTS custom_workflow_runs (
 id TEXT PRIMARY KEY, company_id TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
 build_id TEXT NOT NULL REFERENCES iso_company_builds(id) ON DELETE CASCADE,
 owner_id TEXT NOT NULL REFERENCES users(id), request_id TEXT NOT NULL,
 brief TEXT NOT NULL, state TEXT NOT NULL DEFAULT 'dispatching'
 CHECK(state IN ('dispatching','dispatched','uncertain')),
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
 UNIQUE(company_id,request_id)
);
CREATE TABLE IF NOT EXISTS custom_workflow_tasks (
 run_id TEXT NOT NULL REFERENCES custom_workflow_runs(id) ON DELETE CASCADE,
 step_key TEXT NOT NULL, task_id TEXT NOT NULL UNIQUE REFERENCES tasks(id) ON DELETE CASCADE,
 PRIMARY KEY(run_id,step_key)
);
'''


def _release(db, company):
    return db.execute('SELECT * FROM custom_workflow_releases WHERE company_id=?', (company,)).fetchone()


def _matches(remote, expected_hash, *, published=False):
    try:
        graph = remote.get('activeVersion') if published else remote
        return bool(graph and (not published or remote.get('activeVersionId'))
                    and graph_hash(graph) == expected_hash)
    except (KeyError, TypeError, ValueError):
        return False


def _blueprint(db, company):
    row = db.execute("""SELECT * FROM iso_company_builds WHERE company_id=? AND state='applied'
        ORDER BY applied_at DESC LIMIT 1""", (company,)).fetchone()
    if not row:
        raise ValueError('Chủ công ty cần duyệt đề án Liêm ISO trước khi phát hành n8n.')
    spec = validate_blueprint(json.loads(row['spec_json']))
    return row, spec


def release_status(store, owner, company):
    with store.connect() as db:
        if not db.execute('''SELECT 1 FROM companies c JOIN users u ON u.id=? AND u.is_active=1
            WHERE c.id=? AND (c.owner_id=u.id OR u.role='admin')''', (owner,company)).fetchone():
            raise NotFound
        row = _release(db, company)
        return dict(row) if row else None


def _step_admission(db, company, spec):
    """One local preflight shared by the ISO page and run creation."""
    steps = db.execute("""SELECT id,name,role_id FROM workflow_steps WHERE company_id=?
        AND studio_key='' ORDER BY position""", (company,)).fetchall()
    if len(steps) != len(spec['steps']) or any(row['name'] != step['name'] for row, step in zip(steps, spec['steps'])):
        return [], {}, ['Bảng bước local khác đề án đã duyệt; cần đối soát trước khi chạy.']
    rows, assigned, problems = [], {}, []
    for row, step in zip(steps, spec['steps']):
        issues = []
        if step['connector_key']:
            issues.append('Connector chưa có adapter và credential đã xác minh.')
        if step['kind'] not in ('custom', 'script'):
            issues.append('Loại bước này chưa có runner custom.')
        if not step['review']:
            issues.append('Runner hiện cần chủ duyệt từng bước.')
        agent = db.execute('''SELECT a.id,a.name FROM workflow_role_slots s
            JOIN workflow_role_assignments x ON x.role_slot_id=s.id AND x.ended_at IS NULL
            JOIN agents a ON a.id=x.agent_id AND a.status='active' AND a.company_id=s.company_id
            WHERE s.company_id=? AND s.role_id=?''', (company,row['role_id'])).fetchone()
        if not agent:
            issues.append('Chưa có nhân sự đang hoạt động giữ vị trí này.')
        model = db.execute('''SELECT m.*,mc.requires_key AS catalog_requires_key FROM roles r
            JOIN departments d ON d.id=r.department_id
            JOIN model_connections m ON m.id=d.model_id AND m.company_id=d.company_id
            LEFT JOIN model_catalog mc ON mc.id=m.catalog_id
            WHERE r.id=? AND d.company_id=? AND m.enabled=1 AND m.modality='text' ''',
            (row['role_id'],company)).fetchone()
        if not model:
            issues.append('Phòng phụ trách chưa có model văn bản đang bật.')
        else:
            from ai_neo.workers.models import model_token
            try:
                model_token(dict(model))
            except (ValueError, RuntimeError) as error:
                issues.append(str(error))
            local = (urlsplit(model['base_url']).hostname or '').lower() in (
                'ollama','localhost','127.0.0.1','host.docker.internal')
            if not local and not (model['pricing_confirmed'] or
                    model['input_cost_per_million'] + model['output_cost_per_million'] > 0):
                issues.append('Chưa xác nhận đơn giá model.')
            if not local and model['input_cost_per_million'] + model['output_cost_per_million'] > 0:
                issues.append('Model có phí cần cổng giữ/thu credit trước khi chạy custom.')
        if agent:
            assigned[step['key']] = agent['id']
        rows.append({'key':step['key'],'name':step['name'],
                     'agent': agent['name'] if agent else '',
                     'model': model['name'] if model else '', 'issues':issues})
        problems.extend(f"{step['name']}: {issue}" for issue in issues)
    return rows, assigned, problems


def readiness(store, owner, company):
    """Expose local admission reasons without a network request or any secret."""
    with store.connect() as db:
        store._owned(db, owner, company)
        release = _release(db, company)
        applied = db.execute("""SELECT spec_json FROM iso_company_builds WHERE company_id=? AND state='applied'
            ORDER BY applied_at DESC LIMIT 1""", (company,)).fetchone()
        if not applied:
            return {'ready':False,'release':'chưa phát hành','steps':[],
                    'issues':['Liêm ISO cần soạn đề án và chủ công ty duyệt trước.']}
        spec = validate_blueprint(json.loads(applied['spec_json']))
        steps, _, issues = _step_admission(db, company, spec)
        state = release['state'] if release else 'chưa phát hành'
        if state != 'active':
            issues.append('Admin cần phát hành và kiểm chứng graph custom trên n8n.')
        if db.execute("SELECT 1 FROM custom_workflow_runs WHERE company_id=? AND state IN ('dispatching','uncertain') LIMIT 1", (company,)).fetchone():
            issues.append('Có lượt n8n chưa đối soát; kiểm biên nhận trước khi nhận lượt mới.')
        return {'ready':not issues,'release':state,'steps':steps,'issues':issues}


def recent_runs(store, owner, company):
    with store.connect() as db:
        store._owned(db, owner, company)
        return [dict(row) for row in db.execute('''SELECT r.id,r.created_at,r.state,
            COUNT(x.step_key) AS total_steps,
            SUM(CASE WHEN o.status='planned' THEN 0 ELSE 1 END) AS opened_steps
            FROM custom_workflow_runs r
            LEFT JOIN custom_workflow_tasks x ON x.run_id=r.id
            LEFT JOIN task_outputs o ON o.task_id=x.task_id
            WHERE r.company_id=? GROUP BY r.id ORDER BY r.created_at DESC,r.rowid DESC LIMIT 10''', (company,))]


def reconcile_run(store, owner, company, run_id):
    """Unblock work only after every n8n step callback has a local receipt."""
    with store.connect() as db:
        db.execute('BEGIN IMMEDIATE')
        store._owned(db, owner, company)
        run = db.execute('SELECT * FROM custom_workflow_runs WHERE id=? AND company_id=?', (run_id,company)).fetchone()
        if not run or run['state'] not in ('dispatching','uncertain'):
            raise ValueError('Lượt n8n này không cần đối soát.')
        release = _release(db, company)
        if not release or release['state'] != 'active' or release['build_id'] != run['build_id']:
            raise ValueError('Graph n8n chưa ở trạng thái đã kiểm chứng; admin cần đối soát bản phát hành.')
        total, missing = db.execute('''SELECT COUNT(*),SUM(CASE WHEN o.status='planned' THEN 1 ELSE 0 END)
            FROM custom_workflow_tasks x JOIN task_outputs o ON o.task_id=x.task_id WHERE x.run_id=?''',
            (run_id,)).fetchone()
        if not total or missing:
            db.execute("UPDATE custom_workflow_runs SET state='uncertain' WHERE id=?", (run_id,))
            return {'state':'uncertain','missing':missing or total}
        db.execute("UPDATE custom_workflow_runs SET state='dispatched' WHERE id=?", (run_id,))
        return {'state':'dispatched','missing':0}


def publish(store, admin, company):
    """Only an applied, connector-free blueprint can dispatch office tasks."""
    with store.connect() as db:
        store._require_admin(db, admin)
    client._configuration(iso=True)
    client.run_header_value('custom-step/' + company)
    existing = None
    with store.connect() as db:
        db.execute('BEGIN IMMEDIATE')
        store._require_admin(db, admin)
        build, spec = _blueprint(db, company)
        if any(step['connector_key'] for step in spec['steps']):
            raise ValueError('Đề án còn bước dùng connector ngoài. Cần adapter/credential đã xác minh trước khi phát hành.')
        if any(step['kind'] not in ('custom','script') for step in spec['steps']):
            raise ValueError('Graph này chỉ hỗ trợ bước văn bản custom/script; media cần adapter riêng.')
        if any(not step['review'] for step in spec['steps']):
            raise ValueError('Graph văn bản hiện cần chủ công ty duyệt từng bước; bật review trong đề án trước khi phát hành.')
        previous = _release(db, company)
        if previous:
            if previous['state'] == 'active' and previous['build_id'] == build['id']:
                existing = dict(previous)
            else:
                raise ValueError('Đợt phát hành trước cần đối soát hoặc gỡ trước khi tạo bản mới.')
        else:
            webhook_path = uuid4().hex
            db.execute('''INSERT INTO custom_workflow_releases(company_id,build_id,webhook_path)
                VALUES(?,?,?)''', (company,build['id'],webhook_path))
    if existing:
        remote = client.fetch_workflow_data(existing['workflow_id'], iso=True)
        if _matches(remote, existing['graph_hash'], published=True):
            return existing['workflow_id']
        raise ValueError('Graph n8n đã đổi hoặc bị tắt; cần đối soát trước khi nhận việc mới.')
    build_id = build['id']
    try:
        callback = client.create_header_credential('Custom step ' + build_id, 'X-Custom-Step',
            client.run_header_value('custom-step/' + build_id), iso=True)
        with store.connect() as db:
            db.execute('UPDATE custom_workflow_releases SET callback_credential_id=? WHERE company_id=?',
                       (callback,company))
        run_auth = client.create_header_credential('Custom run ' + build_id, 'X-Custom-Run',
            client.run_header_value('custom-run/' + build_id), iso=True)
        with store.connect() as db:
            db.execute('UPDATE custom_workflow_releases SET run_credential_id=? WHERE company_id=?',
                       (run_auth,company))
        graph = compile_graph(company,build_id,spec,callback,run_auth,webhook_path)
        remote_id = client.create_workflow(graph, iso=True)
        with store.connect() as db:
            db.execute('''UPDATE custom_workflow_releases SET workflow_id=?,graph_hash=? WHERE company_id=?''',
                       (remote_id,graph_hash(graph),company))
        remote = client.fetch_workflow_data(remote_id, iso=True)
        if remote.get('name') != graph['name'] or not _matches(remote, graph_hash(graph)):
            raise ValueError('Graph n8n khác đề án đã duyệt; kiểm tra editor trước khi bật.')
        client.publish_workflow(remote_id, iso=True)
        remote = client.fetch_workflow_data(remote_id, iso=True)
        if not _matches(remote, graph_hash(graph), published=True):
            raise ValueError('n8n chưa xác nhận phiên bản graph đang bật.')
        with store.connect() as db:
            db.execute("""UPDATE custom_workflow_releases SET state='active',published_at=CURRENT_TIMESTAMP
                WHERE company_id=? AND build_id=? AND workflow_id=?""", (company,build_id,remote_id))
        return remote_id
    except Exception:
        with store.connect() as db:
            db.execute("UPDATE custom_workflow_releases SET state='uncertain' WHERE company_id=? AND state='preparing'", (company,))
        raise


def reconcile(store, admin, company):
    """Adopt only a uniquely identified graph with saved credentials and exact hash."""
    with store.connect() as db:
        store._require_admin(db, admin)
        release = _release(db, company)
        build, spec = _blueprint(db, company)
        if not release or release['state'] not in ('preparing','uncertain') or release['build_id'] != build['id']:
            raise ValueError('Không có phát hành custom chưa rõ cần đối soát.')
        saved = dict(release)
    if not saved['callback_credential_id'] or not saved['run_credential_id']:
        raise ValueError('Thiếu biên nhận credential n8n. Admin cần kiểm tra tài nguyên trước khi phát hành lại.')
    graph = compile_graph(company,build['id'],spec,saved['callback_credential_id'],
                          saved['run_credential_id'],saved['webhook_path'])
    expected = graph_hash(graph)
    remote_id = saved['workflow_id']
    if not remote_id:
        found = client._request('GET','/api/v1/workflows',query={'name':graph['name'],'limit':'2'},iso=True)
        matches = [item['id'] for item in found.get('data',[]) if item.get('name') == graph['name']]
        if len(matches) != 1 or found.get('nextCursor'):
            raise ValueError('Chưa tìm thấy duy nhất graph custom trên n8n; admin cần kiểm tra thủ công.')
        remote_id = matches[0]
    remote = client.fetch_workflow_data(remote_id, iso=True)
    if remote.get('name') != graph['name'] or not _matches(remote, expected):
        raise ValueError('Graph n8n khác đề án đã duyệt; không tự nhận làm bản phát hành.')
    if not _matches(remote, expected, published=True):
        client.publish_workflow(remote_id, iso=True)
        remote = client.fetch_workflow_data(remote_id, iso=True)
    if not _matches(remote, expected, published=True):
        raise ValueError('n8n chưa xác nhận graph custom đang bật.')
    with store.connect() as db:
        db.execute('BEGIN IMMEDIATE')
        current = _release(db, company)
        if not current or current['state'] not in ('preparing','uncertain') or current['build_id'] != build['id']:
            raise ValueError('Trạng thái phát hành đã thay đổi.')
        db.execute('''UPDATE custom_workflow_releases SET workflow_id=?,graph_hash=?,state='active',
            published_at=CURRENT_TIMESTAMP WHERE company_id=?''', (remote_id,expected,company))
    return remote_id


def start(store, owner, company, brief, request_id):
    if not isinstance(brief,str) or not 10 <= len(brief.strip()) <= 6000:
        raise ValueError('Mô tả công việc cần từ 10 đến 6.000 ký tự.')
    try:
        UUID(request_id)
    except (TypeError, ValueError):
        raise ValueError('Mã lượt chạy chưa hợp lệ.') from None
    with store.connect() as db:
        store._owned(db, owner, company)
        previous = db.execute('SELECT * FROM custom_workflow_runs WHERE company_id=? AND request_id=?',
                              (company,request_id)).fetchone()
        if previous:
            if previous['brief'] != brief.strip() or previous['owner_id'] != owner:
                raise ValueError('Mã lượt chạy đã dùng cho yêu cầu khác.')
            return dict(previous)
        release = _release(db, company)
        build, spec = _blueprint(db, company)
        if not release or release['state'] != 'active' or release['build_id'] != build['id']:
            raise ValueError('Workflow custom chưa được admin phát hành và kiểm chứng trên n8n.')
        if db.execute("SELECT 1 FROM custom_workflow_runs WHERE company_id=? AND state IN ('dispatching','uncertain') LIMIT 1", (company,)).fetchone():
            raise ValueError('Có lượt n8n chưa đối soát; kiểm biên nhận trước khi chạy lượt mới.')
        _, _, issues = _step_admission(db, company, spec)
        if issues:
            raise ValueError(issues[0])
    remote = client.fetch_workflow_data(release['workflow_id'], iso=True)
    if not _matches(remote, release['graph_hash'], published=True):
        raise ValueError('Graph n8n đã đổi hoặc bị tắt; admin cần đối soát trước khi chạy.')
    with store.connect() as db:
        db.execute('BEGIN IMMEDIATE')
        store._owned(db, owner, company)
        previous = db.execute('SELECT * FROM custom_workflow_runs WHERE company_id=? AND request_id=?',
                              (company,request_id)).fetchone()
        if previous:
            if previous['brief'] != brief.strip() or previous['owner_id'] != owner:
                raise ValueError('Mã lượt chạy đã dùng cho yêu cầu khác.')
            return dict(previous)
        if db.execute("SELECT 1 FROM custom_workflow_runs WHERE company_id=? AND state IN ('dispatching','uncertain') LIMIT 1", (company,)).fetchone():
            raise ValueError('Có lượt n8n chưa đối soát; kiểm biên nhận trước khi chạy lượt mới.')
        release = _release(db, company)
        build, spec = _blueprint(db, company)
        if not release or release['state'] != 'active' or release['build_id'] != build['id']:
            raise ValueError('Workflow custom chưa được admin phát hành và kiểm chứng trên n8n.')
        _, assigned, issues = _step_admission(db, company, spec)
        if issues:
            raise ValueError(issues[0])
        run_id = str(uuid4())
        db.execute('''INSERT INTO custom_workflow_runs(id,company_id,build_id,owner_id,request_id,brief)
            VALUES(?,?,?,?,?,?)''', (run_id,company,build['id'],owner,request_id,brief.strip()))
        task_ids = {step['key']: str(uuid4()) for step in spec['steps']}
        for step in spec['steps']:
            key = step['key']
            task_brief = (f"Mục tiêu công ty: {spec['goal']}\nYêu cầu lượt này: {brief.strip()}\n"
                f"Đầu vào bước: {step['input']}\nĐầu ra cần giao: {step['output']}\n"
                "Chỉ dùng đầu ra của các bước phụ thuộc sau khi được duyệt. Gửi bản nháp để chủ công ty duyệt.")
            db.execute('INSERT INTO tasks(id,company_id,agent_id,title,brief) VALUES(?,?,?,?,?)',
                       (task_ids[key],company,assigned[key],step['name'],task_brief))
            db.execute("INSERT INTO task_outputs(task_id,status) VALUES (?,'planned')", (task_ids[key],))
            db.execute('INSERT INTO custom_workflow_tasks(run_id,step_key,task_id) VALUES(?,?,?)',
                       (run_id,key,task_ids[key]))
        for step in spec['steps']:
            for parent in step['depends_on']:
                db.execute('INSERT INTO office_task_dependencies(task_id,predecessor_id) VALUES(?,?)',
                           (task_ids[step['key']],task_ids[parent]))
    base, _ = client._configuration(iso=True)
    request = Request(base + '/webhook/' + release['webhook_path'],
        data=json.dumps({'run_id':run_id}).encode(), method='POST',
        headers={'Content-Type':'application/json',
                 'X-Custom-Run':client.run_header_value('custom-run/' + build['id'])})
    try:
        for attempt in range(3):
            if attempt:
                time.sleep(attempt)
            try:
                with build_opener(ProxyHandler({}),client.NoRedirect()).open(request, timeout=30) as response:
                    result = json.loads(response.read(8192))
                break
            except HTTPError as error:
                with store.connect() as db:
                    opened = db.execute('''SELECT 1 FROM custom_workflow_tasks x JOIN task_outputs o ON o.task_id=x.task_id
                        WHERE x.run_id=? AND o.status<>'planned' LIMIT 1''', (run_id,)).fetchone()
                if error.code != 404 or opened or attempt == 2:
                    raise
        if not isinstance(result,dict) or result.get('run_id') != run_id:
            raise ValueError('n8n chưa trả biên nhận đúng lượt chạy.')
        with store.connect() as db:
            missing = db.execute('''SELECT COUNT(*) FROM custom_workflow_tasks x
                JOIN task_outputs o ON o.task_id=x.task_id
                WHERE x.run_id=? AND o.status='planned' ''', (run_id,)).fetchone()[0]
            if missing:
                raise ValueError(f'n8n còn {missing} bước chưa có callback xác nhận.')
            db.execute("UPDATE custom_workflow_runs SET state='dispatched' WHERE id=?", (run_id,))
    except Exception:
        with store.connect() as db:
            db.execute("UPDATE custom_workflow_runs SET state='uncertain' WHERE id=?", (run_id,))
        raise ValueError('Chưa xác nhận n8n đã giao đủ bước. Kiểm tra execution trước khi chạy lại.') from None
    return {'id':run_id,'state':'dispatched'}


def dispatch_step(store, build_id, step_key, header, body):
    if not hmac.compare_digest(header, client.run_header_value('custom-step/' + build_id)):
        raise NotFound
    if not isinstance(body,dict) or set(body) != {'run_id'}:
        raise ValueError('Lệnh giao bước chưa hợp lệ.')
    with store.connect() as db:
        db.execute('BEGIN IMMEDIATE')
        row = db.execute('''SELECT t.task_id,r.company_id,r.state FROM custom_workflow_tasks t
            JOIN custom_workflow_runs r ON r.id=t.run_id
            JOIN custom_workflow_releases p ON p.company_id=r.company_id AND p.build_id=r.build_id
            WHERE t.run_id=? AND t.step_key=? AND r.build_id=? AND p.state='active' ''',
            (body['run_id'],step_key,build_id)).fetchone()
        if not row or row['state'] not in ('dispatching','uncertain','dispatched'):
            raise NotFound
        db.execute("UPDATE task_outputs SET status='queued',updated_at=CURRENT_TIMESTAMP WHERE task_id=? AND status='planned'",
                   (row['task_id'],))
        status = db.execute('SELECT status FROM task_outputs WHERE task_id=?', (row['task_id'],)).fetchone()[0]
        return {'run_id':body['run_id'],'step_key':step_key,'task_id':row['task_id'],'status':status}
