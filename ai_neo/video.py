"""Build a reviewable MP4 from locally generated AI reference images."""

import subprocess
import hashlib
import json
import re


def render_take(store, take):
    owner = None
    with store.connect() as connection:
        row = connection.execute("SELECT owner_id FROM companies WHERE id=?", (take["company_id"],)).fetchone()
        if row:
            owner = row["owner_id"]
    if not owner:
        raise ValueError("Công ty không tồn tại.")
    manifest = take.get("image_manifest", "")
    if manifest:
        images = []
        for entry in json.loads(manifest):
            name = entry.get("name", "")
            if not re.fullmatch(r"[a-f0-9-]+_[a-f0-9-]+\.(?:png|jpg)", name):
                raise ValueError("Manifest ảnh chưa hợp lệ.")
            path = store.path.parent / "artifacts" / take["company_id"] / name
            if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != entry.get("sha256"):
                raise ValueError("Ảnh đầu vào đã thay đổi hoặc không còn tồn tại.")
            images.append(path)
    else:
        images = store.video_images(owner, take["company_id"], take["job_id"])
    if not images:
        raise ValueError("Không còn ảnh AI cục bộ để dựng video.")
    images = images[-12:]
    folder = store.path.parent / "videos" / take["company_id"]
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    target = folder / f"{take['id']}.mp4"
    temporary = folder / f"{take['id']}.part.mp4"
    command = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y"]
    for path in images:
        command.extend(["-loop", "1", "-framerate", "24", "-t", "3", "-i", str(path)])
    filters = []
    for index in range(len(images)):
        filters.append(f"[{index}:v]scale=1280:720:force_original_aspect_ratio=decrease,"
                       f"pad=1280:720:(ow-iw)/2:(oh-ih)/2,setsar=1,format=yuv420p[v{index}]")
    filters.append("".join(f"[v{i}]" for i in range(len(images))) + f"concat=n={len(images)}:v=1:a=0[out]")
    command.extend(["-filter_complex", ";".join(filters), "-map", "[out]", "-c:v", "libx264",
                    "-preset", "veryfast", "-crf", "25", "-movflags", "+faststart", str(temporary)])
    try:
        subprocess.run(command, check=True, capture_output=True, timeout=300)
        temporary.replace(target)
    finally:
        temporary.unlink(missing_ok=True)
    return target.name


def _srt_time(seconds):
    milliseconds = max(0, round(seconds * 1000))
    hours, remainder = divmod(milliseconds, 3_600_000)
    minutes, remainder = divmod(remainder, 60_000)
    whole, fraction = divmod(remainder, 1000)
    return f"{hours:02d}:{minutes:02d}:{whole:02d},{fraction:03d}"


def _srt_cues(value, duration):
    """Read one shot's SRT as offsets within that shot's take."""
    if not isinstance(value, str) or len(value) > 500000:
        raise ValueError("SRT của shot không hợp lệ")
    def seconds(stamp):
        hours, minutes, rest = stamp.split(":")
        whole, millis = rest.split(",")
        return int(hours) * 3600 + int(minutes) * 60 + int(whole) + int(millis) / 1000
    stamp = r"(\d{2,}:\d{2}:\d{2},\d{3})"
    cues = []
    for block in re.split(r"\n\s*\n", value.replace("\r\n", "\n").strip()):
        if not block:
            continue
        lines = block.splitlines()
        if lines[0].strip().isdigit():
            lines = lines[1:]
        if len(lines) < 2:
            raise ValueError("SRT của shot thiếu thời gian hoặc lời thoại")
        match = re.fullmatch(stamp + r"\s*-->\s*" + stamp, lines[0].strip())
        if not match:
            raise ValueError("Thời gian trong SRT của shot không hợp lệ")
        start, end = seconds(match[1]), seconds(match[2])
        if start < 0 or end <= start or start >= duration:
            continue
        text = " ".join(" ".join(lines[1:]).split())[:300]
        if text:
            cues.append((start, min(end, duration), text))
    return cues


