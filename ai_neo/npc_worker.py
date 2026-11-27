"""Local dialogue and shop decisions; the needs clock runs independently."""

import argparse
import time
import threading

from .store import Store
from ai_neo.workers.dialogues import conversation_once
from ai_neo.workers.npc import npc_once
from ai_neo.workers.business import business_once


def main():
    parser = argparse.ArgumentParser(description="Liêm's Studio character activity worker")
    parser.add_argument("--db", default="var/ai-neo.sqlite3")
    args = parser.parse_args()
    store = Store(args.db)
    store.ensure_world_defaults()
    def economy_loop():
        last_audit = 0
        while True:
            try:
                for _ in range(100):
                    if not store.economy_cycle():
                        break
                if time.monotonic() - last_audit > 3600:
                    store.director_audit()
                    last_audit = time.monotonic()
            except Exception as error:
                print(f"Kinh tế văn phòng tạm dừng lượt này: {error}", flush=True)
            time.sleep(5)
    threading.Thread(target=economy_loop, daemon=True, name='office-economy').start()
    while True:
        try:
            business_once(store)
            conversation_once(store)
            npc_once(store)
        except Exception as error:
            print(f"Sinh hoạt văn phòng: {error}",flush=True)
        time.sleep(20)


if __name__ == "__main__":
    main()
