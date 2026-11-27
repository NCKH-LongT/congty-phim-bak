"""Generate approved B/P catalog entries with the department's image model."""

import json
import re
from ai_neo.workers.models import model_token
from ai_neo.workers.images import generate_png, validate_image_model, is_google_image_endpoint
from ai_neo.workers.transport import RequestNotSent, RequestRejected
from .protocol import FilmWait, object_result
from ai_neo.workers.image_responses import ImageResponseError
from .image_receipts import save_response, read_response
from .png_upload import UPLOAD_CONTRACTS, checkpoint, upload_png


def image_token(model):
    try:
        validate_image_model(model)
        token = model_token(model)
        if not token and is_google_image_endpoint(model['base_url']):
            raise ValueError('Thiếu API key Gemini cho model ảnh.')
        return token
    except (ValueError, RuntimeError) as error:
        raise FilmWait(str(error), 'waiting_review') from error


def generate_scenery(store, client, op):
    for name, fields in UPLOAD_CONTRACTS.items():
        client.require(name, fields.split())
    progress = json.loads(op['progress_json'])
    model = store.scenery_model(op)
    if not progress and (not model or model['modality'] != 'image'):
        raise FilmWait('Sơn cần model ảnh được gán cho phòng Mỹ thuật. Đổi model phòng tại Model & nhân sự.', 'waiting_review')
    if not progress:
        image_token(dict(model))
    if not progress and model['image_unit_cost'] is None:
        raise FilmWait('Khai báo đơn giá mỗi ảnh cho model của Sơn trước khi tạo bối cảnh/đạo cụ.', 'waiting_review')
    if not progress:
        model = dict(model)
        catalog = object_result(client.call('film_get_image_prompt_catalog', {'projectId': op['film_project_id']}))
        from .catalog import ensure_scenery_catalog
        previous_write = client.write_started
        try:
            catalog = ensure_scenery_catalog(store, client, op, catalog)
        finally:
            # Catalog submission is idempotent and approval is reconciled by receipt.
            # Text calls have their own durable billing guard; PNG has not started.
            client.write_started = previous_write
        entries = [item for item in catalog.get('entries', []) if re.fullmatch(r'[BP]\d{2}', item.get('code',''))]
        if not entries or len(entries) > 100:
            raise FilmWait('Cần catalog B/P đã duyệt trên Film Studio để tạo đúng bối cảnh và đạo cụ.', 'waiting_review')
        prompts = []
        for item in entries:
            prompt = object_result(client.call('film_compose_image_prompt', dict(projectId=op['film_project_id'], code=item['code'])))
            if prompt.get('references') or prompt.get('missingReferences'):
                raise FilmWait('Model ảnh hiện dùng text-to-image; mục này cần adapter nhận ảnh tham chiếu.', 'waiting_review')
            text = prompt.get('prompt')
            if not isinstance(text, str) or not text.strip() or len(text) > 10000:
                raise ValueError('Film Studio chưa trả prompt ảnh hợp lệ, tối đa 10.000 ký tự.')
            prompts.append(dict(code=item['code'], prompt=text, state='pending'))
        cost = model['image_unit_cost'] * len(prompts)
        store.reserve_film_media(op, 'image', cost)
        progress = dict(entries=prompts, model_id=model['id'], model_name=model['model_name'],
                        base_url=model['base_url'], image_unit_cost=model['image_unit_cost'], estimatedCostUsd=cost)
        checkpoint(store, op, progress)
    files = []
    for entry in progress['entries']:
        code, prompt = entry['code'], entry['prompt']
        if entry['state'] == 'response_error':
            raise FilmWait(entry.get('error','Phản hồi ảnh cần kiểm tra. Mở kết quả công việc để tiếp tục.'),'waiting_review')
        if entry['state'] == 'generating':
            client.write_started = True
            raise ValueError('Lượt tạo PNG trước chưa lưu được kết quả; quản lý cần đối soát, không gọi model lại.')
        if entry.get('asset_id'):
            entry['file'] = upload_png(store, client, op, entry, progress)
            checkpoint(store, op, progress)
            files.append(entry['file'])
            continue
        if not model or (model['id'], model['model_name'], model['base_url'], model['image_unit_cost']) != (
                progress['model_id'], progress['model_name'], progress['base_url'], progress['image_unit_cost']):
            raise FilmWait('Model phòng đã đổi trong lúc tạo bộ ảnh. Quản lý cần kiểm tra để giữ đúng model/đơn giá.', 'waiting_review')
        model = dict(model)
        has_saved = bool(entry.get('response_file'))
        saved = read_response(store,op,entry) if has_saved else None
        token = '' if has_saved else image_token(model)
        store.renew_film_claim(op)
        if not has_saved:
            entry['state'] = 'generating'
            checkpoint(store, op, progress)
        client.write_started = True
        try:
            if has_saved:
                content, usage = generate_png(model,prompt,token,saved_response=saved)
            else:
                content, usage = generate_png(model,prompt,token,
                    on_response=lambda response: save_response(store,op,entry,progress,model,response))
        except ImageResponseError as error:
            entry.update(state='response_error',diagnostic=error.diagnostic,
                         error=str(error)+' Đã giữ phản hồi; mở kết quả công việc để xem và xử lý.')
            checkpoint(store,op,progress)
            raise FilmWait(entry['error'],'waiting_review') from error
        except RequestNotSent as error:
            entry['state'] = 'pending'
            checkpoint(store, op, progress)
            raise FilmWait('Chưa gửi yêu cầu tạo ảnh do lỗi DNS. Có thể làm lại sau khi kết nối ổn định.', 'waiting_connection') from error
        except RequestRejected as error:
            entry['state'] = 'pending'
            checkpoint(store, op, progress)
            raise FilmWait(str(error), 'waiting_review') from error
        local = store.save_artifact(op['company_id'], op['job_id'], content, 'png')
        asset_id = store.record_asset_version({'id':op['job_id'],'company_id':op['company_id'],
            'step_kind':'background' if code.startswith('B') else 'prop','model_name':model['model_name']}, local, prompt)
        entry.update(state='generated', asset_id=asset_id)
        checkpoint(store, op, progress)
        entry['file'] = upload_png(store, client, op, entry, progress)
        checkpoint(store, op, progress)
        files.append(entry['file'])
    return dict(projectId=op['film_project_id'],jobId=op['id'],status='succeeded',files=files,
                model_name=progress['model_name'],estimatedCostUsd=progress['estimatedCostUsd'])
