"""Public employee memory API composed over the shared Store connection."""

from .common import ChatBusy, INTERESTS, VN, normalized
from .schema import MemorySchemaMixin
from .profiles import EmployeeProfilesMixin
from .conversations import ConversationsMixin
from .chat_queue import ChatQueueMixin


class AgentMemoryMixin(MemorySchemaMixin, EmployeeProfilesMixin, ConversationsMixin, ChatQueueMixin):
    """Profiles, daily memory and durable chat/task transactions."""


__all__ = ['AgentMemoryMixin', 'ChatBusy', 'normalized', 'INTERESTS', 'VN']
