"""Separate FFmpeg queue so video renders do not block text production."""

import argparse
import time

from .store import Store
from .video import render_take, render_timeline


def work_once(store):
    take = store.claim_video_take()
    if take:
        try:
            store.finish_video_take(take["id"], render_take(store, take))
            print(f"Đã dựng video take {take['id']}", flush=True)
        except Exception as error:
            store.finish_video_take(take["id"], error_text=str(error))
            print(f"Lỗi dựng video take {take['id']}: {error}", flush=True)
        return True
    export = store.claim_timeline_export()
    if export:
        try:
            file_name, srt_name, cue_name, duration = render_timeline(store, export)
            store.finish_timeline_export(export["id"], file_name, srt_name, cue_name, duration)
            print(f"Đã dựng tập {export['id']}", flush=True)
        except Exception as error:
            store.finish_timeline_export(export["id"], error=str(error))
            print(f"Lỗi dựng tập {export['id']}: {error}", flush=True)
        return True
    return False


def main():
    parser = argparse.ArgumentParser(description="Liêm's Studio media worker")
    parser.add_argument("--db", default="var/ai-neo.sqlite3")
    parser.add_argument("--interval", type=float, default=5)
    args = parser.parse_args()
    store = Store(args.db)
    store.recover_video_takes()
    store.recover_timeline_exports()
    while True:
        if not work_once(store):
            time.sleep(max(1, args.interval))


if __name__ == "__main__":
    main()
