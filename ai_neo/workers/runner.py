"""Workflow pool, office schedules and maintenance loop."""

import argparse
import os
import time
from ai_neo.store import Store
from ai_neo.workers.jobs import workflow_once, work_once
from ai_neo.workers.chat import start_chat_workers


def main():
    parser = argparse.ArgumentParser(description="Liêm's Studio workflow worker")
    parser.add_argument("--db", default="var/ai-neo.sqlite3")
    parser.add_argument("--interval", type=float, default=5)
    args = parser.parse_args()
    store = Store(args.db)
    store.recover_running_jobs()
    from ai_neo.direct_film.agent_worker import run_once as direct_agent_once, recover_running as recover_direct
    from ai_neo.direct_film.manager_worker import run_once as direct_manager_once
    recover_direct(store)
    store.generate_reports()
    print("Liêm's Studio worker đang chạy", flush=True)
    # Independent departments may prepare in parallel. SQLite claims stay atomic.
    import threading
    stopping = threading.Event()
    start_chat_workers(store, stopping)
    from ai_neo.iso.dispatch import worker as dispatch_iso
    threading.Thread(target=dispatch_iso, args=(store, stopping), daemon=True, name='iso-dispatch').start()
    from ai_neo.department_skills.worker import start_skill_worker
    start_skill_worker(store, stopping, args.interval)
    def background_work():
        while not stopping.is_set():
            try:
                if not workflow_once(store):
                    stopping.wait(max(1, args.interval))
            except Exception as error:
                print(f"Luồng sản xuất: {error}", flush=True)
                stopping.wait(max(1, args.interval))
    parallel = max(1, min(4, int(os.environ.get('NEO_WORKFLOW_CONCURRENCY', '2'))))
    threads = [threading.Thread(target=background_work, daemon=True) for _ in range(parallel - 1)]
    for thread in threads:
        thread.start()
    def direct_loop():
        from ai_neo.direct_film.media_worker import run_once as direct_media_once
        while not stopping.is_set():
            try:
                worked = direct_agent_once(store)
                reviewed = direct_manager_once(store)
                media = direct_media_once(store)
                if not worked and not reviewed and not media:
                    stopping.wait(max(1,args.interval))
            except Exception as error:
                print(f"Luồng agent phim trực tiếp: {error}",flush=True)
                stopping.wait(max(1,args.interval))
    threading.Thread(target=direct_loop,daemon=True,name='direct-film-agent').start()
    store.ensure_world_defaults()
    def schedule_loop():
        while not stopping.is_set():
            try:
                for _ in range(30):
                    if not store.system_wages_once(): break
                for _ in range(10):
                    if not store.scheduled_work_once(): break
            except Exception as error:
                print(f"Lịch văn phòng: {error}",flush=True)
            stopping.wait(5)
    def billing_loop():
        from ai_neo.billing.worker import billing_once
        from ai_neo.direct_film.billing import reconcile_once as reconcile_direct_charge
        while not stopping.is_set():
            try:
                billing_once(store)
                reconcile_direct_charge(store)
            except Exception:
                print('Đối soát credit chưa hoàn tất; sẽ kiểm tra lại.',flush=True)
            stopping.wait(15)
    threading.Thread(target=billing_loop,daemon=True,name='credit-reconciler').start()
    threading.Thread(target=schedule_loop,daemon=True,name='office-scheduler').start()
    def system_workflow_loop():
        while not stopping.is_set():
            try:
                store.provision_system_workflow_once()
            except Exception as error:
                print(f"Cấp workflow hệ thống: {error}", flush=True)
            stopping.wait(60)
    threading.Thread(target=system_workflow_loop,daemon=True,name='system-workflow-provisioner').start()
    last_maintenance = time.monotonic()
    try:
        while True:
            now = time.monotonic()
            if now - last_maintenance > 3600:
                store.generate_reports()
                last_maintenance = now
            if not work_once(store):
                time.sleep(max(1, args.interval))
    except KeyboardInterrupt:
        pass
    finally:
        stopping.set()
