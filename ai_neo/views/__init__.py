"""Public rendering helpers, grouped by page."""

from ai_neo.views.layout import layout, csrf_input, error_message, workspace_nav, message_page
from ai_neo.views.accounts import auth_page, resource_fields, resource_summary, company_list, admin_users_page
from ai_neo.views.office import company_page, office_layout_page
from ai_neo.views.production import production_page, shot_page
from ai_neo.views.integrations import (
    MCP_ACTIONS,
    MCP_STATUSES,
    mcp_account_page,
    mcp_approval_page,
    discord_page,
)
from ai_neo.views.settings import model_options, model_pricing_note, settings_page
from ai_neo.views.workflow import (
    WORKFLOW_STATUS,
    workflow_page,
    result_block,
    office_task_page,
    workflow_job_page,
)
from ai_neo.views.reports import insights_page, account_usage_page

__all__ = [
    'layout',
    'csrf_input',
    'error_message',
    'workspace_nav',
    'message_page',
    'auth_page',
    'resource_fields',
    'resource_summary',
    'company_list',
    'admin_users_page',
    'company_page',
    'office_layout_page',
    'production_page',
    'shot_page',
    'MCP_ACTIONS',
    'MCP_STATUSES',
    'mcp_account_page',
    'mcp_approval_page',
    'discord_page',
    'model_options',
    'model_pricing_note',
    'settings_page',
    'WORKFLOW_STATUS',
    'workflow_page',
    'result_block',
    'office_task_page',
    'workflow_job_page',
    'insights_page',
    'account_usage_page',
]
