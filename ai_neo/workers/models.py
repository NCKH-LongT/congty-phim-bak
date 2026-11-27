"""Assigned work models, prompts and generated artifact storage."""

import base64
import json
import os
from ai_neo.studio_pipeline import handoff_response_format
from ai_neo.workers import transport
from ai_neo.model_limits import MAX_RESPONSE_CHARS, OutputTokenLimitError, TRUNCATED_REASONS


VIETNAMESE_OUTPUT = (
    'Mọi nội dung giải thích, bàn giao, câu hỏi và lựa chọn gửi người dùng phải viết bằng tiếng Việt có dấu, '
    'đầy đủ dấu thanh và đúng chính tả. Nội dung sáng tác của phim phải theo ngôn ngữ người dùng đã yêu cầu; '
    'nếu yêu cầu tiếng Anh thì viết lại logline, ý tưởng, kịch bản, lời thoại, prompt ảnh và prompt video bằng tiếng Anh, '
    'không chỉ đổi nhãn hoặc ghi chú. '
    'Không viết tiếng Việt không dấu, không bỏ dấu để tiết kiệm token. '
    'Nếu nội dung cũ hoặc brief không dấu, hãy viết lại có dấu khi diễn đạt câu trả lời; không sao chép cách viết không dấu. '
    'Giữ nguyên mã định danh, khóa JSON, URL, tên riêng và đoạn trích cần nguyên văn. '
    'Tự kiểm tra dấu tiếng Việt trước khi trả kết quả.'
)


def model_token(model):
    if model.get("enabled",1) == 0:
        raise RuntimeError("Model đã tắt; kích hoạt trong Model & nhân sự trước khi dùng.")
    from ai_neo.model_connection import connection_info
    info = connection_info(model)
    if info['model_mismatch']:
        raise RuntimeError(f"Model ID {model.get('model_name', '')} không phù hợp endpoint {info['provider']}. Kiểm tra nhà cung cấp và chọn model khác.")
    if model.get("api_key"):
        return model["api_key"]
    secret_env = model.get("secret_env", "")
    from ai_neo.model_secrets import validate_model_secret
    validate_model_secret(secret_env)
    token = os.environ.get(secret_env, "") if secret_env else ""
    if secret_env and not token:
        raise RuntimeError(f"Thiếu biến môi trường {secret_env} cho model.")
    if not token and info['credential'] == 'missing':
        raise RuntimeError(f"Thiếu API key {info['provider']} cho model {model.get('model_name', '')}. Chọn model khác hoặc cập nhật key trong Model & nhân sự.")
    return token


