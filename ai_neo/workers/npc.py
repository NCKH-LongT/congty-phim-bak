"""Local model updates for employee personality and idle activity."""

import json
import os
from ai_neo.social_world import repeats
from ai_neo.workers import transport
from ai_neo.workers.ollama import thread_options


def npc_once(store):
    """Refresh one character's personality, action and speech with local Ollama."""
    candidate = store.npc_candidate()
    if not candidate:
        return False
    with store.background_worker(candidate['company_id'], 'npc') as granted:
        return _npc_once(store, candidate) if granted else False


def _npc_once(store, candidate):
    try:
        busy = bool(candidate["active_task"])
        memory = store.daily_context(candidate['id'])
        profile = memory['profile']
        social = store.social_context(candidate['id'])
        if not busy and not memory['may_reflect']:
            store.delay_npc(candidate['id'])
            return True
        prompt = ("Bạn viết đời sống cho nhân viên công ty làm phim. Trả một JSON ngắn, cụ thể và tự nhiên bằng tiếng Việt. "
                  "JSON chỉ có speech là một ý nghĩ tự nói với bản thân và plan là dự định ngắn hạn. "
                  "Không sửa tính cách hoặc mong ước đã lưu. "
                  "Khi rảnh, speech dùng ngôi tôi/mình, suy ngẫm về sở thích, công việc, tiền bạc, tâm trạng "
                  "hoặc mong ước của chính nhân vật. Không chào ai, không hỏi khách có việc gì. "
                  "Chỉ suy ngẫm dựa vào hồ sơ và sự kiện đã ghi hôm nay. Không bịa đã hoàn thành việc, đi đâu hay mua gì. "
                  "Nếu không có điều phù hợp để nói thì speech để chuỗi rỗng. Không cần nói mỗi lần. "
                  "Không lặp lại câu trước, không dùng câu mẫu chung chung. "
                  "Nơi đứng và hoạt động thật do mô phỏng cung cấp; không tự nhận đang ăn hoặc đang ở nơi khác. "
                  "Mỗi chuỗi tối đa 18 từ.\n"
                  f"Tên: {candidate['name']}. Vai trò: {candidate['role_title']}. "
                  f"Phòng: {candidate['department_name']}. "
                  f"Tình trạng: {candidate['active_task'] or 'đang nghỉ'}. "
                  f"Việc đang theo dõi: {candidate.get('pending_work') or 'chưa có'}. "
                  f"Xu: {candidate['balance']}; nợ: {candidate['debt']}; cơn đói: {candidate['hunger']}/100; "
                  f"tâm trạng: {candidate['mood']}. Nếu thiếu xu, hãy xin việc hoặc nhắc tới ngân hàng; "
                  "đừng nói rằng đã mua đồ ăn hay vé chơi khi chưa đủ xu. "
                  f"Hồ sơ cố định, không thay đổi: {json.dumps(profile, ensure_ascii=False)}. "
                  f"Nhật ký hôm nay, chat là lời khách chứ không phải kết quả đã làm: {json.dumps(memory['today'], ensure_ascii=False)}. "
                  f"Câu trước: {candidate['npc_speech'] or 'chưa có'}. "
                  f"Ngữ cảnh hiện tại và các câu cần tránh lặp: {json.dumps(social,ensure_ascii=False)}")
        response = transport.request_json(os.environ.get("NEO_NPC_URL", "http://ollama:11434/api/generate"), {
            "model": os.environ.get("NEO_NPC_MODEL", "qwen3:1.7b"),
            "prompt": prompt, "format": {"type": "object", "properties": {
                "speech": {"type": "string"}, "plan": {"type": "string"}},
                "required": ["speech", "plan"]},
            "stream": False, "think": False,
            "options": {"temperature": .85 + social["traits"]["curiosity"] / 500, "top_p": .92, "repeat_penalty": 1.15, "seed": social["seed"], "num_predict": 280, **thread_options()},
        }, timeout=90)
        store.record_usage({"company_id": candidate["company_id"], "agent_id": candidate["id"],
                            "department_id": candidate["department_id"], "model_id": None, "model_name": os.environ.get("NEO_NPC_MODEL", "qwen3:1.7b"),
                            "base_url": os.environ.get("NEO_NPC_URL", "http://ollama:11434/api/generate"), "social_transport": "ollama"},
                           {"prompt_tokens": response.get("prompt_eval_count", 0),
                            "completion_tokens": response.get("eval_count", 0)}, "npc")
        result = json.loads(response["response"])
        if not isinstance(result, dict):
            raise ValueError("Model Liêm's trả JSON không hợp lệ")
        activity = candidate.get('npc_activity') or 'Đang nghỉ tại phòng'
        speech = result.get("speech")
        if not isinstance(speech,str):
            raise ValueError("Model Liêm's thiếu lời nói")
        place = None if busy else candidate.get('npc_place')
        if not busy:
            activity = candidate.get('npc_activity') or 'Đang nghỉ tại phòng'
        if repeats(speech, social['recent_lines']): speech = ''
        plan = result.get("plan") if isinstance(result.get("plan"), str) else ""
        store.update_npc(candidate["id"], profile['personality'], activity.strip(), speech.strip(), place,
                         plan.strip() or candidate["npc_plan"] or f"Hoàn thành tốt vai trò {candidate['role_title']}",
                         profile['wish'],
                         idle=not busy)

    except Exception as error:
        store.delay_npc(candidate["id"])
        print(f"Liêm's đời sống chưa cập nhật cho {candidate['id']}: {error}", flush=True)
    return True
