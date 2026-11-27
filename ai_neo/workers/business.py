"""NPC shopkeeper decisions through the local model."""

import json
import os
import secrets
import hashlib
from collections import Counter
from ai_neo.workers import transport
from ai_neo.workers.ollama import thread_options


def business_once(store):
    candidate=store.business_candidate()
    if not candidate: return False
    with store.background_worker(candidate['company_id'], 'npc_business') as granted:
        return _business_once(store, candidate) if granted else False


def _business_once(store, candidate):
    def fresh_name():
        """Keep the rules fallback varied when the local model is unavailable."""
        variants = (
            ('Trà cam quế', 'Trà sen mật ong', 'Trà gừng táo', 'Trà đào hạt chia'),
            ('Bún nấm rau củ', 'Cơm gà gừng', 'Miến chay thanh vị', 'Bánh cuốn nấm'),
            ('Hủ tiếu nấm', 'Mì rau củ', 'Phở gà thảo mộc', 'Bún cá thì là'),
            ('Vé ném vòng', 'Vé mê cung mini', 'Vé đua xe đôi', 'Vé thử thách phản xạ'),
        )[candidate['place']]
        used = {item['name'].casefold() for item in candidate['menu']}
        feedback = ' '.join(str(r.get('review_text', '')) for r in candidate['receipts'])
        start = int(hashlib.sha256(feedback.encode()).hexdigest()[:8], 16) % len(variants)
        for offset in range(len(variants)):
            name = variants[(start + offset) % len(variants)]
            if name.casefold() not in used:
                return name
        return None

    def fallback():
        receipts=candidate['receipts']
        issues=Counter(issue for receipt in receipts for issue in receipt.get('issues',[]))
        if issues['wait'] or issues['quality']:
            reason=f"{issues['wait']} góp ý đợi lâu, {issues['quality']} góp ý chất lượng; ưu tiên cải thiện phục vụ."
            return {'action':'improve','reason':reason}
        if issues['value']:
            return {'action':'discount','reason':f"{issues['value']} khách thấy giá chưa hợp túi tiền; thử mức dễ tiếp cận hơn."}
        if candidate['customers_last_day']<3 and not receipts:
            return {'action':'discount','reason':'Ít khách trong 24 giờ qua; thử giảm giá để khách dễ ghé.'}
        name = fresh_name() if issues['menu'] else None
        if name:
            return {'action':'new_item','name':name, 'price':(9,13,12,7)[candidate['place']],
                    'hunger':(16,45,43,0)[candidate['place']], 'mood':20,
                    'reason':f"Có {issues['menu']} góp ý muốn đổi lựa chọn; thử món/trò mới và theo dõi đánh giá khách."}
        return {'action':'hold','reason':'Giữ chất lượng, theo dõi lượt khách và dành vốn trước khi mở rộng.'}
    source='local_model'
    try:
        prompt=("Bạn là chủ quán trong một văn phòng mô phỏng. Chọn MỘT hành động kinh doanh dựa vào sổ sách thật. "
                "JSON: action (hold,discount,new_item,improve), reason; nếu new_item thêm name,price,hunger,mood. "
                "Giảm giá luôn là 2 xu trong 2 giờ. Cải thiện tốn 6 xu; nghiên cứu món/trò mới tốn 8 xu. "
                "Không chi quá vốn, không tự tạo khách/doanh thu, không lặp món. Giá 3–30, độ no 0–55, tinh thần 2–25. "
                "Dựa trên comment khách để sáng tạo tên món/trò mới có ý tưởng cụ thể; không chọn tên chung chung hoặc lặp thực đơn. "
                "Món phù hợp loại quán, khu vui chơi chỉ tạo vé/trò; quán bị phàn nàn cần cân nhắc chất lượng/tốc độ. "
                "receipts là những review CHƯA XEM: đọc review_text và issues, không đếm lời khen là phàn nàn. "
                "wait/quality: cân nhắc improve; value: discount; menu: new_item khi đủ vốn. "
                "Dẫn tên món, thời gian đợi hoặc giá trong góp ý để giải thích lựa chọn. "
                "Không xem lại một review thành nhiều phàn nàn mới. customers_last_day mới là số khách 24 giờ. "
                "Nếu khách hài lòng, có thể hold để giữ chất lượng; nếu thiếu vốn hãy nói rõ chưa thực hiện. "
                "Nêu lý do ngắn theo dữ liệu, không tuyên bố kết quả chưa xảy ra. Dữ liệu: "+
                json.dumps({k:v for k,v in candidate.items() if k!='lease'},ensure_ascii=False))
        response=transport.request_json(os.environ.get('NEO_NPC_URL','http://ollama:11434/api/generate'),{
            'model':os.environ.get('NEO_NPC_MODEL','qwen3:1.7b'),'prompt':prompt,'format':'json','stream':False,'think':False,
            'options':{'temperature':.85,'top_p':.9,'seed':secrets.randbits(31),'num_predict':280,**thread_options()}},timeout=60)
        store.record_usage({'company_id':candidate['company_id'],'agent_id':None,'department_id':None,'model_id':None,
            'model_name':os.environ.get('NEO_NPC_MODEL','qwen3:1.7b'),'base_url':os.environ.get('NEO_NPC_URL','http://ollama:11434/api/generate')},
            {'prompt_tokens':response.get('prompt_eval_count',0),'completion_tokens':response.get('eval_count',0)},'npc_business')
        decision=json.loads(response['response'])
        if not isinstance(decision,dict): raise ValueError('Quyết định không phải JSON object')
        if decision.get('action') == 'new_item':
            requested = any('menu' in receipt.get('issues', []) for receipt in candidate['receipts'])
            existing = {item['name'].casefold() for item in candidate['menu']}
            if not requested or str(decision.get('name','')).strip().casefold() in existing:
                decision = fallback()
        store.apply_business_decision(candidate,decision,source)
    except Exception:
        store.apply_business_decision(candidate,fallback(),'rules')
    return True
