"""Patterns shared by HTTP routes."""

import re


SESSION_COOKIE = "neo_session"

CSRF_COOKIE = "neo_csrf"

TOKEN = re.compile(r"[A-Za-z0-9_-]{43}")

EMAIL = re.compile(r"[^\s@]+@[^\s@]+\.[^\s@]+")

ID = r"[a-f0-9-]{36}"

COMPANY_PATH = re.compile(fr"/companies/({ID})")

CONVERT_PATH = re.compile(fr"/companies/({ID})/convert-six-room")

DEPARTMENT_PATH = re.compile(fr"/companies/({ID})/departments")

ROLE_PATH = re.compile(fr"/companies/({ID})/departments/({ID})/roles")

SCENE_PATH = re.compile(fr"/companies/({ID})/scene.json")

WORLD_PATH = re.compile(fr"/companies/({ID})/world.json")

SCHEDULE_PATH = re.compile(fr"/companies/({ID})/schedules/(save|toggle)")

OFFICE_MAIL_PATH = re.compile(fr"/companies/({ID})/mailbox.json")

OFFICE_MAIL_READ_PATH = re.compile(fr"/companies/({ID})/mailbox/({ID})/read")
OFFICE_MAIL_DELETE_PATH = re.compile(fr"/companies/({ID})/mailbox/({ID})/delete")

OFFICE_MAIL_REPLY_PATH = re.compile(fr"/companies/({ID})/mailbox/({ID})/reply")

AGENT_MEMORY_PATH = re.compile(fr"/companies/({ID})/agents/({ID})/memory.json")

AGENT_PROFILE_PATH = re.compile(fr"/companies/({ID})/agents/({ID})/profile")

AGENT_CHAT_PATH = re.compile(fr"/companies/({ID})/agents/({ID})/chat")

AGENT_CHAT_HISTORY_PATH = re.compile(fr"/companies/({ID})/agents/({ID})/chat.json")

AGENT_CHAT_REQUEST_PATH = re.compile(fr"/companies/({ID})/agents/({ID})/chat/requests/([A-Za-z0-9_-]{{8,80}})\.json")

AGENT_TASK_PATH = re.compile(fr"/companies/({ID})/agents/({ID})/tasks")

AGENT_TASK_LIST_PATH = re.compile(fr"/companies/({ID})/agents/({ID})/tasks.json")

CHARACTER_UPLOAD_PATH = re.compile(fr"/companies/({ID})/character-assets")

CHARACTER_FILE_PATH = re.compile(fr"/companies/({ID})/character-assets/({ID})\.glb")
CHARACTER_ANIMATION_PATH = re.compile(fr"/companies/({ID})/character-assets/({ID})/animations")

CHARACTER_ASSIGN_PATH = re.compile(fr"/companies/({ID})/agents/({ID})/character-asset")

OFFICE_ARRIVE_PATH = re.compile(fr"/companies/({ID})/agents/({ID})/arrive")

BUMPER_PATH = re.compile(fr"/companies/({ID})/bumper-cars/(invite|leave)")

OFFICE_PRESENCE_PATH = re.compile(fr"/companies/({ID})/office-presence")

LAYOUT_PATH = re.compile(fr"/companies/({ID})/office-layout")

LAYOUT_ACTION_PATH = re.compile(fr"/companies/({ID})/office-layout/(save|publish)")

PRODUCTION_PATH = re.compile(fr"/companies/({ID})/production")

EPISODE_PATH = re.compile(fr"/companies/({ID})/production/episodes")

EPISODE_BUDGET_PATH = re.compile(fr"/companies/({ID})/production/episodes/({ID})/budget")

SHOT_CREATE_PATH = re.compile(fr"/companies/({ID})/production/episodes/({ID})/shots")

SHOT_DETAIL_PATH = re.compile(fr"/companies/({ID})/production/shots/({ID})")

SHOT_PART_PATH = re.compile(fr"/companies/({ID})/production/shots/({ID})/parts/(scene|cast|dialogue|camera|sound|lead)/(save|retry)")

SHOT_APPROVE_PATH = re.compile(fr"/companies/({ID})/production/shots/({ID})/approve")

SHOT_ASSET_PATH = re.compile(fr"/companies/({ID})/production/shots/({ID})/assets/(link|unlink)")

SHOT_TAKE_PATH = re.compile(fr"/companies/({ID})/production/shots/({ID})/take")

SHOT_EDIT_PATH = re.compile(fr"/companies/({ID})/production/shots/({ID})/editing")

RENDER_EXPORT_PATH = re.compile(fr"/companies/({ID})/production/episodes/({ID})/render")

EXPORT_APPROVE_PATH = re.compile(fr"/companies/({ID})/production/exports/({ID})/approve")

EXPORT_FILE_PATH = re.compile(fr"/companies/({ID})/production/exports/({ID})\.(mp4|srt|txt)")

AGENT_PATH = re.compile(fr"/companies/({ID})/agents")

