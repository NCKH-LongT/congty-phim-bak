"""Report gateway capabilities separately from the automatic plan contract."""

from ai_neo import film_mcp
from ai_neo.film_sync.protocol import accepts_fields


GATEWAY_GROUPS = (
    ('Đọc dự án và asset', ('film_find_projects', 'film_get_project_state', 'film_list_assets')),
    ('Tạo / sửa dự án trực tiếp', ('film_get_account', 'film_create_project', 'film_update_project')),
    ('Gửi kịch bản và catalog nháp', ('film_submit_byteplus_script', 'film_submit_image_prompt_catalog')),
    ('Nhập kịch bản có kiểm tra revision', ('film_get_script_transfer', 'film_preview_episode_import', 'film_import_episodes')),
    ('Tạo ảnh và theo dõi job', ('film_generate_image', 'film_get_job', 'film_get_generated_image_preview')),
    ('Chuyển PNG theo chunk', ('film_begin_png_upload', 'film_append_png_chunk', 'film_finish_png_upload')),
    ('Tạo và xem take', ('film_generate_shot_video', 'film_get_take_context', 'film_get_take_video_chunk')),
    ('Ghép prompt, ảnh đã duyệt và tạo take Seedance Mini',
     ('film_prepare_shot_seedance_mini', 'film_generate_shot_seedance_mini', 'film_get_generation_job')),
    ('Phụ đề SRT', ('film_start_shot_transcription', 'film_get_shot_srt', 'film_get_render_srt')),
    ('Người dùng duyệt nội dung', ('film_approve_episode_script', 'film_review_generated_content',
                                'film_review_import_image', 'film_review_take')),
    ('Đồng bộ duyệt kịch bản từ Liêm Studio', ('film_get_script_transfer', 'film_import_approved_episodes')),
)

# These are the fields the plan worker actually sends, not aliases for gateway
# tools with different billing, revision and idempotency semantics.
PLAN_CONTRACTS = (
    ('Tạo dự án theo kế hoạch', 'film_create_project', 'name brief sourcePlanId idempotencyKey'),
    ('Cập nhật kế hoạch', 'film_update_project', 'projectId name brief scope sourcePlanId sourceRevision idempotencyKey'),
    ('Đồng bộ kết quả đã duyệt', 'film_sync_plan_artifact',
     'projectId sourcePlanId sourceJobId sourceRunId inputRevision kind content internalReview idempotencyKey'),
    ('Tạo ảnh nhân vật tự động', 'film_generate_character_images',
     'projectId sourcePlanId sourceJobId inputRevision input idempotencyKey budgetUsd provider'),
    ('Tạo video theo model khác', 'film_create_video',
     'projectId sourcePlanId sourceJobId inputRevision input idempotencyKey budgetUsd'),
    ('Chuẩn bị shot Seedance Mini', 'film_prepare_shot_seedance_mini', 'projectId shotId'),
    ('Tạo take Seedance Mini', 'film_generate_shot_seedance_mini',
     'projectId shotId idempotencyKey confirmPaid expectedScriptVersionId prompt imageVersionIds durationSec resolution generateAudio watermark'),
    ('Render tự động', 'film_render_project',
     'projectId sourcePlanId sourceJobId inputRevision input idempotencyKey budgetUsd'),
    ('Theo dõi media tự động', 'film_get_generation_job', 'projectId jobId'),
    ('Bắt đầu upload PNG', 'film_begin_png_upload',
     'projectId catalogCode variant prompt description size sha256 idempotencyKey'),
    ('Chuyển từng phần PNG', 'film_append_png_chunk', 'uploadId index base64'),
    ('Hoàn tất PNG nháp', 'film_finish_png_upload', 'uploadId'),
    ('Đọc biên nhận ảnh PNG', 'film_get_import_item_media', 'projectId itemId'),
    ('Chọn timeline để render', 'film_list_timeline_versions', 'projectId'),
)


def connection_report(store, owner_id, company_id):
    store.company(owner_id, company_id)
    tools = {tool['name']: tool for tool in film_mcp.list_tools(store, owner_id, company_id)}
    gateway = [dict(label=label, available=all(name in tools for name in names),
                    missing=[name for name in names if name not in tools])
               for label, names in GATEWAY_GROUPS]
    plans = []
    for label, name, fields in PLAN_CONTRACTS:
        supported = accepts_fields(tools.get(name), fields.split())
        plans.append(dict(label=label, tool=name, available=supported,
                          reason='' if supported else 'Thiếu công cụ' if name not in tools else 'Schema chưa khớp worker kế hoạch'))
    return dict(endpoint=film_mcp.mcp_url(), tool_count=len(tools), gateway=gateway,
                plans=plans, plan_ready=all(item['available'] for item in plans))
