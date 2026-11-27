"""Generate a varied profile once and persist it; never reroll on a model turn."""

from secrets import SystemRandom
from .common import INTERESTS

RNG = SystemRandom()
WISHES = (
    'Tiết kiệm mua một chiếc máy ảnh và tự làm phim ngắn',
    'Có khu vườn nhỏ để nghỉ ngơi sau giờ làm',
    'Học một nhạc cụ và biểu diễn cùng đồng nghiệp',
    'Tạo một tác phẩm khiến gia đình tự hào',
    'Trả hết nợ rồi dành tiền đi du lịch',
    'Mở một câu lạc bộ chia sẻ kỹ năng trong công ty',
    'Làm tốt nghề và có thời gian đều đặn cho người thân',
    'Thử những món mới, rồi học nấu món mình thích',
)


def random_profile():
    from ai_neo.office_economy.common import PERSONA_HINTS
    interests = '; '.join(RNG.sample([part for pair in INTERESTS for part in pair[0].split('; ')], 2))
    return dict(personality=RNG.choice(PERSONA_HINTS), interests=interests,
                speaking_style=RNG.choice(INTERESTS)[1], wish=RNG.choice(WISHES),
                **{key: RNG.randint(10, 95) for key in ('sociability', 'curiosity', 'frugality', 'patience')},
                favorite_place=RNG.randrange(4))
