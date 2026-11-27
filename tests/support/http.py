from http.cookiejar import CookieJar
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import HTTPCookieProcessor
from urllib.request import build_opener
from ai_neo.server import create_server


class Browser:
    def __init__(self, base):
        self.base = base
        self.opener = build_opener(HTTPCookieProcessor(CookieJar()))
        self.csrf = ""

    def request(self, path, fields=None):
        body = None
        if fields is not None:
            body = urlencode(fields).encode()
        try:
            response = self.opener.open(self.base + path, body, timeout=5)
        except HTTPError as error:
            response = error
        with response:
            status = response.status
            html = response.read().decode()
            url = response.url
        token = re.search(r'name="csrf" value="([^"]+)"', html)
        if token:
            self.csrf = token[1]
        return status, html, url

    def post(self, path, **fields):
        return self.request(path, {"csrf": self.csrf, **fields})

    def login(self, email):
        self.request("/login")
        return self.post("/login", email=email, password="a long test password")

    def create_company(self, name, template="film_studio_v1"):
        status, html, url = self.post("/companies", name=name, template=template)
        return status, html, url.removeprefix(self.base)


class CompanyCase(unittest.TestCase):
    def setUp(self):
        self.folder = TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.server = create_server("127.0.0.1", 0, Path(self.folder.name) / "test.db")
        self.addCleanup(self.server.server_close)
        self.thread = Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.thread.join, 5)
        self.addCleanup(self.server.shutdown)
        self.base = f"http://127.0.0.1:{self.server.server_port}"
        self.owner = Browser(self.base)
        self.server.store.register("owner@example.com", "a long test password")
        self.assertEqual(self.owner.login("owner@example.com")[0], 200)

    def visitor(self, email):
        self.server.store.register(email, "a long test password")
        visitor = Browser(self.base)
        self.assertEqual(visitor.login(email)[0], 200)
        return visitor

    def quota_admin(self):
        store = self.server.store
        with store.connect() as db:
            bootstrap = db.execute("SELECT id FROM users WHERE role='admin'").fetchone()[0]
            owner = db.execute("SELECT id FROM users WHERE email='owner@example.com'").fetchone()[0]
        admin = store.create_user_by_admin(bootstrap, 'quota-admin@example.test', 'a long test password', 'admin')
        browser = Browser(self.base)
        self.assertEqual(browser.login('quota-admin@example.test')[0], 200)
        return browser, admin, owner