def _file_sha256(path):
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def render_timeline(store, export):
    """Render a stable episode snapshot from approved local takes and emit review files."""
    manifest = json.loads(export["manifest_json"])
    clips = manifest.get("clips", [])
    if manifest.get("schemaVersion") != 1 or not isinstance(clips, list) or not clips or len(clips) > 200:
        raise ValueError("Timeline chưa hợp lệ")
    inputs, durations = [], []
    for clip in clips:
        if clip.get("file_name") != f"{clip.get('take_id')}.mp4" or not re.fullmatch(r"[a-f0-9-]{36}\.mp4", clip["file_name"]):
            raise ValueError("Tên take trong timeline chưa hợp lệ")
        path = store.path.parent / "videos" / export["company_id"] / clip["file_name"]
        if not path.is_file() or _file_sha256(path) != clip.get("sha256"):
            raise ValueError("Take của timeline đã thay đổi hoặc bị xóa")
        probe = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "json", str(path)],
                               check=True, capture_output=True, text=True, timeout=30)
        duration = float(json.loads(probe.stdout)["format"]["duration"])
        if not .1 <= duration <= 3600:
            raise ValueError("Thời lượng take chưa hợp lệ")
        inputs.append(path)
        durations.append(duration)
    folder = store.path.parent / "exports" / export["company_id"]
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    target = folder / f"{export['id']}.mp4"
    temporary = folder / f"{export['id']}.part.mp4"
    srt = folder / f"{export['id']}.srt"
    cues = folder / f"{export['id']}.txt"
    command = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y"]
    for path in inputs:
        command.extend(["-i", str(path)])
    command.extend(["-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=48000"])
    filters = [f"[{index}:v]scale=1280:720:force_original_aspect_ratio=decrease,"
               f"pad=1280:720:(ow-iw)/2:(oh-ih)/2,setsar=1,fps=24,format=yuv420p[v{index}]"
               for index in range(len(inputs))]
    filters.append("".join(f"[v{i}]" for i in range(len(inputs))) + f"concat=n={len(inputs)}:v=1:a=0[out]")
    command.extend(["-filter_complex", ";".join(filters), "-map", "[out]", "-map", f"{len(inputs)}:a",
                    "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-c:a", "aac", "-b:a", "128k",
                    "-t", str(sum(durations)), "-movflags", "+faststart", str(temporary)])
    subtitle_lines, cue_lines = [], []
    subtitle_index = 0
    cursor = 0.0
    for index, (clip, duration) in enumerate(zip(clips, durations), 1):
        source_srt = clip.get("subtitle_srt", "")
        timed_cues = _srt_cues(source_srt, duration) if source_srt else []
        if timed_cues:
            for start, end, subtitle in timed_cues:
                subtitle_index += 1
                subtitle_lines.extend([str(subtitle_index),
                                       f"{_srt_time(cursor + start)} --> {_srt_time(cursor + end)}", subtitle, ""])
        else:
            subtitle = " ".join(str(clip.get("subtitle", "")).split())[:300]
            if subtitle:
                subtitle_index += 1
                subtitle_lines.extend([str(subtitle_index),
                                       f"{_srt_time(cursor)} --> {_srt_time(cursor + duration)}", subtitle, ""])
        cue_lines.append(f"Shot {index} · {_srt_time(cursor)}–{_srt_time(cursor + duration)}")
        cue_lines.append("Nhạc: " + str(clip.get("music_cue", ""))[:2000])
        cue_lines.append("Hiệu ứng: " + str(clip.get("sfx_cue", ""))[:2000])
        cursor += duration
    try:
        subprocess.run(command, check=True, capture_output=True, timeout=1800)
        temporary.replace(target)
        srt.write_text("\n".join(subtitle_lines), encoding="utf-8")
        cues.write_text("\n".join(cue_lines) + "\n", encoding="utf-8")
    finally:
        temporary.unlink(missing_ok=True)
    return target.name, srt.name, cues.name, sum(durations)
