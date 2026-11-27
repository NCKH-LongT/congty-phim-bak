"""Browser → HTTP → SQLite regression check; requires Node 22+ and Chrome."""
import json
import hashlib
import os
from pathlib import Path
import subprocess
import time
from tempfile import TemporaryDirectory
from threading import Event, Thread
from unittest.mock import patch

from ai_neo.server import create_server
from ai_neo.workers.chat import start_chat_workers


def main():
    with TemporaryDirectory(prefix='liem-office-test-') as folder:
        app = create_server('127.0.0.1', 0, Path(folder) / 'test.db')
        owner = app.store.register('mail@example.test', 'a long test password')
        company = app.store.create_company(owner, 'Office smoke test', 'liem_movie_v1')
        director = app.store.add_model(owner, company, 'Director', 'http://ollama:11434/v1', 'director-test', 'text', '')
        app.store.department_skills(owner, company)
        app.store.configure_skill_director(owner, company, director, '', False, False, .5)
        agent = app.store.company_team(owner, company)[0][0]['id']
        app.store.save_film_tokens(owner, company, 'browser-test-client', {'access_token': 'browser-test-token'})
        task = app.store.add_task(owner, company, agent, 'Bản phim đã hoàn thành')
        app.store.finish_office_task(task, 'Kịch bản hoàn chỉnh để khách hàng kiểm tra.')
        app.store.complete_task(owner, company, task)
        plan = app.store.create_studio_plan(owner, company, 'Phim realtime', 'Brief thử', 'live-test', film_sync=False)
        other_plan = app.store.create_studio_plan(owner, company, 'Phim thứ hai', 'Brief thử khác', 'second-test', film_sync=False)
        plan_jobs = [j for j in app.store.studio_dashboard(owner, company)['jobs'] if j['plan_id'] == plan]
        live_job = next(j['id'] for j in plan_jobs if j['node_key']=='brief')
        catalog_job = next(j for j in plan_jobs if j['node_key']=='environment')
        review_task = app.store.add_task(owner, company, agent, 'Duyệt tại văn phòng')
        app.store.finish_office_task(review_task, 'Kết quả popup cần duyệt.')
        control = Path(folder) / 'browser-command'
        control.write_text('')
        with app.store.connect() as db:
            db.execute("UPDATE workflow_jobs SET agent_id=? WHERE plan_id IN (?,?) AND node_key='brief'",(agent,plan,other_plan))
            plan_row=db.execute('SELECT * FROM studio_plans WHERE id=?',(plan,)).fetchone()
            app.store._film_enqueue(db,plan_row,'media',dict(route='department_image'),job=catalog_job)
            op=db.execute("SELECT id FROM studio_film_operations WHERE job_id=? AND kind='media'",(catalog_job['id'],)).fetchone()[0]
            doc='B01 | Núi tuyết\nNúi tuyết không có người.'
            db.execute("INSERT INTO studio_catalog_drafts(op_id,document,digest,entries_json,state) VALUES(?,?,?,'[]','review')",(op,doc,hashlib.sha256(doc.encode()).hexdigest()))
            db.execute("UPDATE studio_film_operations SET status='waiting_review' WHERE id=?",(op,))
            db.execute("UPDATE workflow_jobs SET status='waiting_tool' WHERE id=?",(catalog_job['id'],))
            db.execute("UPDATE workflow_jobs SET status='error',error_text='invalid_grant' WHERE id=?", (live_job,))
            app.store._mail(db, company, agent, 'director', 'Báo cáo kiểm thử', 'Báo cáo nhân sự.', report={
                'totals': {'staff': 11, 'busy': 0, 'completed': 1, 'debt': 0},
                'departments': [{'name': 'Kịch bản', 'staff': 2, 'busy': 0, 'completed': 1}],
                'top_agents': [{'name': 'An', 'level': 1, 'completed': 1, 'rating': 4}],
            })
        thread = Thread(target=app.serve_forever, daemon=True)
        thread.start()
        base = f'http://127.0.0.1:{app.server_port}'
        session = app.store.start_session(owner)
        env = os.environ | {'OFFICE_TEST_COOKIE': json.dumps({
            'name': 'neo_session', 'value': session,
            'url': base, 'httpOnly': True,
        })}
        stopping = Event()
        chat_threads = []
        env.update(OFFICE_TEST_CONTROL=str(control), OFFICE_TEST_LIVE_JOB=base + f'/companies/{company}/workflow/jobs/{live_job}')
        env.update(OFFICE_TEST_REVIEW_TASK=review_task, OFFICE_TEST_CATALOG_JOB=catalog_job['id'])
        env.update(OFFICE_TEST_FIRST_PROJECT='live-test', OFFICE_TEST_SECOND_PROJECT='second-test')
        fixture_errors = []
        def simulate_worker_commits():
            previous = ''
            while not stopping.wait(.05):
                try:
                    command = control.read_text()
                    if not command or command == previous:
                        continue
                    previous = command
                    if command == 'skill-improve':
                        from ai_neo.department_skills.worker import skill_once
                        skill_once(app.store)
                        continue
                    with app.store.connect() as db:
                        if command == 'review':
                            db.execute("UPDATE workflow_jobs SET status='review',result_text='Kịch bản cập nhật realtime',error_text='' WHERE id=?", (live_job,))
                        elif command == 'done':
                            db.execute("UPDATE workflow_jobs SET status='done',result_text='Đã hoàn tất realtime' WHERE id=?", (live_job,))
                        elif command == 'plan':
                            db.execute("UPDATE studio_plans SET title='Tên phim cập nhật realtime' WHERE id=?", (plan,))
                        elif command == 'auth':
                            db.execute("UPDATE film_connections SET auth_error='invalid_grant' WHERE company_id=?", (company,))
                except Exception as error:
                    fixture_errors.append(error)
                    break
        fixture = Thread(target=simulate_worker_commits, daemon=True)
        fixture.start()
        def slow_chat(*args, **kwargs):
            if args[1].get('model') == 'director-test':
                data = json.loads(args[1]['messages'][-1]['content'])
                return dict(id='skill-receipt', choices=[dict(finish_reason='stop',message=dict(content=json.dumps({
                    'skill':data['skill']+'\n- Bổ sung quy trình đối chiếu chất lượng trước bàn giao.',
                    'summary':'Đối chiếu đầu vào và kiểm chất lượng trước khi bàn giao.'},ensure_ascii=False)))],
                    usage=dict(prompt_tokens=100,completion_tokens=200))
            time.sleep(4)
            return {'message': {'content': json.dumps({'reply': 'Mình đã nhớ lời chào của bạn.', 'intent': 'chat', 'tasks': []})}}
        try:
            with patch('ai_neo.film_mcp.list_tools', return_value=[]) as probe, \
                    patch('ai_neo.workers.transport.request_json', side_effect=slow_chat) as model:
                chat_threads = start_chat_workers(app.store, stopping)
                subprocess.run([
                    'node', str(Path(__file__).with_name('office_smoke.cjs')),
                    base + f'/companies/{company}',
                ], env=env, check=True, timeout=180)
                probe.assert_called_once()
                assert model.call_count == 2, model.call_count
                assert not fixture_errors, fixture_errors
            with app.store.connect() as db:
                count = db.execute(
                    "SELECT COUNT(*) FROM tasks WHERE brief LIKE ? AND company_id=?",
                    ('%Sửa đoạn kết thành có hậu%', company),
                ).fetchone()[0]
                assert count == 1, f'Mail reply created {count} tasks instead of one'
                assert db.execute('SELECT COUNT(*) FROM agent_chats WHERE company_id=?', (company,)).fetchone()[0] == 1
                assert db.execute('SELECT status FROM tasks WHERE id=?',(review_task,)).fetchone()[0]=='done'
                assert db.execute('SELECT state FROM studio_catalog_drafts WHERE op_id=?',(op,)).fetchone()[0]=='approving'
                assert not db.execute('PRAGMA foreign_key_check').fetchall()
                assert db.execute("SELECT COUNT(*) FROM skill_improvements WHERE status='applied'").fetchone()[0] == 1
            print('Office/chat/mailbox + realtime jobs/plans/connection + unsaved input preservation → SQLite: OK')
        finally:
            stopping.set()
            app.store.end_session(session)
            # Let active event streams observe the closed session before the temporary DB is removed.
            time.sleep(1.2)
            fixture.join(timeout=5)
            for worker in chat_threads:
                worker.join(timeout=5)
            app.shutdown()
            thread.join(timeout=5)
            app.server_close()


if __name__ == '__main__':
    main()
