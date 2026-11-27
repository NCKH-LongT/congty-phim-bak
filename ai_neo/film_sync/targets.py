"""Explicit, revision-scoped media destinations selected from the linked project."""

import json
import re
from dataclasses import dataclass
from ai_neo import film_mcp
from ai_neo.errors import NotFound
from .protocol import FilmWait, accepts_fields, object_result, project_result


TARGET_NODES = {'characters': 'Nhân vật cho Vy', 'takes': 'Shot video cho Hải', 'master': 'Timeline cho Quân'}


def project_reader(store, owner, company):
    tools = {t['name']: t for t in film_mcp.list_tools(store, owner, company)}
    def read(name, args):
        if not accepts_fields(tools.get(name), args):
            raise ValueError(f'Film Studio cần triển khai công cụ {name} để đọc lựa chọn cho kế hoạch.')
        return film_mcp.result_data(film_mcp.call_tool(store, owner, company, name, args))
    return read


@dataclass
class TargetSelection:
    choices: list
    missing: str = ''


def target_selection(read, project_id, node):
    """Distinguish missing production inputs from a failed connection."""
    args = dict(projectId=project_id)
    if node == 'characters':
        catalog = object_result(read('film_get_image_prompt_catalog', args))
        if catalog.get('configured') is False:
            return TargetSelection([], 'Dự án đã liên kết, nhưng chưa thiết lập danh mục prompt ảnh trên Film Studio.')
        choices = [(item['code'], item['code'] + ' · ' + str(item.get('name') or 'Nhân vật'))
                for item in catalog.get('entries', []) if re.fullmatch(r'C\d{2}', item.get('code', ''))]
        return TargetSelection(choices, '' if choices else
            'Danh mục prompt ảnh chưa có nhân vật mã C01, C02… để Vy tạo ảnh.')
    if node == 'master':
        data = project_result(read('film_list_timeline_versions', args), project_id)
        choices = [(item['id'], 'Timeline v' + str(item['versionNo']) + ' · Đã duyệt')
                for item in data.get('versions', []) if item.get('status') == 'APPROVED']
        return TargetSelection(choices, '' if choices else
            'Dự án chưa có timeline đã duyệt để Quân xuất phim.')
    project = object_result(read('film_get_project', args))
    if project.get('id', project.get('projectId')) != project_id:
        raise ValueError('Không đọc được đúng dự án Film Studio của kế hoạch.')
    choices = []
    for ep in project.get('episodes', []):
        work = project_result(read('film_get_episode_work', dict(args, episodeId=ep['id'])), project_id)
        for scene in work.get('scenes', []):
            for shot in scene.get('shots', []):
                choices.append((shot['id'], f"Tập {ep['number']} · {scene.get('title') or scene.get('stableId')} · {shot.get('stableId') or shot['id']}"))
    return TargetSelection(choices, '' if choices else
        'Dự án chưa có shot trong các tập phim để Hải tạo video.')


def target_options(read, project_id, node):
    return target_selection(read, project_id, node).choices


def _scope_matches(scope, value, prefix=''):
    scope, value = str(scope or '').strip().casefold(), str(value or '').strip().casefold()
    if not scope:
        return True
    if scope == value:
        return True
    pattern = rf'(?:{prefix}[_\- ]*)?0*(\d+)' if prefix else r'0*(\d+)'
    left, right = re.fullmatch(pattern, scope), re.fullmatch(pattern, value)
    return bool(left and right and int(left.group(1)) == int(right.group(1)))