def prompt_for(job):
    prior = "\n\n".join(
        f"{item['step_name']}:\n{item['result_text'][:6000]}" for item in reversed(job["previous"])
    )
    step_name = job.get("step_name", "Công việc chuyên môn")
    base = f"Tên dự án: {job['title']}\nBước hiện tại: {step_name}\nYêu cầu: {job['brief']}\n"
    if prior and not job.get('plan_id'):
        # Studio plans already carry the complete approved inputs in packet.inputs.
        # Repeating their first 6,000 characters inflates the request without new context.
        base += f"\nKết quả các bước trước:\n{prior}\n"
    if job["error_text"]:
        base += f"\nGóp ý cần sửa: {job['error_text']}\n"
    if job.get('plan_id'):
        if job.get('packet', {}).get('output_repair'):
            base += ('\nĐây là lượt tự sửa phiếu bàn giao trước. Đọc output_repair trong phiếu: giữ nội dung còn đúng, '
                     'sửa lỗi định dạng và các trường bị thiếu. Dùng đúng task_id/project_id/input_revision hiện tại. '
                     'Không tự xác nhận duyệt, không bịa nội dung/file và không bỏ câu hỏi thực sự còn thiếu.\n')
        base += ('\nDùng thông tin đã có trong brief, đầu vào được duyệt và các câu trả lời trong clarifications. '
                 'Nếu một lượt có proposal_revision, đề xuất của lượt đó giống nguyên văn proposal ở revision được nêu. '
                 'Đọc user_guidance trong phiếu: đó là quyết định và ghi chú của người dùng từ các bước trước. '
                 'Áp dụng chúng vào nội dung ý tưởng, cốt truyện, cảnh, shot và prompt cần tạo; nếu người dùng đổi yêu cầu, '
                 'cập nhật chính nội dung đầu ra theo yêu cầu mới. Quyết định mới nhất có hiệu lực khi các ghi chú mâu thuẫn. '
                 'Không hỏi lại thời lượng, phong cách, phạm vi, ngân sách hoặc chế độ duyệt đã được cung cấp. '
                 'Không hỏi lại câu hỏi trong user_guidance đã có câu trả lời; chỉ hỏi chi tiết mới thật sự cần hoặc phần đã thay đổi. '
                 'Chỉ ghi missing cho thông tin thực sự cản trở bước hiện tại; viết câu hỏi cụ thể bằng tiếng Việt có dấu. '
                 'Nếu có thể tiếp tục với giả định ít ảnh hưởng, ghi rõ giả định trong output để người dùng duyệt. '
                 'Không tự xác nhận quyết định của người dùng, không thay đổi ngân sách hoặc quyền gọi công cụ.\n')
        base += (VIETNAMESE_OUTPUT + '\nKhi cần người dùng chọn, mỗi mục missing là một câu hỏi riêng cho một quyết định. '
                 'Thêm questions: danh sách {"question": câu hỏi đúng nguyên văn trong missing, "options": [các phương án]}. '
                 'Mỗi câu hỏi có 2–6 phương án cụ thể, khác nhau, ngắn gọn và có dấu; '
                 'nếu cần nhập nội dung tự do thì options=[]. Giao diện tự thêm Ý khác, không cần tạo phương án này. '
                 'Nếu đề xuất hướng phim, options phải ghi đúng số hướng và tên hướng trong output. '
                 'Tách khán giả, thể loại, thời lượng, tỷ lệ khung hình… thành các câu hỏi riêng; '
                 'không hỏi lại dữ liệu đã chốt, không tự chọn thay người dùng. '
                 'Nếu đã đủ đầu vào thì missing=[] và questions=[].\n')
        if job['node_key'] == 'brief':
            base += ('Brief đã mô tả câu chuyện, hành động hoặc ý tưởng cụ thể được xem là hướng phim người dùng đã chọn: '
                     'phát triển thẳng thành brief sản xuất, không bắt chọn lại một trong ba hướng. '
                     'Chỉ đề xuất các hướng khác nhau khi người dùng yêu cầu tìm ý tưởng hoặc chưa đưa ra hướng phim.\n')
        if job['node_key'] in ('brief', 'story', 'episode', 'shots'):
            base += ('Nếu người dùng bổ sung hoặc sửa prompt, ý tưởng, ngôn ngữ phim hay lời thoại, '
                     'hãy sửa trực tiếp phần sáng tác tương ứng và các trường episodes liên quan. '
                     'Giữ lời giải thích/câu hỏi giao diện bằng tiếng Việt, còn nội dung phim và prompt theo ngôn ngữ đã chốt.\n')
        if job['node_key'] in ('episode','shots'):
            from ai_neo.film_sync.script_schema import SHOT_INSTRUCTIONS
            base += SHOT_INSTRUCTIONS
            if job['node_key']=='episode':
                base += '\nĐây là bước kịch bản: episodes phải giữ nguyên đầy đủ lời thoại/hành động của output; chia cảnh, shots=[] để Khôi bổ sung sau. Số tập theo phiếu, mặc định 1 nếu chưa ghi.\n'
            else:
                base += '\nNếu có approved_script_episodes, giữ nguyên number/title của tập và stableId/order/title/content của từng cảnh đã duyệt. Chỉ bổ sung shots; không viết lại nội dung cảnh.\n'
        base += '\nPhiếu bàn giao đúng phiên bản: ' + json.dumps(job['packet'], ensure_ascii=False)
        base += ('\nTrả JSON với task_id, project_id, input_revision (khớp phiếu), status="draft", '
                 'output (nội dung đầy đủ, phần sáng tác đúng ngôn ngữ phim đã chọn), missing (danh sách), questions (câu hỏi và lựa chọn), next_recipient, estimated_cost. '
                 'Không có file/công cụ thì chỉ chuẩn bị prompt, ghi tên kết nối còn thiếu. Không tự nhận đã tạo media.')
        return base
    if job["step_kind"] == "script":
        return base + "\nViết kịch bản phim có logline, nhân vật, cảnh, hành động, lời thoại và chỉ dẫn hình ảnh. Dùng tiếng Việt rõ ràng."
    if job["step_kind"] == "character":
        return base + "\nTạo ảnh tham chiếu nhân vật theo kịch bản: gương mặt, phục trang, hình toàn thân, ánh sáng trung tính, nhất quán nhận diện, không chữ."
    if job["step_kind"] == "background":
        return base + "\nTạo ảnh bối cảnh theo kịch bản: không có nhân vật, phối cảnh rõ, bố cục điện ảnh, ánh sáng và chi tiết nhất quán, không chữ."
    if job["step_kind"] == "prop":
        return base + "\nTạo ảnh đạo cụ theo kịch bản: vật thể riêng biệt, hình dáng và chất liệu rõ, nhiều góc tham chiếu, không chữ."
    return base + (f"\nThực hiện đúng bước '{step_name}' theo vai trò. "
                   "Trả kết quả cụ thể để người điều hành kiểm duyệt.")


