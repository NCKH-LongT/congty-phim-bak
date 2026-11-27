"""Public SocialWorldMixin API; implementation is grouped by responsibility."""


from .context import SocialContextMixin
from .finance import WorldFinanceMixin
from .schedules import SchedulesMixin
from .shops import ShopsMixin
from ai_neo.social_world.common import VN
from ai_neo.social_world.common import RNG
from ai_neo.social_world.common import TRAITS
from ai_neo.social_world.common import text_key
from ai_neo.social_world.common import repeats
from ai_neo.social_world.common import next_occurrence


class SocialWorldMixin(
    SocialContextMixin,
    WorldFinanceMixin,
    SchedulesMixin,
    ShopsMixin,
):
    """Compose focused services over the shared SQLite transaction boundary."""


__all__ = ['SocialWorldMixin', 'VN', 'RNG', 'TRAITS', 'text_key', 'repeats', 'next_occurrence']
