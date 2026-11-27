"""Web server factory and command-line entry point."""

import argparse
import os
from threading import BoundedSemaphore
from http.server import ThreadingHTTPServer
from urllib.parse import urlsplit
from ai_neo.store import Store
from ai_neo.web.handler import Handler
from ai_neo.turnstile import TurnstileConfig


def create_server(host, port, database, *, secure_cookies=False):
    turnstile = TurnstileConfig.from_env()
    server = ThreadingHTTPServer((host, port), Handler)
    server.turnstile = turnstile
    server.store = Store(database)
    server.secure_cookies = secure_cookies
    server.live_slots = BoundedSemaphore(64)
    return server


def main():
    parser = argparse.ArgumentParser(description="Chạy Liêm's Studio Studio")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--db", default="var/ai-neo.sqlite3")
    parser.add_argument("--secure-cookies", action="store_true", help="Dùng khi có HTTPS phía trước ứng dụng")
    args = parser.parse_args()
    secure_cookies = args.secure_cookies or urlsplit(os.environ.get("PUBLIC_BASE_URL", "")).scheme == "https"
    with create_server(args.host, args.port, args.db, secure_cookies=secure_cookies) as server:
        print(f"Liêm's Studio đang chạy tại http://{args.host}:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