def automatic_target(read, project_id, node, packet):
    """Resolve a unique target from the linked project and the approved plan scope."""
    args = {'projectId': project_id}
    if node == 'takes':
        project = object_result(read('film_get_project', args))
        if project.get('id', project.get('projectId')) != project_id:
            raise ValueError('Không đọc được đúng dự án Film Studio của kế hoạch.')
        matches = []
        for ep in project.get('episodes', []):
            if not _scope_matches(packet.get('episode'), ep.get('number')):
                continue
            work = project_result(read('film_get_episode_work', dict(args, episodeId=ep['id'])), project_id)
            for scene in work.get('scenes', []):
                for shot in scene.get('shots', []):
                    if _scope_matches(packet.get('shot'), shot.get('stableId'), '(?:shot|s)'):
                        matches.append((shot['id'], f"Tập {ep['number']} · {shot.get('stableId') or shot['id']}"))
        if len(matches) != 1:
            raise FilmWait('Chưa xác định duy nhất shot trong phạm vi tập/shot của kế hoạch; '
                           f'Film Studio trả {len(matches)} shot phù hợp. Kiểm tra phạm vi trong Liêm Studio.', 'waiting_review')
        shot_id, label = matches[0]
        pack = project_result(read('film_prepare_shot_seedance_mini', dict(args, shotId=shot_id)), project_id)
        if pack.get('shotId') != shot_id:
            raise ValueError('Gói chuẩn bị video không thuộc shot đã xác định.')
        duration = pack.get('durationSec', 5)
        if type(duration) is not int or not 4 <= duration <= 15:
            raise FilmWait('Thời lượng shot chưa phù hợp với Seedance Mini; kiểm tra cấu hình video trong Liêm Studio.', 'waiting_review')
        return dict(shotId=shot_id, label=label, request=video_request({'duration': str(duration)}), paidConfirmed=False)
    if node == 'master':
        data = project_result(read('film_list_timeline_versions', args), project_id)
        versions = [v for v in data.get('versions', []) if v.get('status') == 'APPROVED'
                    and isinstance(v.get('id'), str) and type(v.get('versionNo')) is int]
        if not versions:
            raise FilmWait('Chưa có timeline đã duyệt trong dự án để xuất phim.', 'waiting_review')
        latest = max(v['versionNo'] for v in versions)
        chosen = [v for v in versions if v['versionNo'] == latest]
        if len(chosen) != 1:
            raise FilmWait('Có nhiều timeline đã duyệt cùng phiên bản; cần kiểm tra trong Liêm Studio.', 'waiting_review')
        return {'timelineVersionId': chosen[0]['id']}
    selection = target_selection(read, project_id, node)
    if len(selection.choices) != 1:
        raise FilmWait(selection.missing or 'Có nhiều nhân vật; cần tuyến tạo ảnh cho toàn bộ nhân vật của kế hoạch.', 'waiting_review')
    return {'catalogCode': selection.choices[0][0]}


def persist_automatic_target(store, op, target):
    """Bind the target to the claimed operation before any paid request."""
    with store.connect() as c:
        c.execute('BEGIN IMMEDIATE')
        row = c.execute('''SELECT o.payload,o.request_sent,o.remote_job_id,j.input_revision,p.film_project_id
            FROM studio_film_operations o JOIN workflow_jobs j ON j.id=o.job_id
            JOIN studio_plans p ON p.id=o.plan_id WHERE o.id=? AND o.claim_token=? AND o.status='running' ''',
            (op['id'], op['claim_token'])).fetchone()
        if not row or row['request_sent'] or row['remote_job_id'] or row['input_revision'] != op['revision'] or row['film_project_id'] != op['film_project_id']:
            raise ValueError('Công việc hoặc dự án đã đổi trong khi xác định đích.')
        payload = json.loads(row['payload'])
        if payload['packet'].get('filmTarget'):
            raise ValueError('Đích xử lý đã thay đổi; kiểm tra lại trước khi tiếp tục.')
        c.execute('''INSERT INTO studio_film_targets(job_id,revision,project_id,target_json) VALUES(?,?,?,?)
            ON CONFLICT(job_id,revision) DO NOTHING''',
            (op['job_id'], op['revision'], op['film_project_id'], json.dumps(target, ensure_ascii=False)))
        saved = c.execute('SELECT project_id,target_json FROM studio_film_targets WHERE job_id=? AND revision=?',
                          (op['job_id'], op['revision'])).fetchone()
        if saved['project_id'] != op['film_project_id'] or json.loads(saved['target_json']) != target:
            raise ValueError('Đích xử lý đã được chọn trong lúc kiểm tra; cần đọc lại.')
        payload['packet']['filmTarget'] = target
        c.execute('UPDATE studio_film_operations SET payload=? WHERE id=?', (json.dumps(payload,ensure_ascii=False),op['id']))
        op['payload'] = payload


def video_request(form):
    seconds = int(form.get('duration', 5))
    resolution, ratio = form.get('resolution', '720p'), form.get('ratio', '16:9')
    if not 4 <= seconds <= 30 or resolution not in ('480p', '720p', '1080p', '4k') or ratio not in ('16:9', '9:16', '1:1', '4:3', '3:4', '21:9'):
        raise ValueError('Thời lượng, độ phân giải hoặc tỷ lệ video không hợp lệ.')
    model = (form.get('model') or 'dreamina-seedance-2-0-mini-260615').strip()
    if len(model) > 100 or model and not re.fullmatch(r'[a-zA-Z0-9_.:-]+', model):
        raise ValueError('Mã model video không hợp lệ.')
    if model in ('', 'dreamina-seedance-2-0-mini-260615') and (seconds > 15 or resolution not in ('480p', '720p')):
        raise ValueError('Seedance 2.0 Mini chỉ hỗ trợ 4–15 giây và 480p/720p.')
    request = dict(provider='seedance', options=dict(provider='seedance', durationSec=seconds,
        resolution=resolution, aspectRatio=ratio, generateAudio=form.get('audio') == '1', watermark=False))
    if model:
        request['model'] = model
    return request


