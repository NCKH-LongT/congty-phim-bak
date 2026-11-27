"""Direct provider requests. Create is sent once; uncertain attempts require reconciliation."""

import base64
import json
import os
import socket
import ipaddress
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener


class ProviderRejected(ValueError):
    def __init__(self, status, message):
        self.status = status
        super().__init__(f"Provider HTTP {status}: {message[:500]}")


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, msg, headers, newurl):
        return None


def request_json(url, payload, headers, *, timeout=60, max_bytes=8_000_000):
    if urlsplit(url).scheme != "https":
        raise ValueError("API model cần HTTPS.")
    data = None if payload is None else json.dumps(payload,ensure_ascii=False).encode()
    request = Request(url,data=data,headers={"Accept":"application/json",**headers},
                      method="GET" if data is None else "POST")
    if data is not None:
        request.add_header("Content-Type","application/json")
    try:
        with build_opener(ProxyHandler({}),NoRedirect()).open(request,timeout=timeout) as response:
            raw = response.read(max_bytes+1)
            if len(raw)>max_bytes:
                raise ValueError("Provider trả payload vượt giới hạn.")
            return json.loads(raw)
    except HTTPError as error:
        body = error.read(1000).decode("utf-8","replace")
        raise ProviderRejected(error.code,body) from error
    except URLError as error:
        raise ConnectionError("Không xác nhận được phản hồi provider; cần đối soát trước khi gọi lại.") from error


def vertex_token():
    try:
        import google.auth
        from google.auth.transport.requests import Request as GoogleRequest
    except ImportError as error:
        raise RuntimeError("Worker cần google-auth để gọi Vertex AI Veo.") from error
    credentials, project = google.auth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"])
    credentials.refresh(GoogleRequest())
    if not project or not credentials.token:
        raise RuntimeError("Service account Vertex AI thiếu project hoặc access token.")
    return credentials.token, project


def video_create(profile, prompt, seconds, *, image=None, image_mime=None):
    """Return (URL, body, headers). Image is a verified PNG/JPEG from the vault."""
    if not isinstance(prompt,str) or not 1 <= len(prompt.strip()) <= 12000:
        raise ValueError("Prompt video cần 1–12.000 ký tự.")
    provider = profile["provider"]
    model = profile["model_name"]
    seconds = int(seconds)
    if provider == "byteplus":
        if not 1 <= seconds <= 30:
            raise ValueError("Seedance hỗ trợ tối đa 30 giây cho một task.")
        content = [{"type":"text","text":prompt.strip()}]
        if image:
            content.append({"type":"image_url","image_url":{
                "url":f"data:{image_mime};base64,{base64.b64encode(image).decode()}"},"role":"first_frame"})
        return (profile["base_url"].rstrip("/")+"/contents/generations/tasks",
                {"model":model,"content":content,"duration":seconds},
                {"Authorization":"Bearer "+profile["api_key"]})
    if provider == "vertex_veo":
        if seconds != 8:
            raise ValueError("Cấu hình Veo hiện hỗ trợ shot 8 giây.")
        token, project = vertex_token()
        region = os.environ.get("VERTEX_AI_REGION","us-central1")
        if region != "us-central1":
            raise ValueError("Veo hiện hỗ trợ region us-central1 trong adapter này.")
        instance = {"prompt":prompt.strip()}
        if image:
            instance["referenceImages"] = [{"image":{"bytesBase64Encoded":base64.b64encode(image).decode(),
                "mimeType":image_mime},"referenceType":"asset"}]
        url = f"https://{region}-aiplatform.googleapis.com/v1/projects/{quote(project,safe='')}/locations/{region}/publishers/google/models/{quote(model,safe='')}:predictLongRunning"
        return (url,{"instances":[instance],"parameters":{"durationSeconds":8,"sampleCount":1}},
                {"Authorization":"Bearer "+token})
    if provider == "custom_video":
        if image:
            raise ValueError("Adapter video tùy chỉnh hiện chỉ có hợp đồng text-to-video; bỏ ảnh tham chiếu hoặc dùng Seedance/Veo.")
        if not 1 <= seconds <= 60:
            raise ValueError("Video tùy chỉnh hỗ trợ 1–60 giây mỗi task.")
        return profile["base_url"].rstrip("/")+"/videos/generations",{"model":model,"prompt":prompt.strip(),
            "seconds":seconds},{"Authorization":"Bearer "+profile["api_key"]}
    raise ValueError("Model này không tạo video qua API.")


def video_job_id(provider, result):
    value = result.get("name") if provider == "vertex_veo" else result.get("id")
    if not isinstance(value,str) or not 1 <= len(value) <= 500:
        raise ValueError("Provider chưa trả mã task; cần đối soát trước khi tạo lại.")
    return value


