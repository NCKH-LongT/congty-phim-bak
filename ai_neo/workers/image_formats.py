"""Normalize a provider's raster bytes to PNG with the existing Docker FFmpeg."""

import json
from pathlib import Path
import struct
import subprocess
from tempfile import TemporaryDirectory

MAX_PNG_BYTES = 50 * 1048576
MAX_IMAGE_PIXELS = 32 * 1024 * 1024
PNG_SIGNATURE = b'\x89PNG\r\n\x1a\n'


def check_dimensions(width,height):
    if not 0 < width <= 8192 or not 0 < height <= 8192 or width*height>MAX_IMAGE_PIXELS:
        raise ValueError('Ảnh vượt giới hạn kích thước (8192 mỗi chiều, 32 megapixel).')


def normalize_png(content,mime):
    if not content or len(content)>MAX_PNG_BYTES:
        raise ValueError('Ảnh trống hoặc vượt 50 MiB.')
    if mime=='image/png':
        if len(content)<24 or not content.startswith(PNG_SIGNATURE) or content[12:16]!=b'IHDR':
            raise ValueError('Model ảnh chưa trả PNG thật.')
        check_dimensions(*struct.unpack('>II',content[16:24]))
        return content
    if mime not in ('image/jpeg','image/webp'):
        raise ValueError('Định dạng ảnh chưa hỗ trợ: '+str(mime)[:50]+'. Chỉ nhận PNG, JPEG, WebP.')
    if mime=='image/jpeg' and not content.startswith(b'\xff\xd8\xff') or mime=='image/webp' and not (content.startswith(b'RIFF') and content[8:12]==b'WEBP'):
        raise ValueError('Nội dung ảnh không khớp MIME nhà cung cấp.')
    with TemporaryDirectory(prefix='liem-image-') as folder:
        source=Path(folder)/('source.jpg' if mime=='image/jpeg' else 'source.webp')
        target=Path(folder)/'result.png'
        source.write_bytes(content)
        try:
            probe=subprocess.run(['ffprobe','-v','error','-protocol_whitelist','file,pipe',
                '-select_streams','v:0','-show_entries','stream=width,height','-of','json',str(source)],
                check=True,capture_output=True,timeout=15)
            dimensions=json.loads(probe.stdout)['streams'][0]
            check_dimensions(int(dimensions['width']),int(dimensions['height']))
            subprocess.run(['ffmpeg','-nostdin','-v','error','-protocol_whitelist','file,pipe','-threads','1',
                '-i',str(source),'-map','0:v:0','-frames:v','1','-c:v','png','-threads','1','-fs',str(MAX_PNG_BYTES),str(target)],
                check=True,capture_output=True,timeout=30)
            if target.stat().st_size>MAX_PNG_BYTES:
                raise ValueError('PNG sau chuyển đổi vượt 50 MiB.')
            return normalize_png(target.read_bytes(),'image/png')
        except FileNotFoundError as error:
            raise ValueError('Thiếu ffmpeg/ffprobe để chuyển ảnh sang PNG. Đã giữ phản hồi, có thể đọc lại sau khi cài công cụ.') from error
        except (subprocess.SubprocessError,KeyError,IndexError,OSError) as error:
            raise ValueError('Không giải mã được ảnh JPEG/WebP thành PNG. Đã giữ phản hồi để kiểm tra.') from error
