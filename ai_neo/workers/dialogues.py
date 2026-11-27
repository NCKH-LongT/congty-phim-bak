"""Contextual staff/vendor conversations and natural fallbacks."""

import json
import os
import re
import time
from ai_neo.office_economy import VENDOR_PERSONAS, persona_hint
import secrets
from ai_neo.social_world import repeats, RNG
from ai_neo.workers import transport
from ai_neo.workers.ollama import thread_options


def _dialogue_fallback(candidate):
    """Contextual alternatives; silence is preferable to another duplicate sentence."""
    social=candidate.get('social',{})
    recent=social.get('recent_lines',[])
    profile=social.get('profile',{})
    interests=profile.get('interests','nghe nhạc')
    if candidate['partner'] is None:
        place=candidate['vendor_index']
        openings=(
            [('Mình đang phân vân giữa vị thanh và vị ngọt, bạn gợi ý thử nhé.', 'Bạn thường uống ngọt cỡ nào? Mình chọn theo gu của bạn cho dễ.'),
             ('Mùi trà thơm thật, đứng ở đây tự nhiên muốn nghỉ một chút.', 'Bạn cứ thong thả nhé, cần xem món nào thì nói mình.')],
            [('Nồi nước dùng thơm quá, hôm nay có cay nhiều không?', 'Mình để ớt riêng, bạn ăn đến đâu thêm đến đó nhé.'),
             ('Mình muốn ăn món nóng, phần vừa thôi để còn quay lại làm.', 'Được, bạn cứ chọn phần hợp sức ăn, cần thêm rau cứ nói mình.')],
            [('Nước dùng thơm quá, mình ăn vị nhẹ được không?', 'Được chứ, mình để gia vị riêng để bạn tự nêm nhé.'),
             ('Quán có chỗ ngồi yên một chút không? Mình muốn nghỉ đầu óc.', 'Bạn ngồi góc bên này nhé, cần gì cứ gọi mình.')],
            [('Mình muốn chơi một lượt ngắn, có cần đợi lâu không?', 'Bạn xem hàng chờ cùng mình nhé rồi chọn trò cho vừa giờ nghỉ.'),
             ('Hôm nào đông đồng nghiệp chắc chơi vui hơn nhỉ?', 'Ừ, bạn rủ thêm người quen thì mình chỉ luật cho cả nhóm.')],
            [('Mình muốn hiểu rõ khoản vay trước khi quyết định.', 'Mình sẽ dựa vào lương và thâm niên để giải thích hạn mức cho bạn.'),
             ('Mình đang tính để dành một ít, bạn giúp xem dòng tiền nhé.', 'Được, mình cùng xem tiền đã nhận và những khoản phải trả trước.')],
        )
        pairs=list(openings[place])
        if social.get('menu') and place != 3:
            item=RNG.choice(social['menu'])
            pairs.extend([(f"{item['name']} có vị thế nào? Mình muốn chọn cho hợp hôm nay.", 'Bạn thích vị nhẹ hay đậm? Nói mình biết gu rồi mình tư vấn nhé.'),
                          (f"Mình thấy {item['name']} giá {item['sale_price']} xu, còn món này không?", 'Có trên thực đơn đấy, mình kiểm tra lượt phục vụ cho bạn nhé.')])
        if social.get('previous_visits'):
            last=social['previous_visits'][0]
            if last['complaint']:
                pairs.append(('Lần trước mình chưa hài lòng lắm, quán đã xem góp ý chưa?', 'Mình có ghi lại phản hồi của bạn. Để mình xem kỹ món và cách phục vụ nhé.'))
    else:
        pairs=[(f"Dạo này mình muốn dành thêm thời gian cho {interests.lower()}, bạn thấy sao?", 'Bạn thử dành một khoảng ngắn trước xem có hợp nhịp sinh hoạt không.'),
               ('Lúc rảnh bạn thích ngồi yên hay đi dạo một vòng?', 'Mình tùy tâm trạng, hôm nay nói chuyện nhẹ một chút cũng được.'),
               ('Mình đang cân nhắc bữa ăn tiếp theo, bạn có gợi ý nào không?', 'Cứ chọn món hợp túi tiền và sức ăn của mình trước nhé.'),
               ('Có lúc mình muốn thử điều mới, nhưng lại thích cảm giác quen thuộc.', 'Bạn thử một thay đổi nhỏ thôi, hợp thì giữ, không thì đổi lại.'),
               ('Mình muốn nghỉ yên vài phút cho đầu óc thoáng hơn.', 'Ừ, cứ nghỉ nhé. Khi nào muốn chuyện trò thì gọi mình.')]
    pairs += [(f"Mình đang quan tâm đến {interests.lower()}, lúc nghỉ lại muốn tìm hiểu thêm.", 'Nghe thú vị đấy, bạn thích điều gì nhất ở chuyện đó?')]
    RNG.shuffle(pairs)
    for first,reply in pairs:
        if not repeats(first,recent) and not repeats(reply,recent): return first,reply
    return '', ''