def run_model(store, job):
    token = model_token(job)
    base_url = job["base_url"].rstrip("/")
    prompt = prompt_for(job)
    if job["modality"] == "text":
        skill = store.work_skill(job)
        from ai_neo.department_skills.prompts import work_instructions
        from html import escape
        role_context = escape(work_instructions(job, skill), quote=False)
        prompt = skill + ('\n<role_context>\n' + role_context + '\n</role_context>\n' if role_context else '') + prompt
        system = (f"Bạn là {job['role_title']} của phòng {job['department_name']}. "
                  "Chỉ tạo bản nháp; không tự nhận là đã duyệt hoặc đã phát hành. " + VIETNAMESE_OUTPUT)
        from ai_neo.department_skills.defaults import SKILL_BOUNDARY
        system += ' ' + SKILL_BOUNDARY
        payload = {"model": job["model_name"],
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
            "temperature": .7, "max_tokens": job.get('output_tokens', 4096)}
        if job.get('plan_id'):
            payload['response_format'] = handoff_response_format(base_url, job.get('node_key', ''))
        if job.get('plan_id'):
            from ai_neo.studio_pipeline.input_limits import (
                InputReviewRequired, MAX_INPUT_BYTES, input_breakdown, input_fingerprint,
            )
            size = len((system + prompt).encode('utf-8'))
            fingerprint = input_fingerprint(system, prompt, job['model_id'])
            if size > store.studio_input_limit(job, fingerprint):
                store.studio_input_review_required(job, size, fingerprint, input_breakdown(job, skill, system, prompt))
                raise InputReviewRequired(
                    f'Gói đầu vào {size:,} byte vượt trần hiện tại; '
                    + ('chờ quản lý xem xét.' if size <= MAX_INPUT_BYTES else 'vượt trần cứng, cần rút gọn.'))
        response = transport.request_json(base_url + "/chat/completions", payload, token)
        usage = dict(response.get('usage') or {}) | {'_model': response.get('model') or job['model_name']}
        if job.get('plan_id'):
            choices = response.get('choices') or []
            original = (choices[0].get('message') or {}).get('content') if choices else ''
            if isinstance(original, list):
                original = '\n'.join(part.get('text', '') for part in original if isinstance(part, dict))
            store.studio_request_result(job, usage, provider_job_id=str(response.get('id') or ''),
                response_text=original if isinstance(original, str) else '',
                finish_reason=choices[0].get('finish_reason', '') if choices else '')
        choice = response['choices'][0]
        if choice.get('finish_reason') in TRUNCATED_REASONS:
            raise OutputTokenLimitError('Model đã chạm giới hạn token; quản lý sẽ kiểm tra cấp thêm.')
        if choice.get('finish_reason') == 'incomplete':
            raise ValueError('Model trả phản hồi chưa hoàn chỉnh; cần kiểm tra nguyên nhân.')
        content = choice["message"]["content"]
        if isinstance(content, list):
            content = "\n".join(part.get("text", "") for part in content if isinstance(part, dict))
        if not isinstance(content, str) or not content.strip():
            raise RuntimeError("Model không trả nội dung văn bản.")
        if len(content) > MAX_RESPONSE_CHARS:
            raise ValueError('Phản hồi vượt giới hạn lưu trữ 1 triệu ký tự; cần chia nhỏ công việc.')
        return content, usage
    from ai_neo.workers.images import generate_png, is_google_image_endpoint
    if is_google_image_endpoint(base_url):
        content, usage = generate_png(job, prompt[:12000], token)
        path = store.save_artifact(job['company_id'], job['id'], content, 'png')
        store.record_asset_version(job, path, prompt)
        return f"Ảnh đã tạo: {path}\nPrompt: {prompt[:12000]}", usage
    image_payload = {"model": job["model_name"], "prompt": prompt[:12000], "n": 1}
    if base_url != "https://api.x.ai/v1":
        image_payload["response_format"] = "b64_json"
    response = transport.request_json(base_url + "/images/generations", image_payload, token)
    image = response["data"][0]
    if image.get("b64_json"):
        content = base64.b64decode(image["b64_json"], validate=True)
        if len(content) > 20_000_000:
            raise RuntimeError("Ảnh vượt giới hạn 20 MB.")
        extension = "png" if content.startswith(b"\x89PNG") else "jpg" if content.startswith(b"\xff\xd8") else None
        if extension is None:
            raise RuntimeError("Định dạng ảnh trả về chưa được hỗ trợ.")
        path = store.save_artifact(job["company_id"], job["id"], content, extension)
        store.record_asset_version(job, path, prompt)
        return f"Ảnh đã tạo: {path}\nPrompt: {prompt[:12000]}", response.get("usage") or {}
    if isinstance(image.get("url"), str) and image["url"].startswith("https://"):
        store.record_asset_version(job, image["url"], prompt)
        return f"Ảnh đã tạo: {image['url']}\nPrompt: {prompt[:12000]}", response.get("usage") or {}
    raise RuntimeError("Model không trả ảnh base64 hoặc URL HTTPS.")
