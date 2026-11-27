"""One local Whisper job at a time, isolated from provider and n8n workers."""

import argparse
import json
import logging
import os
import time

from ai_neo.store import Store
from .postproduction import align_script, cues_to_vtt, probe, transcribe_local
from .vault import WorkflowVault


def run_once(store):
    with store.connect() as db:
        revisions = [dict(row) for row in db.execute('SELECT company_id,revision_id FROM workflow_vaults ORDER BY created_at')]
    for item in revisions:
        vault = WorkflowVault(store.path.parent,item["company_id"],item["revision_id"])
        if not vault.db_path.is_file():
            continue
        vault.upgrade()
        with vault.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            job = db.execute("SELECT * FROM transcription_jobs WHERE state='queued' ORDER BY rowid LIMIT 1").fetchone()
            if not job:
                continue
            job = dict(job)
            db.execute("UPDATE transcription_jobs SET state='running',updated_at=CURRENT_TIMESTAMP WHERE id=?",
                       (job["id"],))
        try:
            take_row, take = vault.artifact(job["run_id"],job["take_id"])
            shot_key = json.loads(take_row['metadata_json']).get('shot_key','')
            script = json.loads(job["script_json"])
            if job["caption_mode"]:
                duration, _ = probe(take)
                segments = []
            else:
                segments, duration = transcribe_local(take,model=os.environ.get("WHISPER_MODEL","tiny"),
                                                       language=os.environ.get("WHISPER_LANGUAGE") or None)
            srt, cues, flags = align_script(segments,script,script_caption=bool(job["caption_mode"]),duration=duration)
            if not cues:
                raise ValueError("Whisper không nghe được lời; chọn caption kịch bản nếu clip không có thoại.")
            srt_id, _ = vault.save_artifact(job["run_id"],"edit","subtitles",srt.encode(),"srt",
                "application/x-subrip",metadata={"source":"script_caption" if job["caption_mode"] else "whisper_local",
                    "approved":False,"transcription_job":job["id"],"flags":flags,"shot_key":shot_key})
            vault.save_artifact(job["run_id"],"edit","subtitles",cues_to_vtt(cues).encode(),"vtt",
                "text/vtt",metadata={"source":"whisper_local","approved":False,"transcription_job":job["id"]})
            with vault.connect() as db:
                mode = db.execute('SELECT review_mode FROM runs WHERE id=?',(job['run_id'],)).fetchone()[0]
                auto_approved = mode == 'manager' and not flags
                db.execute("""UPDATE transcription_jobs SET state=?,srt_artifact_id=?,error=?,
                    updated_at=CURRENT_TIMESTAMP WHERE id=?""",
                    ('approved' if auto_approved else 'review',srt_id,
                     f"{len(flags)} đoạn cần đối chiếu với kịch bản" if flags else "",job["id"]))
                if auto_approved:
                    db.execute("UPDATE artifacts SET metadata_json=? WHERE id=?",
                               (json.dumps({'source':'whisper_local','approved':True,
                                            'transcription_job':job['id'],'review':'aligned_no_flags',
                                            'shot_key':shot_key}),srt_id))
            if auto_approved:
                vault.review_step(job['run_id'],'edit',{'artifact_id':srt_id,'source':'whisper_local'})
        except Exception as error:
            logging.getLogger(__name__).exception("Whisper job %s failed",job["id"])
            with vault.connect() as db:
                db.execute("""UPDATE transcription_jobs SET state='failed',error=?,updated_at=CURRENT_TIMESTAMP
                    WHERE id=?""",(str(error)[:500],job["id"]))
        return True
    return False


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--db",default="/data/ai-neo.sqlite3")
    args = parser.parse_args()
    store = Store(args.db)
    while True:
        try:
            if not run_once(store):
                time.sleep(15)
        except Exception:
            logging.getLogger(__name__).exception("Whisper worker cycle failed")
            time.sleep(15)


if __name__ == "__main__":
    main()
