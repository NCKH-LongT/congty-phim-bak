"""Private revision workbench for code-rendered film assets."""

import json
from html import escape as h

from ai_neo.views.layout import layout, workspace_nav, csrf_input
from ai_neo.studio_pipeline.contracts import NODE_MAP


def index_page(user, companies, company, revision, runs, csrf, message="", legacy=()):
    cid = h(company["id"])
    base = f"/companies/{cid}/direct-film"
    rows = "".join(f'<li><a href="{base}/{h(revision)}/{h(run["id"])}">{h(run["title"])} · {h(run["state"])}</a></li>'
                   for run in runs)
    old_rows = "".join(f'''<li><strong>{h(plan["title"])}</strong> · đóng băng
<form method="post" action="{base}/migrate">{csrf_input(csrf)}
<input type="hidden" name="plan_id" value="{h(plan["id"])}">
<label>Loại nội dung <select name="content_category"><option value="">Chưa chọn</option><option value="product">Sản phẩm</option><option value="news">Tin tức</option></select></label>
<label>Tỷ lệ phim<select name="aspect_ratio"><option value="9:16">9:16 · dọc</option><option value="16:9">16:9 · ngang</option></select></label>
<label>Chế độ duyệt<select name="review_mode"><option value="owner">Tôi duyệt từng bước</option><option value="manager">Trưởng phòng duyệt tự động và điều phối media</option></select></label>
<label>Chế độ duyệt<select name="review_mode"><option value="owner">Tôi duyệt từng bước</option><option value="manager">Trưởng phòng duyệt tự động</option></select></label>
<p class="muted">Chế độ tự động cần model văn bản có giá đã xác nhận để trưởng phòng kiểm tra. Quyết định và phí kiểm duyệt được lưu trong kho phim.</p>
<label>Trần API cho bản chuyển đổi (USD)<input name="budget_usd" type="number" min="0" max="10000" step="0.01" value="0" required></label>
<button>Chép kết quả đã duyệt vào kho revision</button></form></li>''' for plan in legacy)
    return layout("Dựng phim trực tiếp", f'''<a class="breadcrumb" href="/companies/{cid}/studio">← Kế hoạch phim</a>
<h1>Dựng phim trực tiếp</h1><p>Kho riêng của revision n8n: <code>{h(revision)}</code>.</p>
<p>Nhập ảnh đã duyệt để dựng shot bằng FFmpeg, sau đó ghép shot, cue nhạc và phụ đề kịch bản. Preview từ ảnh tĩnh được ghi rõ là dựng bằng code.</p>
{f'<p class="notice">{h(message)}</p>' if message else ''}
<section class="panel"><h2>Tạo phim</h2><form class="stack" method="post" action="{base}/runs">{csrf_input(csrf)}
<label>Tên phim<input name="title" maxlength="180" required></label>
<label>Yêu cầu phim<textarea name="brief" maxlength="12000" rows="5" required></textarea></label>
<label>Loại nội dung <select name="content_category"><option value="">Chưa chọn</option><option value="product">Sản phẩm</option><option value="news">Tin tức</option></select><small>Chọn khi quy trình đã duyệt có phân công theo loại nội dung.</small></label>
<label>Tỷ lệ phim<select name="aspect_ratio"><option value="9:16">9:16 · dọc</option><option value="16:9">16:9 · ngang</option></select></label>
<label>Trần chi phí API (USD); 0 chỉ dựng bằng code<input name="budget_usd" type="number" min="0" max="10000" step="0.01" value="0" required></label>
<button>Tạo run trong kho revision</button></form></section>
<section class="panel"><h2>Run đã tạo</h2><ul>{rows or '<li>Chưa có run.</li>'}</ul></section>
<section class="panel"><h2>Phim cũ đang đóng băng</h2><p>Chuyển kết quả văn bản và ảnh cục bộ đã duyệt; asset chỉ nằm trên AI Film cần tải lên lại. Không tự gửi lệnh model có phí.</p>
<ul>{old_rows or '<li>Không có kế hoạch cũ cần chuyển.</li>'}</ul></section>
<p><a href="/companies/{cid}/film-models">Cấu hình model phim video và giá dự kiến</a></p>''',
        workspace_nav(user,companies,csrf,company["id"]))


