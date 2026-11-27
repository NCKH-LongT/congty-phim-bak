"""Department skills remain independent of social personality and work permissions."""

from .store import SkillsStoreMixin
from .queue import SkillQueueMixin


class DepartmentSkillsMixin(SkillsStoreMixin, SkillQueueMixin):
    pass
