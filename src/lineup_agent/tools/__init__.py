from lineup_agent.tools.apple_notes import ICloudNotes, build_note_tools
from lineup_agent.tools.assistant_reminders import (
    ReminderRepo,
    build_assistant_reminder_tools,
)
from lineup_agent.tools.base import Tool, ToolContext, ToolError, ToolRegistry
from lineup_agent.tools.browser import RemoteBrowser, build_browser_tools
from lineup_agent.tools.calendar import (
    CalDavCalendar,
    build_calendar_tools,
    build_calendar_write_tools,
)
from lineup_agent.tools.code_runner import build_code_tools
from lineup_agent.tools.contacts import CardDavBirthdays, MergedCalendar
from lineup_agent.tools.data_gouv import DataGouv, build_data_gouv_tools, data_gouv_client
from lineup_agent.tools.deliveries import Deliveries, build_delivery_tools
from lineup_agent.tools.documents import build_document_tools
from lineup_agent.tools.drive_trash import LocalTrash
from lineup_agent.tools.drives import RcloneDrive, build_drive_tools, build_drives
from lineup_agent.tools.find_my import FindMy, build_find_my_tools
from lineup_agent.tools.general import build_general_tools
from lineup_agent.tools.generation import Gemini, OpenAI, build_generation_tools
from lineup_agent.tools.github import GitHub, build_github_tools
from lineup_agent.tools.goals import build_goal_tools
from lineup_agent.tools.guides import build_guide_tools
from lineup_agent.tools.home_assistant import EntityPolicy, build_home_assistant_tools
from lineup_agent.tools.illustrations import build_illustration_tools
from lineup_agent.tools.knowledge import KnowledgeBase, build_knowledge_tools
from lineup_agent.tools.live_wind import (
    build_live_sources,
    build_live_wind_tools,
    live_wind_reporter,
)
from lineup_agent.tools.long_results import build_long_result_tools
from lineup_agent.tools.mail import ImapMailbox, build_draft_tools, build_email_tools
from lineup_agent.tools.mail_send import build_mail_send_tools
from lineup_agent.tools.meals import build_meal_tools
from lineup_agent.tools.memory import GitHubFile, LocalFile, Memory, build_memory_tools
from lineup_agent.tools.netatmo import Netatmo, NetatmoAuth, build_netatmo_tools
from lineup_agent.tools.nuki import Nuki, build_nuki_tools
from lineup_agent.tools.osint import Investigator, build_osint_tools
from lineup_agent.tools.outdoor import build_outdoor_tools
from lineup_agent.tools.past_conversations import build_past_conversation_tools
from lineup_agent.tools.pdf_forms import build_pdf_form_tools
from lineup_agent.tools.pdf_pages import build_pdf_page_tools
from lineup_agent.tools.procedures import build_procedure_tools
from lineup_agent.tools.projects import build_project_tools
from lineup_agent.tools.proposals import build_proposal_tools
from lineup_agent.tools.qonto import Qonto, build_qonto_tools
from lineup_agent.tools.reminders import ICloudReminders, build_reminder_tools
from lineup_agent.tools.startups import MemoStore, StartupReviews, build_startup_tools
from lineup_agent.tools.surf import build_surf_tools
from lineup_agent.tools.trade_republic import TradeRepublic, build_trade_republic_tools
from lineup_agent.tools.travel import Router, build_travel_tools
from lineup_agent.tools.turned_down import TurnedDown, build_turned_down_tools
from lineup_agent.tools.unlock_codes import UnlockCodes
from lineup_agent.tools.vault_fill import build_vault_fill_tools
from lineup_agent.tools.weather import OpenMeteo, build_weather_tools, build_wind_tools
from lineup_agent.tools.web import (
    build_engine_web_tools,
    build_search_engine,
    build_web_tools,
)
from lineup_agent.tools.web_pages import (
    WebPages,
    build_web_page_tools,
    trusted_domains,
)
from lineup_agent.tools.whatsapp_chats import build_whatsapp_chat_tools
from lineup_agent.tools.withings import (
    Withings,
    WithingsAuth,
    WithingsLogin,
    build_withings_tools,
)
from lineup_agent.tools.withings_health import build_withings_health_tools
from lineup_agent.tools.workouts import (
    GuideLogWorkouts,
    WithingsWorkouts,
    Workout,
    WorkoutSource,
    build_workout_tools,
)

