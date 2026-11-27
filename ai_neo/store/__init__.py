"""Public Store API; implementation is grouped by responsibility."""

from ai_neo.bumper_cars import BumperCarsMixin
from ai_neo.billing import BillingMixin
from ai_neo.department_skills import DepartmentSkillsMixin
from ai_neo.n8n import N8nBindingsMixin
from ai_neo.resource_limits import ResourceLimitsMixin
from ai_neo.social_world import SocialWorldMixin
from ai_neo.agent_memory import AgentMemoryMixin
from ai_neo.studio_pipeline import StudioPipelineMixin
from ai_neo.film_sync import FilmSyncMixin
from ai_neo.direct_film.model_profiles import FilmModelProfilesMixin
from ai_neo.direct_film.service import DirectFilmMixin
from ai_neo.iso.company_builder import CompanyBuilderMixin
from ai_neo.guardrails import GovernanceMixin
from ai_neo.character_assets import CharacterAssetsMixin
from ai_neo.office_layout import OfficeLayoutMixin
from ai_neo.iso import IsoStoreMixin
from ai_neo.iso.system_workflow import SystemWorkflowMixin
from ai_neo.office_economy import OfficeEconomyMixin
from ai_neo.office_economy.system_wages import SystemWagesMixin
from ai_neo.office_economy.owner_coins import OwnerCoinsMixin
from ai_neo.production import ProductionMixin
from ai_neo.observability import ObservabilityMixin
from .database import DatabaseMixin
from .accounts import AccountsMixin
from .mcp import MCPStoreMixin
from .companies import CompaniesMixin
from .company_deletion import CompanyDeletionMixin
from .team import TeamMixin
from .npc import NPCStoreMixin
from .models import ModelsMixin
from .workflow_definitions import WorkflowDefinitionsMixin
from .workflow_reviews import WorkflowReviewsMixin
from .workflow_execution import WorkflowExecutionMixin
from .artifacts import ArtifactsMixin
from .film_connection import FilmConnectionMixin
from .management import ManagementMixin
from .reports import ReportsMixin
from .discord import DiscordStoreMixin
from ai_neo.store.common import NotFound, new_id, password_digest, token_digest, SESSION_DURATION
from ai_neo.film_studio import FILM_STUDIO, SIX_ROOM_STUDIO


class Store(
    DatabaseMixin,
    GovernanceMixin,
    DepartmentSkillsMixin,
    N8nBindingsMixin,
    BillingMixin,
    AccountsMixin,
    MCPStoreMixin,
    CompaniesMixin,
    CompanyDeletionMixin,
    TeamMixin,
    NPCStoreMixin,
    ModelsMixin,
    WorkflowDefinitionsMixin,
    WorkflowReviewsMixin,
    WorkflowExecutionMixin,
    ArtifactsMixin,
    FilmConnectionMixin,
    ManagementMixin,
    ReportsMixin,
    DiscordStoreMixin,
    BumperCarsMixin,
    ResourceLimitsMixin,
    SocialWorldMixin,
    AgentMemoryMixin,
    StudioPipelineMixin,
    FilmSyncMixin,
    FilmModelProfilesMixin,
    DirectFilmMixin,
    CharacterAssetsMixin,
    OfficeLayoutMixin,
    IsoStoreMixin,
    SystemWorkflowMixin,
    CompanyBuilderMixin,
    OfficeEconomyMixin,
    SystemWagesMixin,
    OwnerCoinsMixin,
    ProductionMixin,
    ObservabilityMixin,
):
    """Compose focused services over the shared SQLite transaction boundary."""


__all__ = [
    'Store',
    'NotFound',
    'new_id',
    'password_digest',
    'token_digest',
    'SESSION_DURATION',
    'FILM_STUDIO',
    'SIX_ROOM_STUDIO',
]
