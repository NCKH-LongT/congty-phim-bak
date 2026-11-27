"""Inline image contact sheet and explicit owner delegation controls."""

from html import escape as h
from urllib.parse import urlsplit
from ai_neo.views.layout import csrf_input


LABELS = dict(pending='Đã chuẩn bị prompt', submitting='Đang gửi tạo ảnh', generating='Đang tạo ảnh',
    review='Chờ duyệt ảnh', approving='Đang chốt trên Film Studio', approved='Đã duyệt', reused='Dùng ảnh đã có',
    changes='Đã nhận góp ý', refining='Đang sửa prompt', repair_pending='Phó giám đốc đang sửa prompt',
    failed='Tạo ảnh thất bại')


def character_panel(company_id, job, data, csrf):
    if not data:
        return ''
    base = f"/companies/{h(company_id)}/workflow/jobs/{h(job['id'])}/studio"
    fields = csrf_input(csrf) + f'<input type="hidden" name="revision" value="{job["input_revision"]}">'
    settings = data['policy']
    billing = ''
    if data.get('billing'):
        from ai_neo.billing.views import price_card, number
        billing=price_card(data['billing'],data.get('admin',False))
        billing+=f'<p>Credit khả dụng: {number(data["wallet"]["available"])} · <a href="/account/credits">Ví credit / Nạp PayOS</a></p>'
    policy_form = ''
    if job['status'] not in ('done','rejected','archived'):
        policy_form = f'''<details><summary>⚙ Người duyệt ảnh: {'Quản lý' if settings['reviewer']=='manager' else 'Tôi duyệt'}</summary>
<form method="post" action="{base}/character-policy" class="stack">{fields}
<label>Chọn người chốt ảnh<select name="reviewer"><option value="user" {'selected' if settings['reviewer']=='user' else ''}>Tôi xem và duyệt</option>
<option value="manager" {'selected' if settings['reviewer']=='manager' else ''}>Ủy quyền quản lý kiểm ảnh và duyệt</option></select></label>
<label>Tiêu chí kiểm ảnh<textarea name="criteria" maxlength="2000" required>{h(settings['criteria'])}</textarea></label>
<label>Số lần quản lý được yêu cầu tạo lại / nhân vật<input type="number" name="max_revisions" min="0" max="3" value="{settings['max_revisions']}" required></label>
<p>Quản lý dùng model của An để xem ảnh và đối chiếu tiêu chí. Không đọc được ảnh hoặc chưa chắc chắn sẽ chuyển bạn duyệt.
Các lần viết prompt, kiểm ảnh và tạo lại dùng ngân sách/lượt được cấp của dự án.</p><button {'disabled' if data['busy'] else ''}>Lưu người duyệt ảnh</button></form></details>'''
    cards = []
    for entry in data['progress'].get('entries', []):
        error = str(entry.get('error') or '')
        restricted = 'copyright restriction' in error.lower()
        error_panel = ''
        if entry['state'] == 'failed' and error:
            advice = ('Film Studio cho biết nhà cung cấp nhận diện yêu cầu có thể liên quan đến hạn chế bản quyền. '
                      'Hãy kiểm tra quyền sử dụng và góp ý một cách thể hiện hoặc ảnh tham chiếu phù hợp trước khi tạo lại.'
                      if restricted else 'Hãy kiểm tra lỗi và điều chỉnh yêu cầu trước khi tạo lại.')
            error_panel = f'<p><strong>Film Studio báo lỗi:</strong> {h(error[:1200])}</p><p>{h(advice)}</p>'
        if entry.get('repair_reason'):
            error_panel += f'<p><strong>Phó giám đốc:</strong> {h(entry["repair_reason"][:1200])}</p>'
        if entry['state'] == 'repair_pending':
            error_panel += '<p>Đang kiểm tra đầu vào đã duyệt và quyền sử dụng trước khi gửi một prompt mới.</p>'
        preview = ''
        url = entry.get('preview_url','')
        parsed = urlsplit(url)
        if parsed.scheme == 'https' and parsed.hostname and not parsed.username and not parsed.password:
            preview = f'<a href="{h(url)}" target="_blank" rel="noopener noreferrer"><img class="result-image" loading="lazy" src="{h(url)}" alt="{h(entry["name"])} · bản {entry["attempt"]}" referrerpolicy="no-referrer"></a>'
        controls = ''
        if entry['state'] in ('review','failed') and job['status'] in ('waiting_tool','review'):
            approve = '<button name="decision" value="approve">✓ Chốt ảnh và tiếp tục</button>' if entry['state'] == 'review' else ''
            controls = f'''<form method="post" action="{base}/character-review" class="stack">{fields}
<input type="hidden" name="code" value="{h(entry['code'])}"><input type="hidden" name="candidate_id" value="{h(entry.get('remote_job_id',''))}">
<label>Góp ý cho bản tiếp theo<textarea name="feedback" maxlength="2000" rows="3" placeholder="Ví dụ: giữ gương mặt, đổi áo giáp sang màu đen…">{'Thử tạo lại ảnh theo prompt đã chốt.' if entry['state']=='failed' and not restricted else ''}</textarea></label>
<fieldset {'disabled' if data['busy'] else ''} class="review-actions">{approve}<button name="decision" value="changes" class="secondary-button">↻ Tạo lại theo góp ý</button></fieldset></form>'''
        qc = f'<p>{h(entry["qc"]["feedback"])}</p>' if entry.get('qc') else ''
        approved = f'<p>Asset: {h(entry["asset_id"])} · phiên bản {h(entry["version_id"])}</p>' if entry.get('version_id') else ''
        prior = []
        for old in entry.get('history', []):
            price = (f' · giá chốt {old["price_credits"]:,} credit · ${old["price_usd"]:g}'
                     if type(old.get('price_credits')) is int and type(old.get('price_usd')) in (int, float) else '')
            prior.append(f'<li>Bản {h(str(old.get("attempt", "?")))} · {h(str(old.get("remote_job_id") or "chưa có biên nhận"))}'
                         f'{h(price)} · {h(str(old.get("error") or "Đã nhận góp ý"))}</li>')
        prior_panel = f'<details><summary>Lượt ảnh trước</summary><ul>{"".join(prior)}</ul></details>' if prior else ''
        cards.append(f'''<article class="panel"><h3>{h(entry['code'])} · {h(entry['name'])}</h3>
<p>{h(LABELS.get(entry['state'],entry['state']))} · bản {entry['attempt']}</p>{preview}{qc}{approved}{error_panel}
{f'<p>Giá chốt lượt này: {entry["price_credits"]:,} credit · ${entry["price_usd"]:g} theo ngân sách kế hoạch.</p>' if 'price_credits' in entry else ''}
<details><summary>Prompt gửi Film Studio</summary><pre>{h(entry['prompt'])}</pre></details>{prior_panel}{controls}</article>''')
    history = ''.join(f'<li>{h(r["code"])} · bản {r["attempt"]} · {h(r["actor"])} · {h(r["decision"])}: {h(r["feedback"])} <small>{h(r["created_at"])}</small></li>' for r in data['history'][:40])
    return f'''<section class="panel" id="character-images"><h2>🎨 Ảnh nhân vật</h2>
<p>Vy tự chuẩn bị mã, tên và prompt từ nội dung đã chốt. Ảnh đã duyệt trong dự án được dùng lại; ảnh còn thiếu tạo bằng Film Studio.
Khi đủ ảnh đã duyệt, nhân viên bàn giao sang ghép shot và tạo video.</p>{billing}{policy_form}
{''.join(cards) or '<p>Nhân viên sẽ chuẩn bị hồ sơ khi đầu vào đã duyệt và Film Studio đã kết nối.</p>'}
<details><summary>Lịch sử duyệt và góp ý</summary><ul>{history or '<li>Chưa có quyết định.</li>'}</ul></details></section>'''
