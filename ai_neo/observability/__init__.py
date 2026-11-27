"""Company-scoped connection health and durable work history."""

from .film_health import FilmHealthMixin
from .logs import WorkLogsMixin
from .schema import init_observability
from .live import LiveMixin, init_live


class ObservabilityMixin(FilmHealthMixin, WorkLogsMixin, LiveMixin):
    init_observability = staticmethod(init_observability)
    init_live = staticmethod(init_live)