SEED_PATH = re.compile(fr"/companies/({ID})/seed-agents")

TASK_PATH = re.compile(fr"/companies/({ID})/tasks")

TASK_DETAIL_PATH = re.compile(fr"/companies/({ID})/tasks/({ID})")
OFFICE_RESULTS_PATH = re.compile(fr"/companies/({ID})/office-results.json")

TASK_DONE_PATH = re.compile(fr"/companies/({ID})/tasks/({ID})/complete")

TASK_REVIEW_PATH = re.compile(fr"/companies/({ID})/tasks/({ID})/(revise|reject)")

TASK_RETRY_PATH = re.compile(fr"/companies/({ID})/tasks/({ID})/retry")
TASK_CANCEL_PATH = re.compile(fr"/companies/({ID})/tasks/({ID})/cancel")

SETTINGS_PATH = re.compile(fr"/companies/({ID})/settings")

MODEL_PRICING_PATH = re.compile(fr"/companies/({ID})/models/({ID})/pricing")
MODEL_CONFIG_PATH = re.compile(fr"/companies/({ID})/models/({ID})/(credentials|output-limits|image-price|gemini-image)")

MODEL_PATH = re.compile(fr"/companies/({ID})/models")

DEPT_MODEL_PATH = re.compile(fr"/companies/({ID})/departments/({ID})/model")

AGENT_UPDATE_PATH = re.compile(fr"/companies/({ID})/agents/({ID})/update")

STUDIO_PATH = re.compile(fr"/companies/({ID})/studio")

STUDIO_ACTION_PATH = re.compile(fr"/companies/({ID})/studio/(setup|plans|edit|cancel|policy|budget|reconcile|film-sync|film-project|film-target)")

STUDIO_JOB_PATH = re.compile(fr"/companies/({ID})/workflow/jobs/({ID})/studio/(revise|cancel|answer|evidence|attempts-increase|attempts-request|input-review|character-policy|character-review|sync-review|future-review)")

ADMIN_ATTEMPT_PATH = re.compile(fr"/admin/studio-attempt-requests/({ID})/decide")
ADMIN_INPUT_REVIEW_PATH = re.compile(fr"/admin/studio-input-reviews/({ID})/decide")

WORKFLOW_PATH = re.compile(fr"/companies/({ID})/workflow")

STEP_PATH = re.compile(fr"/companies/({ID})/workflow/steps")

STEP_UPDATE_PATH = re.compile(fr"/companies/({ID})/workflow/steps/({ID})/update")

STEP_ORDER_PATH = re.compile(fr"/companies/({ID})/workflow/steps/order")

JOB_PATH = re.compile(fr"/companies/({ID})/workflow/jobs")

JOB_DETAIL_PATH = re.compile(fr"/companies/({ID})/workflow/jobs/({ID})")

JOB_ACTION_PATH = re.compile(fr"/companies/({ID})/workflow/jobs/({ID})/(move|approve|reject|decline|retry|review-mode)")

REEL_JOB_REQUEST_PATH = re.compile(fr"/companies/({ID})/workflow/jobs/({ID})/reel/(script|render)")

REEL_TAKE_REQUEST_PATH = re.compile(fr"/companies/({ID})/workflow/jobs/({ID})/reel/takes/({ID})/approve")

FILM_CONNECT_PATH = re.compile(fr"/companies/({ID})/film/connect")

FILM_MANAGE_PATH = re.compile(fr"/companies/({ID})/film/manage/([a-z-]+)")


FILM_CONNECTION_STATUS_PATH = re.compile(fr"/companies/({ID})/film/connection")

FILM_PROJECTS_PATH = re.compile(fr"/companies/({ID})/film/projects.json")

FILM_SNAPSHOT_PATH = re.compile(fr"/companies/({ID})/film/snapshot.json")

FILM_PROJECT_PATH = re.compile(fr"/companies/({ID})/film/project")

FILM_SUBMIT_PATH = re.compile(fr"/companies/({ID})/workflow/jobs/({ID})/runs/({ID})/submit")

INSIGHTS_PATH = re.compile(fr"/companies/({ID})/insights")

RECRUIT_PATH = re.compile(fr"/companies/({ID})/recruitment")

RECRUIT_ACTION_PATH = re.compile(fr"/companies/({ID})/recruitment/({ID})/(update|hire)")

FIRE_PATH = re.compile(fr"/companies/({ID})/agents/({ID})/fire")

ADMIN_USER_PATH = re.compile(fr"/admin/users/({ID})/update")

ADMIN_RESOURCES_PATH = re.compile(fr"/admin/users/({ID})/resources")

ARTIFACT_PATH = re.compile(fr"/companies/({ID})/artifacts/([a-f0-9-]+_[a-f0-9-]+\.(?:png|jpg))")

MCP_APPROVAL_PATH = re.compile(fr"/account/mcp/requests/({ID})")

VIDEO_TAKE_PATH = re.compile(fr"/companies/({ID})/video/takes/({ID})\.mp4")
