"""CLI entry point for Discord notifications and owner commands."""

import argparse
import time

from ai_neo.store import Store
from ai_neo.workers.discord import poll_discord
from ai_neo.workers.notifications import send_pending_discord


def main():
    parser = argparse.ArgumentParser(description="Liêm's Studio Discord worker")
    parser.add_argument("--db", default="var/ai-neo.sqlite3")
    parser.add_argument("--interval", type=float, default=15)
    args = parser.parse_args()
    store = Store(args.db)
    print("Liêm's Studio Discord worker đang chạy", flush=True)
    try:
        while True:
            try:
                send_pending_discord(store)
                poll_discord(store)
            except Exception as error:
                print(f"Lỗi vòng lặp Discord: {error}", flush=True)
            time.sleep(max(1, args.interval))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
