"""Public OfficeEconomyMixin API; implementation is grouped by responsibility."""


from .work import OfficeWorkMixin
from .workflow import OfficeWorkflowMixin
from .wallets import WalletsMixin
from .dialogues import DialoguesMixin
from .mail import OfficeMailMixin
from .chat import OfficeChatMixin
from .visits import VisitsMixin
from .director import DirectorMixin
from .presence import OfficePresenceMixin
from ai_neo.office_economy.common import MENU, VENDOR_NAMES, VENDOR_PERSONAS, PERSONA_HINTS, persona_hint


class OfficeEconomyMixin(
    OfficeWorkMixin,
    OfficeWorkflowMixin,
    WalletsMixin,
    DialoguesMixin,
    OfficeMailMixin,
    OfficeChatMixin,
    VisitsMixin,
    DirectorMixin,
    OfficePresenceMixin,
):
    """Compose focused services over the shared SQLite transaction boundary."""


__all__ = [
    'OfficeEconomyMixin',
    'MENU',
    'VENDOR_NAMES',
    'VENDOR_PERSONAS',
    'PERSONA_HINTS',
    'persona_hint',
]
