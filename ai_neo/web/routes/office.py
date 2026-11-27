"""Office HTTP routes; return True after handling a request."""

import json
from http import HTTPStatus
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4
from ai_neo import views
from ai_neo.office_economy import VENDOR_NAMES, persona_hint
from ai_neo.agent_memory import ChatBusy
from ai_neo.web.patterns import (
    SCENE_PATH,
    WORLD_PATH,
    SCHEDULE_PATH,
    OFFICE_MAIL_PATH,
    OFFICE_MAIL_READ_PATH,
    OFFICE_MAIL_DELETE_PATH,
    OFFICE_MAIL_REPLY_PATH,
    AGENT_MEMORY_PATH,
    AGENT_PROFILE_PATH,
    AGENT_CHAT_PATH,
    AGENT_CHAT_HISTORY_PATH,
    AGENT_CHAT_REQUEST_PATH,
    AGENT_TASK_PATH,
    AGENT_TASK_LIST_PATH,
    CHARACTER_ASSIGN_PATH,
    CHARACTER_ANIMATION_PATH,
    OFFICE_ARRIVE_PATH,
    BUMPER_PATH,
    OFFICE_PRESENCE_PATH,
    TASK_DETAIL_PATH,
    OFFICE_RESULTS_PATH,
)
from ai_neo.web.validation import InvalidRequest, field


