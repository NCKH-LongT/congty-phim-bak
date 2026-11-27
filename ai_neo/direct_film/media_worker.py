"""Advance one manager-mode media action per cycle, using the pinned shot manifest."""

import json
import logging
import time

from .vault import WorkflowVault


_last_poll = {}


def _assets(db, run_id, kind):
    return [dict(row) for row in db.execute('''SELECT * FROM artifacts WHERE run_id=? AND kind=?
        ORDER BY rowid''',(run_id,kind))]


def _by_shot(rows):
    result = {}
    for row in rows:
        key = json.loads(row['metadata_json']).get('shot_key')
        if key:
            result.setdefault(key,[]).append(row)
    return result


def _approved(row):
    metadata = json.loads(row['metadata_json'])
    return bool(metadata.get('approved') and not metadata.get('superseded'))


def _advance(store, vault, run_id, key, owner, revision):
    manifest = vault.shot_manifest(run_id)
    if not manifest:
        return False
    with vault.connect() as db:
        step = db.execute('SELECT state,result_json FROM steps WHERE run_id=? AND step_key=?',(run_id,key)).fetchone()
        if not step or step['state'] not in ('queued','review'):
            return False
        requests = [dict(row) for row in db.execute('''SELECT * FROM provider_requests
            WHERE run_id=? AND step_key=? ORDER BY rowid''',(run_id,key))]
        takes = _by_shot(_assets(db,run_id,'takes'))
        music = _by_shot(_assets(db,run_id,'audio'))
        subtitles = _by_shot(_assets(db,run_id,'subtitles'))
        images = [row for row in _assets(db,run_id,'images') if _approved(row)]
        if key=='edit':
            jobs = [dict(row) for row in db.execute('SELECT * FROM transcription_jobs WHERE run_id=?',(run_id,))]
            episode = db.execute("SELECT result_json FROM steps WHERE run_id=? AND step_key='episode'",(run_id,)).fetchone()
        else:
            jobs,episode = [],None
    keys = [item['shot_key'] for item in manifest]
    if key in ('takes','edit','music'):
        recorded = json.loads(step['result_json'])
        recorded_ids = set(recorded.get('artifact_ids') or [recorded.get('artifact_id')])
        candidates = ({'takes':takes,'edit':subtitles,'music':music}[key])
        for shot in keys:
            for asset in candidates.get(shot,[]):
                if key=='edit' and (asset['mime']!='application/x-subrip' or not _approved(asset)):
                    continue
                if asset['id'] not in recorded_ids:
                    vault.review_step(run_id,key,{'artifact_id':asset['id'],'source':'saved_asset'})
                    return True
    if key=='takes':
        for request in requests:
            if request['state'] in ('queued','running','succeeded') and request['provider_job_id']:
                if request['state']=='succeeded' and json.loads(request['receipt_json'] or '{}').get('artifact_id') in recorded_ids:
                    continue
                if request['state']!='succeeded' and time.monotonic()-_last_poll.get(request['id'],0)<15:
                    continue
                _last_poll[request['id']] = time.monotonic()
                store.poll_direct_video(owner,vault.company_id,revision,run_id,request['id'])
                return True
        for shot in manifest:
            shot_key = shot['shot_key']
            if len(takes.get(shot_key,[]))==1:
                continue
            if takes.get(shot_key) or any(json.loads(r['request_json']).get('shot_key')==shot_key
                for r in requests):
                return False  # Existing result or ambiguous attempt needs reconciliation.
            try:
                profile = store._direct_profile(owner,vault.company_id,'takes')
            except ValueError:
                return False
            if profile['provider']=='code':
                if not images:
                    return False
                store.render_direct_code_shot(owner,vault.company_id,revision,run_id,images[0]['id'],
                    shot['seconds'],'slow_zoom',shot_key)
            else:
                store.submit_direct_video(owner,vault.company_id,revision,run_id,shot['prompt'],
                    shot['seconds'],shot_key=shot_key)
            return True
    elif key=='edit':
        if any(len(takes.get(shot,[]))!=1 or not _approved(takes[shot][0]) for shot in keys):
            return False
        script = ''
        if episode:
            script = str(json.loads(episode['result_json']).get('text') or '')
        lines = [line.strip()[:240] for line in script.splitlines() if line.strip()][:60]
        for shot in keys:
            take = takes[shot][0]
            if len(subtitles.get(shot,[]))==1 and _approved(subtitles[shot][0]):
                continue
            if any(job['take_id']==take['id'] for job in jobs):
                return False  # A failed/flagged Whisper run needs owner intervention.
            preview = bool(json.loads(take['metadata_json']).get('preview_only'))
            if preview and not lines:
                return False
            store.request_direct_transcription(owner,vault.company_id,revision,run_id,take['id'],
                lines,caption_mode=preview)
            return True
    elif key=='music':
        for shot in manifest:
            shot_key = shot['shot_key']
            if len(music.get(shot_key,[]))==1:
                continue
            if music.get(shot_key) or any(json.loads(r['request_json']).get('shot_key')==shot_key
                for r in requests):
                return False
            try:
                store._direct_profile(owner,vault.company_id,'music')
            except ValueError:
                return False
            store.create_direct_music(owner,vault.company_id,revision,run_id,
                'Nhạc nền nguyên gốc, không lời. Cảnh: '+shot['prompt'][:900],shot_key)
            return True
    elif key=='master' and step['state']=='queued':
        if any(len(takes.get(shot,[]))!=1 or not _approved(takes[shot][0]) or
               len(music.get(shot,[]))!=1 or not _approved(music[shot][0]) or
               len(subtitles.get(shot,[]))!=1 or not _approved(subtitles[shot][0]) for shot in keys):
            return False
        store.render_direct_master(owner,vault.company_id,revision,run_id,
            [takes[shot][0]['id'] for shot in keys],
            music_ids=[music[shot][0]['id'] for shot in keys],
            subtitle_ids=[subtitles[shot][0]['id'] for shot in keys])
        return True
    return False


def run_once(store):
    with store.connect() as db:
        locations = [dict(row) for row in db.execute('''SELECT v.company_id,v.revision_id,c.owner_id
            FROM workflow_vaults v JOIN companies c ON c.id=v.company_id
            ORDER BY v.created_at''')]
    for item in locations:
        vault = WorkflowVault(store.path.parent,item['company_id'],item['revision_id'])
        if not vault.db_path.is_file():
            continue
        vault.upgrade()
        with vault.connect() as db:
            jobs = [dict(row) for row in db.execute('''SELECT s.run_id,s.step_key
                FROM steps s JOIN runs r ON r.id=s.run_id
                WHERE r.review_mode='manager' AND r.state<>'done'
                AND s.step_key IN ('takes','edit','music','master')
                AND s.state IN ('queued','review') ORDER BY s.rowid''')]
        for job in jobs:
            try:
                if _advance(store,vault,job['run_id'],job['step_key'],item['owner_id'],item['revision_id']):
                    return True
            except Exception as error:
                logging.getLogger(__name__).exception('Automatic media %s/%s failed',job['run_id'],job['step_key'])
                with vault.connect() as db:
                    db.execute('''UPDATE steps SET error=?,updated_at=CURRENT_TIMESTAMP
                        WHERE run_id=? AND step_key=?''',(str(error)[:500],job['run_id'],job['step_key']))
                return True
    return False