def _dialogue_stiff(first, reply, candidate=None):
    lines = (first, reply)
    if any(re.search(r"\b(có việc gì|xin chào|chào bạn quán|tôi là (?:chủ quán|nhân viên))\b", line, re.I)
           for line in lines):
        return True
    if any(re.search(r"\b(mình là|em là|tôi là|dự định chưa rõ|tâm trạng bình thường|"
                     r"chủ quán là|vai trò|tính cách|người mở lời|người đáp|nợ \d+ xu|đói \d+/\d+)\b", line, re.I)
           for line in lines):
        return True
    if any(len(line.split()) < 2 or len(line) > 180 for line in lines):
        return True
    if re.search(r"\b\d+\s*xu\b", reply, re.I) and not re.search(r"\b(giá|bao nhiêu|mấy xu)\b", first, re.I):
        return True
    # Small models sometimes return stage directions for peer conversations too.
    if any(re.search(r"\b(bước vào|nhìn quanh|rồi nói|người khách|người mở lời|người đáp)\b", line, re.I)
           or re.match(r"^(cô ấy|anh ấy|cô|họ)\s+(ngồi|đứng|lấy|cười|nhìn|bước|nói)",line,re.I) for line in lines):
        return True
    if candidate:
        names=[candidate['agent']['name']]+([candidate['partner']['name']] if candidate['partner'] else [])
        if any(re.match(rf"^{re.escape(name)}\s+(đứng|ngồi|bước|nhìn|cười|nói|lấy)\b",line,re.I) for name in names for line in lines):
            return True
    if candidate and candidate["partner"] is None:
        if re.search(rf"\b{re.escape(candidate['agent']['name'])}\b",first,re.I):
            return True
        if any(re.search(r"\b(một người|người khách|khách hàng|chủ quán|cửa hàng|bước vào|nhìn quanh|rồi nói)\b", line, re.I)
               or ":" in line or "'" in line or '"' in line for line in lines):
            return True
        if not re.search(r"\b(mình|tôi|em|chị|anh|bạn|cậu)\b", first, re.I):
            return True
        if re.search(r"\b(có ai|bạn quán|quán hủ tiếu gì)\b", first, re.I):
            return True
        if not re.search(r"\b(em|bạn|anh|chị|cậu)\b", reply, re.I):
            common = set(re.findall(r"\w+", first.casefold())) & set(re.findall(r"\w+", reply.casefold()))
            common -= {"hôm", "nay", "mình", "tôi", "bạn", "em", "chị", "đây", "đó",
                       "vừa", "mới", "muốn", "đang", "không", "gì", "món", "ăn", "thử"}
            if not any(len(word) >= 3 for word in common):
                return True
        if re.search(r"\b(?:mình|em|tôi) (?:muốn thử|đang đói|có thể thử)\b", reply, re.I):
            return True
    return False


def conversation_once(store):
    """Use the Docker Ollama model for a visible employee-to-employee or shop conversation."""
    candidate = store.conversation_candidate()
    if not candidate:
        return False
    with store.background_worker(candidate['company_id'], 'npc_dialogue') as granted:
        return _conversation_once(store, candidate) if granted else False


