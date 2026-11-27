"""Public StudioPipelineMixin API; implementation is grouped by responsibility."""


from .setup import StudioSetupMixin
from .plans import StudioPlansMixin
from .requests import StudioRequestsMixin
from .attempts import StudioAttemptsMixin
from .clarifications import StudioClarificationsMixin
from .recovery import StudioRecoveryMixin
from .token_limits import StudioTokenLimitsMixin
from .output_repair import StudioOutputRepairMixin
from .input_limits import StudioInputLimitsMixin
from ai_neo.studio_pipeline.contracts import (
    BLUEPRINT,
    NODES,
    NODE_MAP,
    CATEGORIES,
    handoff_response_format,
    normalize_budgets,
)


class StudioPipelineMixin(
    StudioSetupMixin,
    StudioPlansMixin,
    StudioRequestsMixin,
    StudioAttemptsMixin,
    StudioClarificationsMixin,
    StudioRecoveryMixin,
    StudioTokenLimitsMixin,
    StudioOutputRepairMixin,
    StudioInputLimitsMixin,
):
    """Compose focused services over the shared SQLite transaction boundary."""


__all__ = [
    'StudioPipelineMixin',
    'BLUEPRINT',
    'NODES',
    'NODE_MAP',
    'CATEGORIES',
    'handoff_response_format',
    'normalize_budgets',
]
