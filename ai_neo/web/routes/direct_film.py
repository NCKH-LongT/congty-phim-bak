"""Private revision film workbench and authenticated media reads."""

import hmac
import json
import re
import time
from http import HTTPStatus

from ai_neo.errors import NotFound
from ai_neo.views.direct_film import index_page, run_page
from ai_neo.web.validation import InvalidRequest, field


ID = r"([0-9a-f-]{36})"
BASE = re.compile(rf"/companies/{ID}/direct-film/?")
CREATE = re.compile(rf"/companies/{ID}/direct-film/runs")
MIGRATE = re.compile(rf"/companies/{ID}/direct-film/migrate")
RUN = re.compile(rf"/companies/{ID}/direct-film/{ID}/{ID}/?")
BUDGET = re.compile(rf"/companies/{ID}/direct-film/{ID}/{ID}/budget")
ASPECT = re.compile(rf"/companies/{ID}/direct-film/{ID}/{ID}/aspect")
SHOT = re.compile(rf"/companies/{ID}/direct-film/{ID}/{ID}/shots")
MASTER = re.compile(rf"/companies/{ID}/direct-film/{ID}/{ID}/master")
VIDEO = re.compile(rf"/companies/{ID}/direct-film/{ID}/{ID}/video")
POLL = re.compile(rf"/companies/{ID}/direct-film/{ID}/{ID}/video/{ID}/poll")
MUSIC = re.compile(rf"/companies/{ID}/direct-film/{ID}/{ID}/music")
TRANSCRIBE = re.compile(rf"/companies/{ID}/direct-film/{ID}/{ID}/transcriptions")
SUBTITLE = re.compile(rf"/companies/{ID}/direct-film/{ID}/{ID}/subtitles/{ID}/approve")
STEP = re.compile(rf"/companies/{ID}/direct-film/{ID}/{ID}/steps/([a-z]+)/approve")
RETRY = re.compile(rf"/companies/{ID}/direct-film/{ID}/{ID}/steps/([a-z]+)/retry")
REVIEW_RETRY = re.compile(rf"/companies/{ID}/direct-film/{ID}/{ID}/steps/([a-z]+)/review-retry")
REVIEW_RECONCILE = re.compile(rf"/companies/{ID}/direct-film/{ID}/{ID}/steps/([a-z]+)/review-reconcile")
QUESTION = re.compile(rf"/companies/{ID}/direct-film/{ID}/{ID}/questions/({ID})/answer")
REMOVE_DRAFT = re.compile(rf"/companies/{ID}/direct-film/{ID}/{ID}/drafts/(takes|edit|music)/({ID})/remove")
UPLOAD = re.compile(rf"/companies/{ID}/direct-film/{ID}/{ID}/upload/(characters|environment|music)")
FILE = re.compile(rf"/companies/{ID}/direct-film/{ID}/{ID}/files/{ID}")
EVENTS = re.compile(rf"/companies/{ID}/direct-film/{ID}/{ID}/events")


def ids(value):
    result = [item.strip() for item in value.split(",") if item.strip()]
    if len(result) > 100 or any(not re.fullmatch(r"[0-9a-f-]{36}", item) for item in result):
        raise ValueError("Danh sách asset ID chưa hợp lệ.")
    return result