def _conversation_once(store, candidate):
    agent = candidate["agent"]
    memory = store.daily_context(agent['id'])
    candidate['social'] = store.social_context(agent['id'],candidate['partner']['id'] if candidate['partner'] else None,candidate['vendor_index'])
    social = candidate['social']
    partner = candidate["partner"]
    counterpart = candidate["vendor_name"] if partner is None else partner["name"]
    topic = social['topic']
    if partner is None:
        vendor_context = (
            f"Người đáp là {counterpart}, tính cách {VENDOR_PERSONAS[candidate['vendor_index']]}. "
            "Chỉ khi khách hỏi món hoặc giá mới bàn thực đơn; nếu không thì đáp chuyện đời thường. "
            "Giá hiện tại chỉ theo thực đơn; quyết định trước có thể đã hết khuyến mãi. Không nói đã bán hàng, chuyển tiền hay duyệt vay."
        )
    else:
        vendor_context = (f"Người đáp là {partner['name']}, tính cách "
                          f"{partner['npc_personality'] or persona_hint(partner['id'])}.")
    profile_keys=('personality','interests','speaking_style','wish')
    context={'giờ':social['time'],'chủ_đề':topic,
             'người_nói':{'tên':agent['name'],**{k:memory['profile'][k] for k in profile_keys},
                          'tính_cách_0_100':social['traits'],'nhu_cầu':social['needs'],'hoạt_động':social['activity']},
             'người_đáp':{'tên':counterpart,**{k:v for k,v in social.get('partner_profile',{}).items() if k in profile_keys},
                          'tính_cách_0_100':social.get('partner_traits',{})},
             'số_lần_gặp':social.get('shared_turns',0),'sự_kiện_thật':memory['today'][-3:],
             'tránh_lặp':social['recent_lines'][:12]}
    if partner is None:
        context['quán']={'thực_đơn':[{'tên':m['name'],'giá':m['sale_price']} for m in social.get('menu',[])],
                         'quyết_định_trước':social.get('business',{}).get('decision',''),
                         'khuyến_mãi_còn_hiệu_lực':social.get('business',{}).get('promo_until',0)>time.time(),
                         'trải_nghiệm_trước':social.get('previous_visits',[])}
    prompt=("Hai người đang nói chuyện đời thường. Trả JSON employee_line và reply_line. "
            "Mỗi giá trị chỉ là lời nói TRỰC TIẾP, xưng mình/bạn hoặc tớ/cậu; không lời kể, không mô tả cử chỉ. "
            "Câu đầu 8–20 từ; câu đáp 4–20 từ, đáp đúng ý câu đầu. "
            "Không chào hỏi khuôn mẫu, không hỏi có việc gì không, không đọc chỉ số. "
            "Nói theo tính cách, sở thích và nhu cầu thật; không bịa đã làm việc, mua hàng hay chuyển tiền. "
            +vendor_context+"\nNgữ cảnh: "+json.dumps(context,ensure_ascii=False)+
            "\nBây giờ viết đúng LỜI NÓI của hai người. Không viết tên người trước câu, không viết hành động. "
            "Dùng một chi tiết cụ thể có trong ngữ cảnh. Chỉ xuất JSON có employee_line, reply_line.")

    try:
        for attempt in range(2):
            response = transport.request_json(os.environ.get("NEO_NPC_URL", "http://ollama:11434/api/generate"), {
                "model": os.environ.get("NEO_NPC_MODEL", "qwen3:1.7b"),
                "prompt": prompt, "format": {"type": "object", "properties": {
                    "employee_line": {"type": "string"}, "reply_line": {"type": "string"}},
                    "required": ["employee_line", "reply_line"]},
                "stream": False, "think": False,
                "options": {"temperature": .85 + social["traits"]["curiosity"] / 500, "top_p": .92, "repeat_penalty": 1.15, "seed": secrets.randbits(31), "num_predict": 350, **thread_options()},
            }, timeout=90)
            store.record_usage({"company_id": candidate["company_id"], "agent_id": agent["id"],
                                "department_id": agent["department_id"], "model_id": None, "model_name": os.environ.get("NEO_NPC_MODEL", "qwen3:1.7b"),
                                "base_url": os.environ.get("NEO_NPC_URL", "http://ollama:11434/api/generate"), "social_transport": "ollama"},
                               {"prompt_tokens": response.get("prompt_eval_count", 0),
                                "completion_tokens": response.get("eval_count", 0)}, "npc_dialogue")
            result = json.loads(response["response"])
            first, reply = result.get("employee_line"), result.get("reply_line")
            if not all(isinstance(line, str) and line.strip() for line in (first, reply)):
                raise ValueError("Model hội thoại thiếu câu trả lời")
            stiff = _dialogue_stiff(first, reply, candidate) or repeats(first,social["recent_lines"]) or repeats(reply,social["recent_lines"])
            if not stiff:
                break
            if attempt:
                first, reply = _dialogue_fallback(candidate)
                break
            prompt += (f"\nTránh lặp lại cách nói thiếu tự nhiên này: {first!r} / {reply!r}. "
                       "Viết lại như hai người quen đang trò chuyện tiếp, vào thẳng chuyện.")
        if not store.save_office_dialogue(candidate, first.strip(), reply.strip()):
            return False

    except Exception as error:
        print(f"Hội thoại Liêm's chưa cập nhật cho {candidate['company_id']}: {error}", flush=True)
        try:
            first, reply = _dialogue_fallback(candidate)
            store.save_office_dialogue(candidate, first, reply)
        except Exception as fallback_error:
            print(f"Lời thoại dự phòng chưa lưu được: {fallback_error}", flush=True)
    return True