class FilmTargetsMixin:
    def film_target_job(self, owner_id, company_id, job_id):
        with self.connect() as c:
            self._owned(c, owner_id, company_id)
            job = c.execute('''SELECT j.*,p.film_project_id,p.film_project_name,p.title AS plan_title FROM workflow_jobs j
                JOIN studio_plans p ON p.id=j.plan_id WHERE j.id=? AND j.company_id=?''', (job_id, company_id)).fetchone()
            if not job or job['node_key'] not in TARGET_NODES:
                raise NotFound
            row = c.execute('SELECT target_json FROM studio_film_targets WHERE job_id=? AND revision=? AND project_id=?',
                (job_id, job['input_revision'], job['film_project_id'])).fetchone()
            return dict(job), json.loads(row[0]) if row else {}

    def save_film_target(self, owner_id, company_id, job_id, revision, target_id, form=None):
        job, _ = self.film_target_job(owner_id, company_id, job_id)
        if not job['film_project_id']:
            raise ValueError('Tạo / liên kết dự án Film Studio trước khi chọn đích.')
        if job['input_revision'] != revision:
            raise ValueError('Phiên bản công việc đã đổi. Tải lại danh sách để chọn đích.')
        read = project_reader(self, owner_id, company_id)
        options = target_options(read, job['film_project_id'], job['node_key'])
        if target_id not in {key for key, _ in options}:
            raise ValueError('Đích không có hoặc chưa được duyệt trong dự án này. Tải lại danh sách từ Film Studio.')
        key = {'characters': 'catalogCode', 'takes': 'shotId', 'master': 'timelineVersionId'}[job['node_key']]
        target = {key: target_id}
        if job['node_key'] == 'takes':
            if (form or {}).get('confirm_paid') != '1':
                raise ValueError('Xác nhận lượt tạo video có phí trước khi lưu shot.')
            target['request'] = video_request(form or {})
            target['paidConfirmed'] = True
        with self.connect() as c:
            c.execute('BEGIN IMMEDIATE')
            self._owned(c, owner_id, company_id)
            current = c.execute('''SELECT j.*,p.film_project_id FROM workflow_jobs j JOIN studio_plans p ON p.id=j.plan_id
                WHERE j.id=? AND j.company_id=?''', (job_id, company_id)).fetchone()
            if not current or current['input_revision'] != revision or current['film_project_id'] != job['film_project_id']:
                raise ValueError('Phiên bản hoặc liên kết dự án đã thay đổi.')
            op = c.execute("SELECT * FROM studio_film_operations WHERE job_id=? AND revision=? AND kind='media'", (job_id, revision)).fetchone()
            if current['status'] in ('running', 'done', 'review', 'rejected', 'archived') or op and (
                    op['status'] not in ('queued', 'waiting_connection', 'waiting_capability', 'waiting_project', 'waiting_review')
                    or op['remote_job_id'] or op['request_sent'] or op['progress_json'] != '{}'):
                raise ValueError('Lượt media đã gửi/đang xử lý. Không đổi đích; kiểm tra lượt cũ hoặc tạo phiên bản công việc mới.')
            c.execute('''INSERT INTO studio_film_targets(job_id,revision,project_id,target_json) VALUES (?,?,?,?)
                ON CONFLICT(job_id,revision) DO UPDATE SET project_id=excluded.project_id,target_json=excluded.target_json''',
                (job_id, revision, job['film_project_id'], json.dumps(target, ensure_ascii=False)))
            if op:
                payload = json.loads(op['payload'])
                payload['packet']['filmTarget'] = target
                c.execute("UPDATE studio_film_operations SET payload=?,status='queued',next_at=0,error_text='' WHERE id=?",
                          (json.dumps(payload, ensure_ascii=False), op['id']))
                c.execute("UPDATE workflow_jobs SET error_text='Đã chọn đích Film Studio; chờ worker kiểm tra đầu vào và ngân sách.' WHERE id=?", (job_id,))
                self._sync_workflow_office(c, job_id)
