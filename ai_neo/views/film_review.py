"""Human review and import preview pages; these functions never call MCP."""

import json
from html import escape as h
from .layout import layout, csrf_input


def film_episode_review_page(company_id, episode_id, data, csrf):
    body = f'<a href="/companies/{company_id}/film">← Quay lại</a><h1>Xem kịch bản tập</h1><pre>{h(json.dumps(data, ensure_ascii=False, indent=2))}</pre>'
    body += f'<form method="post" action="/companies/{company_id}/film/manage/approve-episode">{csrf_input(csrf)}<input type="hidden" name="episode_id" value="{h(episode_id)}"><button>Duyệt phiên bản tập này</button></form>'
    return layout('Xem kịch bản tập', body)


def film_job_review_page(company_id, job_id, context, csrf):
    body = f'<a href="/companies/{company_id}/film">← Quay lại</a><h1>Xem trước nội dung</h1><pre>{h(json.dumps(context, ensure_ascii=False, indent=2))}</pre>'
    for decision, label in [('approve', 'Duyệt'), ('reject', 'Từ chối')]:
        body += f'<form method="post" action="/companies/{company_id}/film/manage/review-job">{csrf_input(csrf)}<input type="hidden" name="job_id" value="{h(job_id)}"><input type="hidden" name="action" value="{decision}"><button>{label}</button></form>'
    return layout('Duyệt Film Studio', body)


def film_import_preview_page(company_id, document, mode, preview, csrf):
    form_html = f'<form method="post" action="/companies/{company_id}/film/manage/import-script">{csrf_input(csrf)}<input type="hidden" name="mode" value="{h(mode)}"><textarea hidden name="document">{h(document)}</textarea><button>Áp dụng bản đã xem trước</button></form>'
    body = f'<a href="/companies/{company_id}/film">← Quay lại</a><h1>Xem trước thay đổi</h1><pre>{h(json.dumps(preview, ensure_ascii=False, indent=2))}</pre>{form_html}'
    return layout('Xem trước script', body)
