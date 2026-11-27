"""Public ProductionMixin API; implementation is grouped by responsibility."""


from .episodes import EpisodesMixin
from .parts import ShotPartsMixin
from .assets import ShotAssetsMixin
from .exports import ExportsMixin
from ai_neo.production.common import PART_ROLES
from ai_neo.production.common import SPECIALISTS


class ProductionMixin(
    EpisodesMixin,
    ShotPartsMixin,
    ShotAssetsMixin,
    ExportsMixin,
):
    """Compose focused services over the shared SQLite transaction boundary."""


__all__ = ['ProductionMixin', 'PART_ROLES', 'SPECIALISTS']