class OfficeRoutes:
    def read_office(self, user):
        path = self.path_only
        store = self.server.store
        if path == '/account/mailbox-counts.json':
            if not user:
                self.respond(json.dumps({'error': 'Cần đăng nhập'}, ensure_ascii=False).encode(),
                             401, content_type='application/json; charset=utf-8')
                return True
            counts = {row['id']: row['unread_mail_count'] for row in store.companies(user['id'])}
            self.respond(json.dumps({'counts': counts}).encode(),
                         content_type='application/json; charset=utf-8')
            return True
        results_match = OFFICE_RESULTS_PATH.fullmatch(path)
        if results_match:
            if not user:
                self.redirect('/login')
                return True
            self.respond(json.dumps({'jobs':store.department_work_results(user['id'],results_match[1])},ensure_ascii=False).encode(),
                         content_type='application/json; charset=utf-8')
            return True
        task_detail = TASK_DETAIL_PATH.fullmatch(path)
        if task_detail:
            if not user:
                self.redirect('/login')
                return True
            store = self.server.store
            company, _ = store.company(user['id'], task_detail[1])
            task = store.office_task_detail(user['id'], company['id'], task_detail[2])
            self.html(views.office_task_page(user, store.companies(user['id']), company, task, self.csrf,
                      embedded=parse_qs(urlsplit(self.path).query).get('office_popup') == ['1']))
            return True
        scene_match = SCENE_PATH.fullmatch(path)
        if scene_match:
            if not user:
                self.redirect("/login")
                return True
            company, departments = self.server.store.company(user["id"], scene_match[1])
            agents, _ = self.server.store.company_team(user["id"], scene_match[1])
            finances = self.server.store.office_finances(user["id"], scene_match[1])
            preview = parse_qs(urlsplit(self.path).query).get("draft") == ["1"]
            payload = {
                "company": company["name"],
                "social_model": self.server.store.social_model_for_company(user["id"], scene_match[1]),
                "character_assets": self.server.store.character_assets(user["id"], scene_match[1]),
                "departments": [{"id": d["id"], "name": d["name"]} for d, _ in departments],
                "agents": [{"id": a["id"], "name": a["name"], "role": a["role_title"],
                            "department_id": a["department_id"], "appearance": a["appearance"],
                            "character_asset_id": a["character_asset_id"],
                            "task": a["active_task"], "work": a['work'], "busy": a['busy'],
                            "personality": a["npc_personality"] or persona_hint(a["id"]),
                            "department": a["department_name"],
                            "competencies": a["role_responsibilities"],
                            "model": a["model_display"] or "Chưa gán model chuyên môn",
                            "activity": a["npc_activity"], "speech": a["npc_speech"],
                            "plan": a["npc_plan"] or "Đang xác định kế hoạch tiếp theo",
                            "wish": a["npc_wish"] or "Mong được giao việc phù hợp và phát triển nghề nghiệp",
                            "place": a["npc_place"], "spoken_at": a["npc_updated_at"],
                            "wallet": finances[a["id"]]} for a in agents if a['id'] in finances],
                "vendors": [{"index": index, "name": name} for index, name in enumerate(VENDOR_NAMES)],
                "dialogues": self.server.store.recent_office_dialogues(user["id"], scene_match[1]),
                "handoffs": store.office_workflow_handoffs(user['id'], scene_match[1]),
                "menu": self.server.store.office_menu(user['id'], scene_match[1]),
                "bumper_cars": self.server.store.bumper_cars(user['id'], scene_match[1]),
                "layout": self.server.store.office_layout(user["id"], scene_match[1])["draft" if preview else "published"],
            }
            self.respond(json.dumps(payload, ensure_ascii=False).encode(), content_type="application/json; charset=utf-8")
            return True
        world_match = WORLD_PATH.fullmatch(path)
        if world_match:
            if not user:
                self.respond(json.dumps({"error":"Cần đăng nhập"}).encode(),401,content_type='application/json')
                return True
            payload=self.server.store.world_dashboard(user['id'],world_match[1])
            self.respond(json.dumps(payload,ensure_ascii=False).encode(),content_type='application/json; charset=utf-8')
            return True
        mail_match = OFFICE_MAIL_PATH.fullmatch(path)
        if mail_match:
            if not user:
                self.redirect("/login")
                return True
            mails = self.server.store.office_mailbox(user["id"], mail_match[1])
            self.respond(json.dumps({"mails": mails}, ensure_ascii=False).encode(),
                         content_type="application/json; charset=utf-8")
            return True
        task_list = AGENT_TASK_LIST_PATH.fullmatch(path)
        if task_list:
            if not user:
                self.redirect('/login')
                return True
            tasks = self.server.store.agent_office_tasks(user['id'], task_list[1], task_list[2])
            tasks = store.agent_workflow_tasks(user['id'], task_list[1], task_list[2]) + tasks
            self.respond(json.dumps({'tasks': tasks}, ensure_ascii=False).encode(),
                         content_type='application/json; charset=utf-8')
            return True
        memory_match = AGENT_MEMORY_PATH.fullmatch(path)
        if memory_match:
            if not user:
                self.redirect('/login')
                return True
            try:
                day = parse_qs(urlsplit(self.path).query).get('date', [''])[0]
                result = self.server.store.employee_memory(user['id'], memory_match[1], memory_match[2], day)
            except ValueError as error:
                raise InvalidRequest(str(error))
            self.respond(json.dumps(result, ensure_ascii=False).encode(), content_type='application/json; charset=utf-8')
            return True
        receipt = AGENT_CHAT_REQUEST_PATH.fullmatch(path)
        if receipt:
            if not user:
                self.respond(json.dumps({'error': 'Cần đăng nhập'}).encode(), 401, content_type='application/json')
                return True
            result = store.chat_request(user['id'], receipt[1], receipt[2], receipt[3])
            self.respond(json.dumps(result, ensure_ascii=False).encode(), content_type='application/json; charset=utf-8')
            return True
        chat_match = AGENT_CHAT_HISTORY_PATH.fullmatch(path)
        if chat_match:
            if not user:
                self.redirect("/login")
                return True
            before = parse_qs(urlsplit(self.path).query).get('before', [''])[0]
            if before and (not before.isdigit() or len(before)>18):
                raise InvalidRequest('Mốc lịch sử không hợp lệ.')
            history = self.server.store.chat_history(user['id'], chat_match[1], chat_match[2], int(before) if before else None)
            self.respond(json.dumps(history, ensure_ascii=False).encode(),
                         content_type="application/json; charset=utf-8")
            return True
        return False

    def write_office(self, user, form):
        path = self.path_only
        store = self.server.store
        mail_read = OFFICE_MAIL_READ_PATH.fullmatch(path)
        if mail_read:
            store.mark_office_mail_read(user["id"], mail_read[1], mail_read[2])
            self.respond(b'{"ok":true}', content_type="application/json; charset=utf-8")
            return True
        mail_delete = OFFICE_MAIL_DELETE_PATH.fullmatch(path)
        if mail_delete:
            store.delete_read_office_mail(user['id'], mail_delete[1], mail_delete[2])
            self.respond(b'{"ok":true}', content_type="application/json; charset=utf-8")
            return True
        mail_reply = OFFICE_MAIL_REPLY_PATH.fullmatch(path)
        if mail_reply:
            body = field(form, "body", 4000)
            try:
                result = store.reply_office_mail(user["id"], mail_reply[1], mail_reply[2], body)
            except ValueError as error:
                self.respond(json.dumps({"error": str(error)}, ensure_ascii=False).encode(),
                             HTTPStatus.CONFLICT, content_type="application/json; charset=utf-8")
                return True
            self.respond(json.dumps(result if isinstance(result, dict) else {"task_id": result}).encode(),
                         content_type="application/json; charset=utf-8")
            return True
        schedule_match = SCHEDULE_PATH.fullmatch(path)
        if schedule_match:
            try:
                if schedule_match[2]=='save':
                    result={'id':store.save_schedule(user['id'],schedule_match[1],form)}
                else:
                    if form.get('enabled') not in ('0','1'): raise ValueError('Trạng thái lịch chưa hợp lệ.')
                    store.toggle_schedule(user['id'],schedule_match[1],form.get('id',''),form['enabled']=='1')
                    result={'ok':True}
                self.respond(json.dumps(result).encode(),content_type='application/json')
            except ValueError as error:
                self.respond(json.dumps({'error':str(error)},ensure_ascii=False).encode(),400,content_type='application/json')
            return True
        profile_match = AGENT_PROFILE_PATH.fullmatch(path)
        if profile_match:
            try:
                if form.get('profile_action') == 'randomize':
                    store.randomize_employee_profile(user['id'],profile_match[1],profile_match[2])
                else:
                    store.update_employee_profile(user['id'],profile_match[1],profile_match[2],form)
                self.respond(b'{"ok":true}', content_type='application/json')
            except ValueError as error:
                self.respond(json.dumps({'error':str(error)},ensure_ascii=False).encode(),400,content_type='application/json')
            return True
        agent_chat = AGENT_CHAT_PATH.fullmatch(path)
        if agent_chat:
            question = field(form, 'message', 2000)
            try:
                result = store.enqueue_chat(user['id'],agent_chat[1],agent_chat[2],
                                            form.get('request_id') or str(uuid4()),question)
                self.respond(json.dumps(result,ensure_ascii=False).encode(),
                             200 if result['status']=='complete' else 202, content_type='application/json; charset=utf-8')
            except (ChatBusy, ValueError) as error:
                status = 409 if isinstance(error, ChatBusy) else 400
                self.respond(json.dumps({'error':str(error)},ensure_ascii=False).encode(),status,
                             content_type='application/json; charset=utf-8')
            return True
        agent_task = AGENT_TASK_PATH.fullmatch(path)
        presence = OFFICE_PRESENCE_PATH.fullmatch(path)
        if presence:
            store.office_presence(user["id"], presence[1])
            self.respond(b'{"ok":true}', content_type="application/json")
            return True
        assign = CHARACTER_ASSIGN_PATH.fullmatch(path)
        if assign:
            store.set_character_asset(user["id"], assign[1], assign[2], form.get("asset_id", ""),
                                      form.get("scope", "agent"))
            self.respond(b'{"ok":true}', content_type="application/json")
            return True
        animation = CHARACTER_ANIMATION_PATH.fullmatch(path)
        if animation:
            from ai_neo.character_assets import ANIMATION_STATES
            try:
                asset = store.set_character_animation_map(user['id'], animation[1], animation[2],
                    {state: form.get(state, '') for state in ANIMATION_STATES})
                self.respond(json.dumps(asset, ensure_ascii=False).encode(), content_type='application/json; charset=utf-8')
            except ValueError as error:
                self.respond(json.dumps({'error': str(error)}, ensure_ascii=False).encode(), 400,
                             content_type='application/json; charset=utf-8')
            return True
        bumper = BUMPER_PATH.fullmatch(path)
        if bumper:
            try:
                if bumper[2] == 'invite':
                    result = {'visit_id': store.invite_bumper_car(user['id'],bumper[1],form.get('agent_id',''))}
                else:
                    store.leave_bumper_car(user['id'],bumper[1],form.get('agent_id',''))
                    result = {'ok': True}
                self.respond(json.dumps(result).encode(),content_type='application/json')
            except ValueError as error:
                self.respond(json.dumps({'error':str(error)},ensure_ascii=False).encode(),409,content_type='application/json')
            return True
        arrive = OFFICE_ARRIVE_PATH.fullmatch(path)
        if arrive:
            result = store.arrive_office_place(user["id"], arrive[1], arrive[2], int(form.get("place", "-1")),
                                               form.get("visit_id", ""))
            self.respond(json.dumps(result, ensure_ascii=False).encode(), content_type="application/json")
            return True
        if agent_task:
            title = field(form, "title", 180)
            task_id = store.add_task(user["id"], agent_task[1], agent_task[2], title)
            self.respond(json.dumps({"task_id": task_id}).encode(),
                         content_type="application/json; charset=utf-8")
            return True
        return False