def run_page(user, companies, company, revision, run, steps, artifacts, requests, transcriptions, drafts, profiles, csrf,
             people=None, decisions=(), manifest=(), questions=()):
    cid, rid, run_id = h(company["id"]), h(revision), h(run["id"])
    base = f"/companies/{cid}/direct-film/{rid}/{run_id}"
    people = people or {}
    decisions_by_step = {item['step_key']:item for item in reversed(decisions)}
    completed = sum(step['state']=='done' for step in steps)
    shot_options = ''.join(f'<option value="{h(item["shot_key"])}">{h(item["shot_key"])} · {h(item["prompt"][:90])}</option>'
                           for item in manifest)
    shot_selector = (f'<label>Shot trong danh sách đã duyệt<select name="shot_key" required>{shot_options}</select></label>'
                     if manifest else '')
    manifest_panel = ('<section class="panel"><h2>Manifest shot đã duyệt</h2><ol>' +
                      ''.join(f'<li><strong>{h(item["shot_key"])}</strong> · {item["seconds"]} giây · {h(item["prompt"])}</li>'
                              for item in manifest) + '</ol></section>' if manifest else
                      '<p class="muted">Shot list chưa có manifest có cấu trúc; asset cũ cần đối chiếu thủ công.</p>')
    question_panel = ''.join(
        f'<section class="panel"><h2>Cần bạn làm rõ · {h(item["step_key"])}</h2>'
        f'<p>{h(item["question"])}</p><p class="muted">Các phòng liên quan chưa giải quyết được.</p>'
        f'<form class="stack" method="post" action="{base}/questions/{h(item["id"])}/answer">{csrf_input(csrf)}'
        + (f'<label>Gợi ý lựa chọn<select name="choice"><option value="">Tự nhập câu trả lời</option>'
           + ''.join(f'<option value="{h(option)}">{h(option)}</option>'
                     for option in json.loads(item['options_json'])) + '</select></label>'
           if json.loads(item['options_json']) else '')
        + '<label>Hoặc nhập câu trả lời<textarea name="answer" maxlength="4000" rows="3"></textarea></label>'
        '<button>Gửi câu trả lời và tiếp tục bước</button></form></section>'
        for item in questions if item['status']=='waiting_owner')
    images = [item for item in artifacts if item["kind"] == "images"]
    takes = [item for item in artifacts if item["kind"] == "takes" and
             not json.loads(item['metadata_json']).get('superseded')]
    audio = [item for item in artifacts if item["kind"] == "audio" and
             not json.loads(item['metadata_json']).get('superseded')]
    options = "".join(f'<option value="{h(item["id"])}">{h(item["step_key"])} · {h(item["id"][:8])}</option>' for item in images)
    draft_ids = {}
    for step in steps:
        if step['state']=='review' and step['step_key'] in ('takes','edit','music'):
            packet = json.loads(step['result_json'])
            draft_ids[step['step_key']] = set(packet.get('artifact_ids') or [packet.get('artifact_id')])
    files = ''
    for item in artifacts:
        metadata = json.loads(item['metadata_json'])
        shot = f' · shot {h(metadata["shot_key"])}' if metadata.get('shot_key') else ''
        remove = (f'<form method="post" action="{base}/drafts/{h(item["step_key"])}/{h(item["id"])}/remove">'
                  f'{csrf_input(csrf)}<button>Thay asset shot này</button></form>'
                  if run['review_mode']=='owner' and item['id'] in draft_ids.get(item['step_key'],set())
                  and item['kind'] in ('takes','subtitles','audio') else '')
        files += (f'<li>{h(item["kind"])} · {h(item["step_key"])}{shot} · '
                  f'<a href="{base}/files/{h(item["id"])}">{h(item["id"][:8])}</a> · '
                  f'{item["bytes"]:,} byte{remove}</li>')
    shot_hint = ", ".join(item["id"] for item in takes)
    music_hint = ", ".join(item["id"] for item in audio)
    subtitle_options = ''.join(f'<option value="{h(item["id"])}">{h(item["id"][:8])}</option>'
        for item in artifacts if item['kind'] == 'subtitles' and
        json.loads(item['metadata_json']).get('approved') and
        not json.loads(item['metadata_json']).get('superseded'))
    subtitle_hint = ', '.join(item['id'] for item in artifacts if item['kind'] == 'subtitles'
        and item['mime'] == 'application/x-subrip' and json.loads(item['metadata_json']).get('approved')
        and not json.loads(item['metadata_json']).get('superseded'))
    take_options = ''.join(f'<option value="{h(item["id"])}">{h(item["id"][:8])}</option>' for item in takes)
    assigned = {item["step_key"]: item for item in profiles if item["step_key"]}
    video_profile = assigned.get("takes")
    music_profile = assigned.get("music")
    video_rate = (f'{h(video_profile["name"])} · ${video_profile["price_usd"]:.4f}/giây'
                  if video_profile else 'Chưa gán model video')
    music_rate = (f'{h(music_profile["name"])} · ${music_profile["price_usd"]:.4f}/lượt'
                  if music_profile else 'Chưa gán model nhạc')
    receipt_rows = []
    for item in requests:
        poll = ''
        if item['step_key'] == 'takes' and item['provider_job_id'] and item['state'] not in ('succeeded','failed'):
            poll = (f'<form method="post" action="{base}/video/{h(item["id"])}/poll">'
                    f'{csrf_input(csrf)}<button>Kiểm tra task</button></form>')
        error = f' · {h(item["error"])}' if item['error'] else ''
        receipt_rows.append(f'<li>{h(item["step_key"])} · {h(item["provider"])} · '
            f'{h(item["state"])} · dự trù ${item["reserved_usd"]:.4f}{error}{poll}</li>')
    receipts = ''.join(receipt_rows)
    review_rows = []
    for job in transcriptions:
        error = f' · {h(job["error"])}' if job['error'] else ''
        editor = ''
        if job['state'] in ('review','approved') and job['id'] in drafts:
            editor = (f'<form class="stack" method="post" action="{base}/subtitles/{h(job["id"])}/approve">'
                f'{csrf_input(csrf)}<label>Sửa phụ đề SRT<textarea name="srt" rows="8" required>'
                f'{h(drafts[job["id"]])}</textarea></label><button>{"Gửi bản sửa cho trưởng phòng" if run["review_mode"]=="manager" else "Duyệt bản phụ đề này"}</button></form>')
        review_rows.append(f'<li>{h(job["id"][:8])} · {h(job["state"])}{error}{editor}</li>')
    step_cards = []
    for step in steps:
        result = json.loads(step['result_json'])
        artifact_id = result.get('artifact_id')
        asset = next((item for item in artifacts if item['id'] == artifact_id),None)
        preview = ''
        if asset:
            link = f'{base}/files/{h(artifact_id)}'
            if asset['mime'].startswith('image/'):
                preview = f'<img src="{link}" alt="Bản nháp {h(step["step_key"])}" style="max-width:320px">'
            elif asset['mime'] == 'video/mp4':
                preview = f'<video src="{link}" controls preload="metadata" style="max-width:360px"></video>'
            else:
                preview = f'<a href="{link}">Tải asset để duyệt</a>'
        description = h(result.get('text','')[:6000]) if result.get('text') else ''
        approval = (f'<form method="post" action="{base}/steps/{h(step["step_key"])}/approve">'
                    f'{csrf_input(csrf)}<button>Duyệt và bàn giao qua n8n</button></form>'
                    if step['state'] == 'review' and run['review_mode']=='owner' else '')
        retry = (f'<form method="post" action="{base}/steps/{h(step["step_key"])}/retry">'
                 f'{csrf_input(csrf)}<button>Kiểm tra lại model</button></form>'
                 if step['state'] == 'waiting_model' else '')
        review_receipts = [item for item in requests if item['step_key']=='review_'+step['step_key']]
        if step['state']=='review' and run['review_mode']=='manager' and review_receipts:
            latest = review_receipts[0]
            if latest['state']=='succeeded':
                retry += (f'<form method="post" action="{base}/steps/{h(step["step_key"])}/review-reconcile">'
                          f'{csrf_input(csrf)}<button>Áp quyết định từ biên nhận đã lưu</button></form>')
            elif latest['state']=='failed' and latest['actual_usd']==0 and step['error']:
                retry += (f'<form method="post" action="{base}/steps/{h(step["step_key"])}/review-retry">'
                          f'{csrf_input(csrf)}<button>Thử lại lượt bị từ chối trước khi gửi</button></form>')
        if (step['state']=='review' and step['error'] and run['review_mode']=='manager'
                and not review_receipts):
            retry = (f'<form method="post" action="{base}/steps/{h(step["step_key"])}/review-retry">'
                     f'{csrf_input(csrf)}<button>Thử kiểm duyệt lại sau khi sửa cấu hình</button></form>')
        error = f'<p class="error">{h(step["error"])}</p>' if step['error'] else ''
        assigned_person = people.get(step['agent_id'])
        person = assigned_person or next((item for item in people.values()
            if item.get('studio_key')==NODE_MAP[step['step_key']][2] and item.get('status')=='active'),{})
        person_name = (f'<a href="/companies/{cid}?agent={h(person["id"])}">{h(person["name"])}</a>'
                       if person else 'Chưa phân công')
        decision = decisions_by_step.get(step['step_key'])
        manager = people.get(decision['reviewer_id']) if decision else None
        planned_manager = next((item for item in people.values()
            if item.get('role_title')=='Trưởng phòng kiểm duyệt'
            and item.get('department_name')==person.get('department_name')
            and item.get('status')=='active'),None)
        reviewer_name = (f'<a href="/companies/{cid}?agent={h(manager["id"])}">{h(manager["name"])}</a>'
                         if manager else 'Trưởng phòng')
        review_line = (f'<p class="direct-review">{reviewer_name} · '
                       f'{h(decision["decision"])}: {h(decision["reason"])}</p>' if decision else
                       f'<p class="direct-review">Kiểm duyệt: {h(planned_manager["name"] if planned_manager else "Chưa gán trưởng phòng")}</p>'
                       if run['review_mode']=='manager' else '')
        step_cards.append(f'<article class="direct-step direct-step--{h(step["state"])}">'
            f'<div class="direct-step__top"><h3>{h(NODE_MAP[step["step_key"]][1])}</h3><span>{h(step["state"])}</span></div>'
            f'<p class="muted">{"Phụ trách" if assigned_person else "Dự kiến phụ trách"}: <strong>{person_name}</strong>'
            f'{" · " + h(person.get("department_name", "")) if person else ""}</p>'
            f'{review_line}{error}<div class="direct-step__result">{description}{preview}</div>{approval}{retry}</article>')
    return layout("Dựng phim · " + run["title"],f'''<div class="direct-film" data-direct-film-url="{base}">
<a class="breadcrumb" href="/companies/{cid}/direct-film">← Kho phim</a>
<header class="direct-hero"><div><p class="muted">DỰNG PHIM TRỰC TIẾP · {h(run['aspect_ratio'])}</p>
<h1>{h(run['title'])}</h1><p>{h(run['brief'])}</p></div>
<div class="direct-progress"><strong>{completed}/11</strong><span>bước hoàn tất</span><progress value="{completed}" max="11"></progress>
<span data-direct-live role="status">Đang kết nối cập nhật trực tiếp…</span></div></header>
<p>Trạng thái: {h(run['state'])}. Duyệt: <strong>{'Trưởng phòng tự động' if run['review_mode']=='manager' else 'Chủ công ty'}</strong>. Loại nội dung: {h({'product':'Sản phẩm','news':'Tin tức'}.get(run.get('content_category',''), 'Chưa chọn'))}. Trần API: ${run['budget_usd']:.2f}. Revision: <code>{rid}</code></p>
{('<p class="muted">Trưởng phòng hiện kiểm văn bản, định dạng và nguồn gốc asset; chưa xem ảnh, nghe nhạc hay đánh giá chất lượng nghệ thuật của video.</p>' if run['review_mode']=='manager' else '')}
<p><a href="/account/credits">Xem credit và các khoản giữ chờ đối soát</a>. Model có phí chỉ chạy khi đủ trần USD và credit khả dụng.</p>
{question_panel}
<form method="post" action="{base}/budget">{csrf_input(csrf)}<label>Tăng trần API (USD)
<input name="budget_usd" type="number" min="{run['budget_usd']:.2f}" max="10000" step="0.01" value="{run['budget_usd']:.2f}" required></label><button>Cập nhật trần</button></form>
<form method="post" action="{base}/aspect">{csrf_input(csrf)}<label>Tỷ lệ khung hình trước khi có clip
<select name="aspect_ratio"><option value="9:16"{' selected' if run['aspect_ratio']=='9:16' else ''}>9:16 · dọc</option>
<option value="16:9"{' selected' if run['aspect_ratio']=='16:9' else ''}>16:9 · ngang</option></select></label><button>Lưu tỷ lệ</button></form>
<section><h2>Tiến độ sản xuất · n8n mở bước</h2><div class="direct-steps">{''.join(step_cards)}</div></section>
{manifest_panel}
<details class="panel direct-tools"><summary>Công cụ dựng phim, tài sản và biên nhận</summary>
<section class="panel"><h2>1 · Ảnh và nhạc đầu vào</h2>
<form class="stack" data-direct-upload data-endpoint="{base}/upload" data-csrf="{h(csrf)}">
<label>Bước<select name="step_key"><option value="characters">Vy · ảnh nhân vật</option><option value="environment">Sơn · ảnh bối cảnh</option><option value="music">Nam · nhạc nền</option></select></label>
<label>File ảnh PNG/JPEG hoặc nhạc MP3/WAV<input type="file" name="asset" accept="image/png,image/jpeg,audio/mpeg,audio/wav" required></label>
<button>Tải file đã duyệt lên</button><output aria-live="polite"></output></form></section>
<section class="panel"><h2>2 · Dựng shot bằng code</h2>
<p>Shot này là preview FFmpeg từ ảnh tĩnh, không được gắn nhãn là video AI tạo.</p>
<form class="stack" method="post" action="{base}/shots">{csrf_input(csrf)}
{shot_selector}
<label>Ảnh nguồn<select name="image_id" required>{options}</select></label>
<label>Thời lượng (giây)<input name="seconds" type="number" min="1" max="60" value="5" required></label>
<label>Chuyển động<select name="motion"><option value="slow_zoom">Zoom chậm</option><option value="still">Ảnh tĩnh</option></select></label>
<button>Dựng shot</button></form></section>
<section class="panel"><h2>Tạo clip bằng model video</h2><p>{video_rate}. Veo adapter hiện dùng shot 8 giây; Seedance tối đa 30 giây. Mỗi lệnh tạo là một lượt tính phí riêng.</p>
<form class="stack" method="post" action="{base}/video">{csrf_input(csrf)}
{shot_selector}
<label>Prompt shot<textarea name="prompt" maxlength="12000" rows="5" required></textarea></label>
<label>Thời lượng (giây)<input name="seconds" type="number" min="1" max="30" value="8" required></label>
<label>Ảnh đầu khung tùy chọn<select name="image_id"><option value="">Không dùng ảnh</option>{options}</select></label>
<label><input type="checkbox" name="confirm_cost" value="1" required> Tôi đồng ý gửi lượt có phí trong trần API đã đặt</label>
<button>Gửi tạo clip một lần</button></form></section>
<section class="panel"><h2>Nhạc nền Lyria theo phân đoạn</h2><p>{music_rate}. Nhạc tạo ra chờ chọn để ghép vào shot.</p>
<form class="stack" method="post" action="{base}/music">{csrf_input(csrf)}
{shot_selector}
<label>Mô tả nhạc cụ cho phân đoạn<textarea name="prompt" maxlength="12000" rows="3" required></textarea></label>
<label><input type="checkbox" name="confirm_cost" value="1" required> Tôi đồng ý gửi lượt nhạc có phí trong trần API đã đặt</label>
<button>Tạo nhạc nền</button></form></section>
<section class="panel"><h2>Whisper local và phụ đề</h2><p>Worker Whisper chạy riêng với giới hạn CPU/RAM. Chọn caption kịch bản nếu shot không có tiếng nói; bản nháp luôn chờ bạn sửa và duyệt.</p>
<form class="stack" method="post" action="{base}/transcriptions">{csrf_input(csrf)}
<label>Shot MP4<select name="take_id" required>{take_options}</select></label>
<label>Lời thoại đã duyệt, mỗi dòng một câu<textarea name="script" rows="5"></textarea></label>
<label><input type="checkbox" name="caption_mode" value="1"> Shot không có lời nói; tạo caption từ kịch bản</label>
<button>Đưa vào hàng đợi Whisper</button></form><ul>{''.join(review_rows) or '<li>Chưa có phụ đề.</li>'}</ul></section>
<section class="panel"><h2>3 · Ghép phim</h2>
<form class="stack" method="post" action="{base}/master">{csrf_input(csrf)}
<label>Shot ID theo thứ tự, cách nhau dấu phẩy<textarea name="shots" rows="3" required placeholder="{h(shot_hint)}">{h(shot_hint)}</textarea></label>
<label>Cue nhạc ID theo từng shot, cách nhau dấu phẩy; để trống nếu chưa có nhạc<textarea name="music" rows="2" placeholder="{h(music_hint)}"></textarea></label>
<label>Phụ đề SRT đã duyệt<select name="subtitle_id"><option value="">Không mux phụ đề</option>{subtitle_options}</select></label>
<label>Hoặc SRT đã duyệt theo từng shot, ID cách nhau dấu phẩy theo đúng thứ tự shot<textarea name="subtitles" rows="2" placeholder="{h(subtitle_hint)}"></textarea></label>
<button>Ghép master và chờ duyệt</button></form></section>
<section class="panel"><h2>Asset trong run</h2><ul>{files or '<li>Chưa có asset.</li>'}</ul></section>
<section class="panel"><h2>Biên nhận model</h2><ul>{receipts or '<li>Chưa có lượt model.</li>'}</ul></section>
<script src="/static/direct-film.js" defer></script></details></div>''',
        workspace_nav(user,companies,csrf,company["id"]),live=True)
