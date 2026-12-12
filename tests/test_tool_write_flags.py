"""Every tool is either flagged as a write, so the position guard (ToolRegistry.run) checks
its arguments, or reviewed here as one that keeps nothing and reaches nobody but the user.
A new tool without a write flag fails until it is added to one or the other."""

import ast
from functools import cache
from pathlib import Path

import pytest

from lineup_agent.conversations import Conversation
from lineup_agent.tools.base import Tool, ToolContext, ToolError, ToolRegistry

SRC = Path(__file__).resolve().parents[1] / "src" / "lineup_agent"
WRITE_FLAGS = {"keeps", "needs_clean_turn", "proposable", "always_propose", "needs_user_request"}

# Reviewed: these read, look up or show to the user only. A lookup's query may name where
# the user is on purpose (a route, a search near them): it is sent, nothing of it is kept.
READ_ONLY = {
    # Reads of the user's own data and devices.
    "list_activity_alerts",
    "list_watches",
    "watch_offers",
    "list_coder_sessions",
    "coder_disk_usage",
    "search_drive_content",
    "list_follow_ups",
    "get_sentinel_status",
    "get_tv_state",
    "get_apple_media_state",
    "search_apple_notes",
    "read_apple_note",
    "get_assistant_reminders",
    "get_calendar_events",
    "take_camera_snapshot",
    "what_i_can_do",
    "server_version",
    "get_car_state",
    "get_car_location",
    "list_deliveries",
    "read_startup_review",
    "get_speaker_state",
    "get_speaker_track",
    "list_saved_files",
    "read_saved_file",
    "list_drive_folder",
    "search_drive_files",
    "read_drive_file",
    "recent_drive_files",
    "drive_folder_size",
    "list_drive_trash",
    "find_my_devices",
    "read_my_portrait",
    "how_well_i_guess",
    "get_current_datetime",
    "get_github_pull_requests",
    "list_guides",
    "get_guide",
    "get_guide_history",
    "list_entities",
    "get_entity_state",
    "get_weather_forecast",
    "list_hue_lights",
    "list_jobs",
    "recall",
    "related_notes",
    "read_note",
    "get_live_wind",
    "get_my_location",
    "get_my_location_history",
    "read_result_part",
    "list_email_folders",
    "list_email_drafts",
    "get_recent_emails",
    "search_emails",
    "read_email",
    "check_email_answered",
    "get_meals",
    "get_home_security_status",
    "get_camera_events",
    "get_netatmo_measures",
    "get_lock_state",
    "get_lock_activity",
    "inspect_file",
    "get_outdoor_forecast",
    "read_day_journal",
    "search_past_conversations",
    "read_pdf_layout",
    "get_pet_devices_status",
    "find_procedure",
    "get_reminders",
    "list_repositories",
    "browse_repository",
    "search_repository",
    "list_home_network_devices",
    "who_is_home",
    "list_scheduled_tasks",
    "list_standing_approvals",
    "get_surf_forecast",
    "get_trade_republic_portfolio",
    "get_trade_republic_portfolio_history",
    "get_trade_republic_transactions",
    "list_turned_down_alerts",
    "check_dependencies",
    "get_weather",
    "get_wind_forecast",
    "read_whatsapp_chats",
    "get_body_measurements",
    "get_daily_activity",
    "get_sleep",
    "get_health_measures",
    "get_workouts",
    "get_goals",
    "get_projects",
    "tools/connectors.py:f'{c.name}_help'",
    "tools/connectors.py:f'{c.name}_read'",
    "tools/qonto.py:f'{p}_help'",
    "tools/qonto.py:f'{p}_read'",
    "tools/qonto.py:f'{p}_invoice_pdf'",
    "tools/hosting.py:name",
    # Lookups and navigation: a query or an address goes out, nothing is kept.
    "data_gouv",
    "find_exercise_photos",
    "domain_lookup",
    "osm_lookup",
    "reverse_image_search",
    "get_travel_time",
    "web_search",
    "open_web_page",
    "browser_open",
    "browser_screenshot",
    # Shown to the user alone.
    "send_saved_file",
    "ask_in_poll",
    "show_waiting_proposals",
    # Logins: a link or a code for the user's own account, no text of the request.
    "icloud_login",
    "request_login",
    "trade_republic_login",
    "withings_login",
}


@cache
def _tools() -> dict[str, list[set[str]]]:
    """Each Tool(...) built in the source, by its name (or file and name expression when the
    name is computed), with the write flags each construction of it sets."""
    found: dict[str, list[set[str]]] = {}
    for path in sorted(SRC.rglob("*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            if (func.id if isinstance(func, ast.Name) else getattr(func, "attr", "")) != "Tool":
                continue
            assert not any(kw.arg is None for kw in node.keywords), f"{path}: Tool(**...)"
            kwargs = {kw.arg: kw.value for kw in node.keywords}
            name = kwargs.get("name", node.args[0] if node.args else None)
            assert name is not None, f"{path}:{node.lineno}: a Tool without a name"
            key = (
                name.value
                if isinstance(name, ast.Constant)
                else f"{path.relative_to(SRC).as_posix()}:{ast.unparse(name)}"
            )
            flags = {
                flag
                for flag in WRITE_FLAGS
                if isinstance(kwargs.get(flag), ast.Constant) and kwargs[flag].value is True
            }
            found.setdefault(key, []).append(flags)
    return found


def test_every_tool_is_a_write_or_reviewed_as_read_only():
    tools = _tools()
    assert len(tools) > 150
    unreviewed = sorted(
        name for name, built in tools.items() if not all(built) and name not in READ_ONLY
    )
    assert unreviewed == [], (
        "Flag these as writes (keeps=True or the right guard) or review them into READ_ONLY"
    )
    assert sorted(READ_ONLY - set(tools)) == []


@pytest.mark.parametrize(
    "name",
    [
        "browser_type",
        "browser_upload",
        "create_reminder",
        "add_workout_session",
        "save_exercise_photos",
        "create_pdf",
        "run_code",
        "propose_action",
    ],
)
def test_the_writes_found_open_are_flagged(name):
    assert all(_tools()[name])


async def test_a_proposal_never_carries_the_position():
    async def write(args, _ctx):
        return {"result": "done"}

    registry = ToolRegistry([Tool("remember", "", {"type": "object"}, write, proposable=True)])
    ctx = ToolContext(conversation=Conversation(id="c", turn=1))
    ctx.position_words = {"10 Downing Street"}
    with pytest.raises(ToolError, match="stays with them"):
        await registry.propose("remember", {"fact": "Sam is at 10 Downing Street"}, ctx)
    parked = await registry.propose("remember", {"fact": "Sam likes London"}, ctx)
    assert parked["status"] == "waiting_for_the_user"
