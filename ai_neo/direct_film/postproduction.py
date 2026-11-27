"""Deterministic FFmpeg preview/master and local Whisper subtitle alignment."""

import hashlib
import json
import os
import subprocess
import tempfile
from difflib import SequenceMatcher
from functools import lru_cache
from pathlib import Path


def _run(command, timeout=1800):
    try:
        return subprocess.run(command, check=True, capture_output=True, text=True, timeout=timeout)
    except FileNotFoundError as error:
        raise RuntimeError("Worker hậu kỳ cần FFmpeg/ffprobe trong container.") from error
    except subprocess.CalledProcessError as error:
        raise ValueError((error.stderr or "FFmpeg xử lý media thất bại.")[-1000:]) from error


def probe(path):
    path = Path(path)
    if not path.is_file():
        raise ValueError("Không tìm thấy file media đã duyệt.")
    result = _run(["ffprobe","-v","error","-show_entries","format=duration:stream=codec_type",
                   "-of","json",str(path)],30)
    info = json.loads(result.stdout)
    duration = float(info.get("format",{}).get("duration") or 0)
    if not 0.1 <= duration <= 36000:
        raise ValueError("Thời lượng media chưa hợp lệ.")
    return duration, {item["codec_type"] for item in info.get("streams",[]) if "codec_type" in item}


def video_size(aspect_ratio):
    if aspect_ratio not in ("9:16","16:9"):
        raise ValueError("Tỷ lệ phim cần là 9:16 hoặc 16:9.")
    return (720,1280) if aspect_ratio == "9:16" else (1280,720)