def video_poll(profile, job_id):
    provider = profile["provider"]
    base = profile["base_url"].rstrip("/")
    if provider == "byteplus":
        if not job_id or "/" in job_id:
            raise ValueError("Mã task Seedance không hợp lệ.")
        return request_json(base+"/contents/generations/tasks/"+quote(job_id,safe=""),None,
                            {"Authorization":"Bearer "+profile["api_key"]})
    if provider == "vertex_veo":
        token, project = vertex_token()
        region = os.environ.get("VERTEX_AI_REGION","us-central1")
        prefix = f"projects/{project}/locations/{region}/publishers/google/models/{profile['model_name']}/operations/"
        if not job_id.startswith(prefix):
            raise ValueError("Operation Veo không thuộc model/project này.")
        url = f"https://{region}-aiplatform.googleapis.com/v1/projects/{quote(project,safe='')}/locations/{region}/publishers/google/models/{quote(profile['model_name'],safe='')}:fetchPredictOperation"
        return request_json(url,{"operationName":job_id},{"Authorization":"Bearer "+token},
                            max_bytes=150_000_000)
    if provider == "custom_video":
        if not job_id or "/" in job_id:
            raise ValueError("Mã task video tùy chỉnh không hợp lệ.")
        return request_json(base+"/videos/generations/"+quote(job_id,safe=""),None,
                            {"Authorization":"Bearer "+profile["api_key"]},max_bytes=150_000_000)
    raise ValueError("Model này không có trạng thái video.")


def video_result(provider, result):
    """Return (state, inline_mp4, https_url). URLs are transferred by a separate policy."""
    if provider == "vertex_veo":
        if not result.get("done"):
            return "running",None,None
        if result.get("error") or result.get("response",{}).get("raiMediaFilteredCount"):
            return "failed",None,None
        videos = result.get("response",{}).get("videos") or []
        if not videos:
            return "uncertain",None,None
        first = videos[0]
        encoded = first.get("bytesBase64Encoded")
        return "succeeded",base64.b64decode(encoded,validate=True) if encoded else None,first.get("gcsUri")
    state = result.get("status") or result.get("state")
    if state in ("queued","running","pending"):
        return "running",None,None
    if state in ("failed","expired","cancelled"):
        return "failed",None,None
    if state != "succeeded":
        return "uncertain",None,None
    if provider == "byteplus":
        content = result.get("content") or {}
        return "succeeded",None,content.get("video_url")
    encoded = result.get("video_base64")
    return "succeeded",base64.b64decode(encoded,validate=True) if encoded else None,result.get("video_url")


def lyria_create(profile, prompt):
    if profile["provider"] != "lyria" or not isinstance(prompt,str) or not 1 <= len(prompt.strip()) <= 12000:
        raise ValueError("Model hoặc prompt Lyria chưa hợp lệ.")
    return request_json(profile["base_url"].rstrip("/")+"/interactions",
        {"model":profile["model_name"],"input":prompt.strip()+" Instrumental only; no vocals."},
        {"x-goog-api-key":profile["api_key"],"Api-Revision":"2026-05-20"},max_bytes=100_000_000)


def lyria_audio(result):
    for step in result.get("steps") or []:
        if step.get("type") == "model_output":
            for item in step.get("content") or []:
                if item.get("type") == "audio" and isinstance(item.get("data"),str):
                    audio = base64.b64decode(item["data"],validate=True)
                    if not 0 < len(audio) <= 50_000_000:
                        raise ValueError("Lyria trả audio rỗng hoặc quá lớn.")
                    return audio
    raise ValueError("Lyria chưa trả file audio; cần đối soát biên nhận.")


def download_video(url, provider):
    """Fetch only HTTPS from explicit CDN domains; never follow redirects."""
    parsed = urlsplit(url if isinstance(url,str) else "")
    allowed = {"volces.com","byteplus.com","bytepluscdn.com","byteimg.com"} if provider == "byteplus" else set()
    if provider == "custom_video":
        allowed = {item.strip().lower() for item in os.environ.get("FILM_MEDIA_ALLOWED_HOSTS","").split(",") if item.strip()}
    host = (parsed.hostname or "").lower()
    if parsed.scheme != "https" or not host or parsed.port not in (None,443) or parsed.username or parsed.password:
        raise ValueError("URL media provider chưa hợp lệ.")
    if not any(host == suffix or host.endswith("."+suffix) for suffix in allowed):
        raise ValueError("Host media chưa được phép; cần quản trị viên kiểm tra nguồn file.")
    for answer in socket.getaddrinfo(host,443,type=socket.SOCK_STREAM):
        address = ipaddress.ip_address(answer[4][0])
        if not address.is_global:
            raise ValueError("Host media trỏ tới địa chỉ nội bộ.")
    request = Request(url,headers={"Accept":"video/mp4"})
    with build_opener(ProxyHandler({}),NoRedirect()).open(request,timeout=120) as response:
        media = response.read(150_000_001)
    if not 0 < len(media) <= 150_000_000 or media[4:8] != b"ftyp":
        raise ValueError("Provider chưa trả MP4 hợp lệ dưới 150 MB.")
    return media