__all__ = [
    "DataGouv",
    "build_data_gouv_tools",
    "build_withings_health_tools",
    "GuideLogWorkouts",
    "WithingsLogin",
    "WithingsWorkouts",
    "Workout",
    "WorkoutSource",
    "build_workout_tools",
    "data_gouv_client",
    "Deliveries",
    "Netatmo",
    "NetatmoAuth",
    "Nuki",
    "UnlockCodes",
    "Withings",
    "WithingsAuth",
    "build_delivery_tools",
    "build_netatmo_tools",
    "build_nuki_tools",
    "build_withings_tools",
    "CalDavCalendar",
    "CardDavBirthdays",
    "EntityPolicy",
    "Gemini",
    "FindMy",
    "GitHub",
    "GitHubFile",
    "ICloudNotes",
    "ICloudReminders",
    "ImapMailbox",
    "Investigator",
    "KnowledgeBase",
    "OpenAI",
    "LocalFile",
    "Memory",
    "MergedCalendar",
    "LocalTrash",
    "OpenMeteo",
    "RcloneDrive",
    "ReminderRepo",
    "MemoStore",
    "RemoteBrowser",
    "Router",
    "StartupReviews",
    "Tool",
    "ToolContext",
    "ToolError",
    "ToolRegistry",
    "TradeRepublic",
    "TurnedDown",
    "WebPages",
    "build_assistant_reminder_tools",
    "build_browser_tools",
    "build_calendar_tools",
    "build_code_tools",
    "build_document_tools",
    "build_calendar_write_tools",
    "build_draft_tools",
    "build_drive_tools",
    "build_drives",
    "build_email_tools",
    "build_mail_send_tools",
    "build_engine_web_tools",
    "build_find_my_tools",
    "build_general_tools",
    "build_generation_tools",
    "build_github_tools",
    "build_goal_tools",
    "build_project_tools",
    "build_guide_tools",
    "build_home_assistant_tools",
    "build_illustration_tools",
    "build_knowledge_tools",
    "build_long_result_tools",
    "build_meal_tools",
    "build_memory_tools",
    "build_note_tools",
    "build_osint_tools",
    "build_live_sources",
    "build_live_wind_tools",
    "live_wind_reporter",
    "build_outdoor_tools",
    "build_pdf_form_tools",
    "build_pdf_page_tools",
    "build_past_conversation_tools",
    "build_procedure_tools",
    "build_proposal_tools",
    "Qonto",
    "build_qonto_tools",
    "build_reminder_tools",
    "build_search_engine",
    "build_startup_tools",
    "build_surf_tools",
    "build_trade_republic_tools",
    "build_travel_tools",
    "build_turned_down_tools",
    "build_vault_fill_tools",
    "build_weather_tools",
    "build_web_page_tools",
    "build_web_tools",
    "build_whatsapp_chat_tools",
    "build_wind_tools",
    "trusted_domains",
]

# Notes for the user's coding sessions, their repositories, and the agent's own tasks.
from lineup_agent.tools.assistant_notes import (  # noqa: E402
    LocalFolder,
    NotesRepo,
    RepoFolder,
    build_assistant_note_tools,
)
from lineup_agent.tools.cameras import RtspCamera, build_camera_tools  # noqa: E402
from lineup_agent.tools.car import (  # noqa: E402
    Car,
    CarAccount,
    build_car,
    build_car_tools,
)
from lineup_agent.tools.handoff_runs import build_handoff_run_tools  # noqa: E402
from lineup_agent.tools.hosting import (  # noqa: E402
    HostingApi,
    build_hosting_provider,
    build_hosting_tools,
)
from lineup_agent.tools.repos import Repositories, build_repository_tools  # noqa: E402
from lineup_agent.tools.router import (  # noqa: E402
    RouterAccount,
    build_router,
    build_router_tools,
)
from lineup_agent.tools.scheduled_tasks import build_task_tools  # noqa: E402
from lineup_agent.tools.vulnerabilities import (  # noqa: E402
    Vulnerabilities,
    build_vulnerability_tools,
)
from lineup_agent.tools.wake import build_wake_tools  # noqa: E402

__all__ += [
    "LocalFolder",
    "NotesRepo",
    "RepoFolder",
    "Repositories",
    "Vulnerabilities",
    "build_assistant_note_tools",
    "build_handoff_run_tools",
    "build_repository_tools",
    "build_task_tools",
    "build_vulnerability_tools",
    "build_wake_tools",
    "HostingApi",
    "Car",
    "CarAccount",
    "build_car",
    "build_car_tools",
    "RouterAccount",
    "RtspCamera",
    "build_camera_tools",
    "build_router",
    "build_router_tools",
    "build_hosting_provider",
    "build_hosting_tools",
]

from lineup_agent.tools.jobs import build_job_tools  # noqa: E402

__all__ += ["build_job_tools"]

# Writes the user let run without asking, and what the agent can do.
from lineup_agent.tools.capabilities import build_capability_tools  # noqa: E402
from lineup_agent.tools.standing_approvals import (  # noqa: E402
    build_standing_approval_tools,
)

__all__ += ["build_capability_tools", "build_standing_approval_tools"]

# Where the user is, from Lineup on their phone (hub_location.py), and its place names.
from lineup_agent.tools.location import build_location_tools  # noqa: E402
from lineup_agent.tools.place_names import PlaceNamer  # noqa: E402

__all__ += ["PlaceNamer", "build_location_tools"]

# The server's updates from the chat (self_update.py).
from lineup_agent.tools.server_update import build_server_update_tools  # noqa: E402

__all__ += ["build_server_update_tools"]