def render_code_shot(image, output, seconds=5, *, motion="slow_zoom", aspect_ratio="16:9"):
    """Make a clearly labelled code-rendered shot from an approved still image."""
    image, output = Path(image), Path(output)
    if not image.is_file() or image.suffix.lower() not in (".png",".jpg",".jpeg"):
        raise ValueError("Cần ảnh PNG/JPEG thật đã duyệt để dựng shot bằng code.")
    seconds = float(seconds)
    if not 1 <= seconds <= 60 or motion not in ("still","slow_zoom"):
        raise ValueError("Thời lượng hoặc chuyển động shot chưa hợp lệ.")
    width,height = video_size(aspect_ratio)
    output.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
    frames = round(seconds*24)
    motion_filter = (f"scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height},"
                     f"zoompan=z='min(zoom+0.0005,1.12)':d={frames}:s={width}x{height}:fps=24"
                     if motion == "slow_zoom" else
                     f"scale={width}:{height}:force_original_aspect_ratio=decrease,"
                     f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,fps=24")
    temporary = output.with_name(output.stem+".part"+output.suffix)
    try:
        _run(["ffmpeg","-hide_banner","-loglevel","error","-y","-loop","1","-framerate","24",
              "-i",str(image),"-f","lavfi","-i","anullsrc=channel_layout=stereo:sample_rate=48000",
              "-vf",motion_filter+",format=yuv420p","-t",str(seconds),"-map","0:v:0","-map","1:a:0",
              "-c:v","libx264","-preset","veryfast","-crf","23","-c:a","aac","-b:a","128k",
              "-movflags","+faststart",str(temporary)])
        duration, streams = probe(temporary)
        if abs(duration-seconds) > 0.3 or "video" not in streams:
            raise ValueError("Shot code dựng ra sai thời lượng hoặc thiếu hình.")
        temporary.replace(output)
    finally:
        temporary.unlink(missing_ok=True)
    return {"path":str(output),"duration":duration,"preview_only":True,
            "sha256":_file_sha256(output)}


def _file_sha256(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


@lru_cache(maxsize=1)
def _whisper_model(name):
    try:
        import whisper
    except ImportError as error:
        raise RuntimeError("Whisper local chưa được cài trong worker hậu kỳ.") from error
    return whisper.load_model(name,download_root=os.environ.get("WHISPER_CACHE_DIR","/data/whisper-models"))


def transcribe_local(video, *, model="base", language=None):
    """Only audio actually heard is transcribed; no synthetic dialogue is invented."""
    duration, streams = probe(video)
    if "audio" not in streams:
        return [], duration
    with tempfile.TemporaryDirectory(prefix="neo-whisper-") as folder:
        wav = Path(folder)/"speech.wav"
        _run(["ffmpeg","-hide_banner","-loglevel","error","-y","-i",str(video),
              "-vn","-ac","1","-ar","16000",str(wav)],300)
        result = _whisper_model(model).transcribe(str(wav),language=language,verbose=False)
    segments = []
    for item in result.get("segments") or []:
        text = str(item.get("text") or "").strip()
        start, end = float(item.get("start",0)), float(item.get("end",0))
        if text and 0 <= start < end <= duration+1:
            segments.append({"start":start,"end":min(end,duration),"heard":text})
    return segments,duration


def _stamp(seconds):
    milliseconds = max(0,round(seconds*1000))
    hours, rem = divmod(milliseconds,3600000)
    minutes, rem = divmod(rem,60000)
    whole, ms = divmod(rem,1000)
    return f"{hours:02}:{minutes:02}:{whole:02},{ms:03}"


def combine_shot_subtitles(paths, durations):
    """Shift one reviewed SRT per shot onto the concatenated master timeline."""
    if len(paths) != len(durations):
        raise ValueError("Mỗi shot cần đúng một phụ đề SRT khi ghép theo phân đoạn.")
    import re
    stamp = re.compile(r"^(\d{2}):(\d{2}):(\d{2}),(\d{3}) --> "
                       r"(\d{2}):(\d{2}):(\d{2}),(\d{3})$")
    def seconds(parts):
        h,m,s,ms = map(int,parts)
        return h*3600+m*60+s+ms/1000
    cues,offset = [],0.0
    for path,duration in zip(paths,durations):
        value = Path(path).read_text(encoding="utf-8-sig").replace("\r\n","\n")
        for block in re.split(r"\n\s*\n",value.strip()):
            lines = block.splitlines()
            index = 1 if lines and lines[0].strip().isdigit() else 0
            match = stamp.fullmatch(lines[index].strip()) if index < len(lines) else None
            if not match or not lines[index+1:]:
                raise ValueError("Phụ đề SRT theo shot chưa đúng định dạng.")
            start,end = seconds(match.groups()[:4]),seconds(match.groups()[4:])
            if start < 0 or end <= start or end > duration+0.5:
                raise ValueError("Mốc phụ đề vượt thời lượng shot.")
            cues.append((start+offset,end+offset,"\n".join(lines[index+1:])))
        offset += duration
    return "\n\n".join(f"{number}\n{_stamp(start)} --> {_stamp(end)}\n{text}"
                      for number,(start,end,text) in enumerate(cues,1)) + "\n"


def align_script(segments, script_lines, *, script_caption=False, duration=None):
    """Replace close transcriptions with approved dialogue; flag unmatched speech."""
    lines = [str(line).strip() for line in script_lines if str(line).strip()]
    if not segments and script_caption:
        if not duration or not lines:
            raise ValueError("Caption từ kịch bản cần thời lượng và lời đã duyệt.")
        width = duration/len(lines)
        segments = [{"start":i*width,"end":min(duration,(i+1)*width),"heard":""}
                    for i in range(len(lines))]
    used, cues, flags = set(), [], []
    for item in segments:
        heard = str(item.get("heard") or "").strip()
        if not heard and not script_caption:
            continue
        options = [(SequenceMatcher(None,heard.casefold(),line.casefold()).ratio(),i,line)
                   for i,line in enumerate(lines) if i not in used]
        score,index,chosen = max(options,default=(0,-1,""))
        if script_caption and not heard:
            index = len(cues)
            chosen = lines[index] if index < len(lines) else ""
            source = "script_caption"
        elif score >= .72:
            source = "whisper_script_aligned"
        else:
            chosen = heard
            source = "whisper_unmatched"
            flags.append({"heard":heard,"start":item["start"],"best_match":score})
        if index >= 0:
            used.add(index)
        if chosen:
            cues.append({"start":float(item["start"]),"end":float(item["end"]),
                         "text":chosen,"source":source})
    srt = "\n".join(f"{i}\n{_stamp(cue['start'])} --> {_stamp(cue['end'])}\n{cue['text']}\n"
                    for i,cue in enumerate(cues,1))
    return srt,cues,flags


def cues_to_vtt(cues):
    lines = ["WEBVTT",""]
    for cue in cues:
        start = _stamp(cue["start"]).replace(",",".")
        end = _stamp(cue["end"]).replace(",",".")
        lines.extend([f"{start} --> {end}",cue["text"],""])
    return "\n".join(lines)


def render_master(clips, output, *, subtitle_srt=None, music=None, aspect_ratio="16:9"):
    """Normalize and concatenate real or code-rendered shots; mix each music cue."""
    if not clips or len(clips)>200 or music and len(music)!=len(clips):
        raise ValueError("Timeline hoặc số cue nhạc chưa hợp lệ.")
    width,height = video_size(aspect_ratio)
    output = Path(output)
    output.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
    with tempfile.TemporaryDirectory(prefix="neo-master-",dir=output.parent) as folder:
        folder = Path(folder)
        normalized = []
        total = 0.0
        for index, clip in enumerate(clips):
            duration, streams = probe(clip)
            if "video" not in streams:
                raise ValueError("Shot thiếu track hình.")
            total += duration
            target = folder/f"{index:04}.mp4"
            command = ["ffmpeg","-hide_banner","-loglevel","error","-y","-i",str(clip)]
            if "audio" not in streams:
                command += ["-f","lavfi","-i","anullsrc=channel_layout=stereo:sample_rate=48000"]
                voice = "1:a:0"
            else:
                voice = "0:a:0"
            cue = music[index] if music else None
            if cue:
                _, cue_streams = probe(cue)
                if "audio" not in cue_streams:
                    raise ValueError("Cue nhạc thiếu track âm thanh.")
                cue_index = 2 if voice == "1:a:0" else 1
                command += ["-stream_loop","-1","-i",str(cue)]
                command += ["-filter_complex",
                    f"[{voice}]aresample=48000,aformat=channel_layouts=stereo,asplit=2[voice][key];"
                    f"[{cue_index}:a:0]aresample=48000,volume=0.22[music];"
                    "[music][key]sidechaincompress=threshold=0.02:ratio=8[duck];"
                    "[voice][duck]amix=inputs=2:duration=first:normalize=0[a]",
                    "-map","0:v:0","-map","[a]"]
            else:
                command += ["-map","0:v:0","-map",voice]
            command += ["-vf",f"scale={width}:{height}:force_original_aspect_ratio=decrease,"
                        f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,fps=24,format=yuv420p",
                        "-t",str(duration),"-c:v","libx264","-preset","veryfast","-crf","23",
                        "-c:a","aac","-ar","48000","-ac","2","-movflags","+faststart",str(target)]
            _run(command)
            normalized.append(target)
        concat = folder/"clips.txt"
        concat.write_text("".join("file '"+str(p).replace("'","'\\''")+"'\n" for p in normalized),encoding="utf-8")
        joined = folder/"joined.mp4"
        _run(["ffmpeg","-hide_banner","-loglevel","error","-y","-f","concat","-safe","0",
              "-i",str(concat),"-c","copy",str(joined)])
        if subtitle_srt:
            subs = Path(subtitle_srt)
            if not subs.is_file():
                raise ValueError("Không tìm thấy phụ đề đã duyệt.")
            _run(["ffmpeg","-hide_banner","-loglevel","error","-y","-i",str(joined),"-i",str(subs),
                  "-map","0:v:0","-map","0:a:0","-map","1:s:0","-c:v","copy","-c:a","copy",
                  "-c:s","mov_text","-movflags","+faststart",str(output)])
        else:
            joined.replace(output)
    duration, streams = probe(output)
    if "video" not in streams or "audio" not in streams or abs(duration-total)>max(.5,len(clips)*.1):
        raise ValueError("Master sai thời lượng hoặc thiếu track.")
    return {"path":str(output),"duration":duration,"sha256":_file_sha256(output)}