class DirectFilmRoutes:
    def read_direct_film(self, user):
        path = self.path_only
        stream_match = EVENTS.fullmatch(path)
        file_match, run_match, base_match = FILE.fullmatch(path), RUN.fullmatch(path), BASE.fullmatch(path)
        if not (stream_match or file_match or run_match or base_match):
            return False
        if not user:
            self.redirect("/login")
            return True
        store = self.server.store
        company_id = (stream_match or file_match or run_match or base_match)[1]
        company, _ = store.company(user["id"],company_id)
        if stream_match:
            if self.headers.get('Sec-Fetch-Site') == 'cross-site':
                self.respond(b'',403)
                return True
            vault = store.direct_film_vault(user['id'],company_id,stream_match[2])
            vault.run(stream_match[3])
            if not self.server.live_slots.acquire(blocking=False):
                self.respond(b'{"error":"live_busy"}',503,content_type='application/json')
                return True
            try:
                self.close_connection = True
                self.connection.settimeout(5)
                self.send_response(200)
                self.send_header('Content-Type','text/event-stream; charset=utf-8')
                self.send_header('Cache-Control','no-cache, no-transform')
                self.send_header('X-Accel-Buffering','no')
                self.send_header('X-Content-Type-Options','nosniff')
                self.send_header('Connection','close')
                for cookie in self.outgoing_cookies:
                    self.send_header('Set-Cookie',cookie)
                self.end_headers()
                self.wfile.write(b'retry: 3000\n\n')
                sent, deadline = None,time.monotonic()+55
                while time.monotonic()<deadline:
                    current = store.session_user(self.session_token)
                    if not current or current['id']!=user['id']:
                        break
                    store.company(user['id'],company_id)
                    revision = vault.live_revision()
                    if revision!=sent:
                        self.wfile.write(f'id: {revision}\nevent: change\ndata: {{"revision":{revision}}}\n\n'.encode())
                        self.wfile.flush()
                        sent = revision
                    time.sleep(1)
            except (BrokenPipeError,ConnectionResetError,TimeoutError,NotFound):
                pass
            finally:
                self.server.live_slots.release()
            return True
        if file_match:
            vault = store.direct_film_vault(user["id"],company_id,file_match[2])
            artifact, file_path = vault.artifact(file_match[3],file_match[4])
            self.respond_file(file_path,artifact["mime"])
            return True
        if run_match:
            run, steps, artifacts = store.direct_film_run(user["id"],company_id,run_match[2],run_match[3])
            vault = store.direct_film_vault(user["id"],company_id,run_match[2])
            requests = vault.provider_requests(run_match[3])
            jobs = store.direct_transcription_jobs(user["id"],company_id,run_match[2],run_match[3])
            drafts = {}
            for job in jobs:
                if job['srt_artifact_id']:
                    drafts[job['id']] = vault.artifact_path(run_match[3],job['srt_artifact_id']).read_text(encoding='utf-8')
            profiles = store.film_model_profiles(user["id"],company_id)
            people = {item['id']:dict(item) for item in store.agents_all(user['id'],company_id)}
            decisions = vault.review_decisions(run_match[3])
            self.html(run_page(user,store.companies(user["id"]),company,run_match[2],run,steps,artifacts,
                               requests,jobs,drafts,profiles,self.csrf,people,decisions,
                               vault.shot_manifest(run_match[3]),vault.questions(run_match[3])))
            return True
        try:
            revision, runs = store.direct_film_runs(user["id"],company_id)
            message = ""
        except ValueError as error:
            revision, runs, message = "", [], str(error)
        legacy = store.frozen_legacy_film_plans(user["id"],company_id)
        self.html(index_page(user,store.companies(user["id"]),company,revision,runs,self.csrf,message,legacy))
        return True

    def write_direct_film(self, user, form):
        path = self.path_only
        create, migrate = CREATE.fullmatch(path), MIGRATE.fullmatch(path)
        budget, aspect = BUDGET.fullmatch(path), ASPECT.fullmatch(path)
        shot, master = SHOT.fullmatch(path), MASTER.fullmatch(path)
        video, poll, music = VIDEO.fullmatch(path), POLL.fullmatch(path), MUSIC.fullmatch(path)
        transcribe, subtitle = TRANSCRIBE.fullmatch(path), SUBTITLE.fullmatch(path)
        step, retry = STEP.fullmatch(path), RETRY.fullmatch(path)
        review_retry = REVIEW_RETRY.fullmatch(path)
        review_reconcile = REVIEW_RECONCILE.fullmatch(path)
        question = QUESTION.fullmatch(path)
        remove_draft = REMOVE_DRAFT.fullmatch(path)
        match = create or migrate or budget or aspect or shot or master or video or poll or music or transcribe or subtitle or step or retry or review_retry or review_reconcile or question or remove_draft
        if not match:
            return False
        if not user:
            raise NotFound
        store = self.server.store
        company_id = match[1]
        try:
            if create:
                revision, run_id = store.create_direct_film_run(user["id"],company_id,
                    field(form,"title",180),field(form,"brief",12000),float(form.get("budget_usd","0")),
                    form.get("aspect_ratio","9:16"),form.get('review_mode','owner'),form.get('content_category',''))
            elif migrate:
                revision, run_id = store.migrate_legacy_film_plan(user["id"],company_id,
                    field(form,"plan_id",36),float(form.get("budget_usd","0")),
                    form.get("aspect_ratio","9:16"),form.get('content_category',''))
            else:
                revision, run_id = match[2], match[3]
                if budget:
                    store.increase_direct_film_budget(user["id"],company_id,revision,run_id,
                        float(form.get("budget_usd","0")))
                elif aspect:
                    store.set_direct_film_aspect_ratio(user["id"],company_id,revision,run_id,
                        form.get("aspect_ratio",""))
                elif shot:
                    store.render_direct_code_shot(user["id"],company_id,revision,run_id,
                        field(form,"image_id",36),float(form.get("seconds", "0")),form.get("motion", ""),
                        form.get('shot_key',''))
                elif master:
                    store.render_direct_master(user["id"],company_id,revision,run_id,
                        ids(form.get("shots", "")),music_ids=ids(form.get("music", "")) or None,
                        subtitle_id=form.get("subtitle_id") or None,
                        subtitle_ids=ids(form.get("subtitles", "")) or None)
                elif video:
                    if form.get("confirm_cost") != "1":
                        raise ValueError("Cần xác nhận lượt model có phí.")
                    store.submit_direct_video(user["id"],company_id,revision,run_id,
                        field(form,"prompt",12000),int(form.get("seconds","0")),
                        image_id=form.get("image_id") or None,shot_key=form.get('shot_key',''))
                elif poll:
                    store.poll_direct_video(user["id"],company_id,revision,run_id,poll[4])
                elif music:
                    if form.get("confirm_cost") != "1":
                        raise ValueError("Cần xác nhận lượt nhạc có phí.")
                    store.create_direct_music(user["id"],company_id,revision,run_id,
                                              field(form,"prompt",12000),form.get('shot_key',''))
                elif transcribe:
                    store.request_direct_transcription(user["id"],company_id,revision,run_id,
                        field(form,"take_id",36),form.get("script","").splitlines(),
                        caption_mode=form.get("caption_mode")=="1")
                elif subtitle:
                    store.approve_direct_subtitle(user["id"],company_id,revision,run_id,
                        subtitle[4],field(form,"srt",200000))
                elif step:
                    store.approve_direct_film_step(user["id"],company_id,revision,run_id,step[4])
                elif review_retry:
                    store.retry_direct_manager_review(user['id'],company_id,revision,run_id,review_retry[4])
                elif review_reconcile:
                    store.reconcile_direct_manager_review(user['id'],company_id,revision,run_id,review_reconcile[4])
                elif question:
                    store.answer_direct_film_question(user['id'],company_id,revision,run_id,question[4],
                                                      field(form,'answer',4000) if form.get('answer','').strip()
                                                      else field(form,'choice',120))
                elif remove_draft:
                    store.remove_direct_shot_draft(user['id'],company_id,revision,run_id,
                                                   remove_draft[4],remove_draft[5])
                else:
                    store.retry_direct_film_step(user["id"],company_id,revision,run_id,retry[4])
        except (ValueError, TypeError, RuntimeError, ConnectionError) as error:
            raise InvalidRequest(str(error)) from error
        self.redirect(f"/companies/{company_id}/direct-film/{revision}/{run_id}")
        return True

    def upload_direct_film(self, user):
        match = UPLOAD.fullmatch(self.path_only)
        if not match:
            return False
        if not user:
            raise NotFound
        submitted = self.headers.get("X-CSRF-Token", "")
        if not self.csrf or not hmac.compare_digest(self.csrf,submitted):
            raise InvalidRequest("Hãy tải lại trang và thử lại.",HTTPStatus.FORBIDDEN)
        mime = self.headers.get_content_type()
        size = int(self.headers.get("Content-Length", "0"))
        if not 0 < size <= 50_000_000:
            raise InvalidRequest("File tối đa 50 MB.",HTTPStatus.REQUEST_ENTITY_TOO_LARGE)
        try:
            artifact_id = self.server.store.upload_direct_film_asset(user["id"],match[1],match[2],
                match[3],match[4],self.rfile.read(size),mime)
            self.respond(json.dumps({"artifact_id":artifact_id}).encode(),201,content_type="application/json")
        except ValueError as error:
            self.respond(json.dumps({"error":str(error)},ensure_ascii=False).encode(),400,
                         content_type="application/json; charset=utf-8")
        return True
