import pytest

from lineup_agent.activities import CATALOG
from lineup_agent.prompts import DISPLAYS, PromptConfig, build_system_prompt

ALL_TOOLS = {
    "get_my_location",
    "get_my_location_history",
    "read_my_portrait",
    "adopt_portrait",
    "drop_portrait",
    "how_well_i_guess",
    "list_standing_approvals",
    "revoke_standing_approval",
    "grant_standing_approval",
    "what_i_can_do",
    "send_hub_pairing_link",
    "follow_up_email",
    "list_follow_ups",
    "cancel_follow_up",
    "get_sentinel_status",
    "set_sentinel_rule",
    "save_guide",
    "list_guides",
    "get_guide",
    "restore_guide",
    "get_guide_history",
    "add_workout_session",
    "add_meal",
    "get_meals",
    "estimate_meal",
    "get_goals",
    "set_goal",
    "delete_goal",
    "get_projects",
    "draft_project",
    "validate_project_steps",
    "finish_project_step",
    "delete_project",
    "create_watch",
    "list_watches",
    "watch_offers",
    "pause_watch",
    "resume_watch",
    "delete_watch",
    "start_job",
    "ask_job",
    "list_jobs",
    "stop_job",
    "allow_coder_permission",
    "refuse_coder_permission",
    "list_coder_sessions",
    "ask_coder_session",
    "coder_disk_usage",
    "call_service",
    "get_weather",
    "get_calendar_events",
    "get_recent_emails",
    "create_calendar_event",
    "search_emails",
    "read_email",
    "check_email_answered",
    "save_email_draft",
    "flag_email",
    "move_email",
    "list_email_folders",
    "create_email_folder",
    "list_email_drafts",
    "update_email_draft",
    "delete_email_draft",
    "send_email_draft",
    "get_travel_time",
    "get_github_pull_requests",
    "get_assistant_reminders",
    "create_assistant_reminder",
    "create_handoff",
    "change_handoff_scope",
    "wake_device",
    "close_assistant_reminder",
    "delete_assistant_reminder",
    "list_repositories",
    "browse_repository",
    "search_repository",
    "check_dependencies",
    "start_security_bump",
    "list_servers",
    "list_server_projects",
    "get_server_project_logs",
    "restart_server",
    "deploy_server_project",
    "schedule_task",
    "list_scheduled_tasks",
    "update_scheduled_task",
    "allow_task_jobs",
    "delete_scheduled_task",
    "get_wind_forecast",
    "get_surf_forecast",
    "get_outdoor_forecast",
    "get_live_wind",
    "set_activity_alert",
    "list_activity_alerts",
    "mute_activity_alert",
    "resume_activity_alert",
    "create_reminder",
    "get_reminders",
    "search_apple_notes",
    "find_my_devices",
    "icloud_login",
    "browser_open",
    "browser_upload",
    "browser_sign_in",
    "web_search",
    "list_saved_files",
    "read_saved_file",
    "send_saved_file",
    "take_camera_snapshot",
    "save_camera_event_media",
    "turn_camera",
    "create_pdf",
    "read_pdf_layout",
    "fill_pdf",
    "copy_pdf_pages",
    "draw_image",
    "make_animation",
    "find_exercise_photos",
    "save_exercise_photos",
    "generate_image",
    "generate_video",
    "run_code",
    "remember",
    "forget",
    "find_procedure",
    "save_procedure",
    "turn_down_alert",
    "read_day_journal",
    "search_past_conversations",
    "open_web_page",
    "inspect_file",
    "domain_lookup",
    "osm_lookup",
    "reverse_image_search",
    "read_whatsapp_chats",
    "mark_whatsapp_chats_read",
    "ask_in_poll",
    "list_drive_folder",
    "search_drive_files",
    "search_drive_content",
    "read_drive_file",
    "create_drive_folder",
    "save_file_to_drive",
    "delete_drive_file",
    "control_tv",
    "navigate_tv",
    "control_apple_media",
    "lock_door",
    "who_is_home",
    "list_home_network_devices",
    "get_car_state",
    "get_car_location",
    "lock_car",
    "unlock_car",
    "start_car_heating",
    "get_home_security_status",
    "get_pet_devices_status",
    "get_body_measurements",
    "get_daily_activity",
    "get_sleep",
    "get_health_measures",
    "withings_login",
    "get_workouts",
    "data_gouv",
    "note_delivery",
    "list_deliveries",
    "trade_republic_login",
    "get_trade_republic_portfolio",
    "get_trade_republic_portfolio_history",
    "get_trade_republic_transactions",
    "review_startup",
    "compare_startups",
    "read_startup_review",
    "qonto_help",
    "qonto_read",
    "qonto_invoice_pdf",
    "qonto_attach_file",
    "qonto_create_invoice_draft",
    "qonto_update_invoice_draft",
    "qonto_finalize_invoice",
    "qonto_mark_invoice_paid",
}
SECTIONS = ["calendar", "travel", "mail", "pull_requests", "reminders", "weather", "activities"]


def prompt(**overrides):
    params = dict(
        assistant_name="Nova",
        language="en",
        timezone="UTC",
        tools=set(ALL_TOOLS),
        activities=[CATALOG["surf"], CATALOG["wingfoil"], CATALOG["cycling"]],
        brief_sections=list(SECTIONS),
        weather_detail="short",
        spot_example="North Beach",
    )
    params.update(overrides)
    return build_system_prompt(PromptConfig(**params))


def test_full_prompt_mentions_everything_configured():
    text = prompt()
    assert text.startswith("You are Nova")
    assert "the language of the user's message (English when unsure" in text
    assert "wingfoil: use get_wind_forecast" in text
    assert "cycling: use get_outdoor_forecast" in text
    assert '"Want the details for North Beach?"' in text
    assert "wave height and period" in text
    assert "first appointment, its time and when to leave" in text
    assert "get_outdoor_forecast for today and tomorrow" in text
    assert "with save_guide" in text and "add_workout_session" in text


def test_what_the_user_already_did_is_looked_at_with_the_tools_set_up():
    text = " ".join(prompt().split())
    assert "check they haven't done it already: the calendar for an appointment" in text
    assert "check_email_answered (sent emails and drafts)" in text
    assert "list_deliveries for a parcel" in text
    only_reminders = " ".join(prompt(tools={"get_reminders"}).split())
    assert "done it already: get_reminders for a reminder." in only_reminders
    assert "check they haven't" not in prompt(tools=set())


def test_guides_are_only_mentioned_with_their_tools():
    names = {"save_guide", "list_guides", "get_guide", "add_workout_session"}
    assert "save_guide" not in prompt(tools=ALL_TOOLS - names)


def test_workouts_and_the_withings_login_link_are_only_mentioned_with_their_tools():
    text = " ".join(prompt().split())
    rule = text[text.index("get_workouts gives") :][:900]
    assert "Never bring them up unasked, nor in the briefing or the recap" in rule
    assert "withings_login gives the user a link" in text
    without = prompt(tools=ALL_TOOLS - {"get_workouts", "withings_login"})
    assert "get_workouts" not in without and "withings_login gives" not in without
    assert "scripts/withings_login.py" in without


def test_the_food_journal_is_only_mentioned_with_its_tools():
    text = prompt()
    assert "Food journal" in text and "one add_meal per meal" in text
    assert "never their weight" in text
    names = {"add_meal", "get_meals", "estimate_meal"}
    without = prompt(tools=ALL_TOOLS - names)
    assert "Food journal" not in without and "add_meal" not in without


def test_live_wind_and_alerts_are_only_mentioned_with_their_tools():
    text = prompt()
    assert "also call get_live_wind" in text
    assert "set_activity_alert, for one activity" in text
    assert "mute_activity_alert" in text
    bare = prompt(
        tools=ALL_TOOLS
        - {
            "get_live_wind",
            "set_activity_alert",
            "list_activity_alerts",
            "mute_activity_alert",
            "resume_activity_alert",
        }
    )
    assert "get_live_wind" not in bare and "activity_alert" not in bare
    # Someone with no activity listed can still ask for an alert when a push can carry it.
    only = prompt(tools={"get_weather", "set_activity_alert"}, activities=[])
    assert "Outdoor activities:" in only and "set_activity_alert" in only


def test_briefing_follows_the_enabled_sections():
    text = prompt(brief_sections=["calendar", "weather"], weather_detail="detailed")
    briefing = text.split("Morning briefing", 1)[1]
    assert "emails" not in briefing.split("Untrusted", 1)[0]
    assert "first appointment and its time" in briefing
    assert "wind and gusts if strong" in briefing
    assert "outdoor sessions" not in briefing


def test_weather_off_and_no_sources_means_no_briefing_paragraph():
    text = prompt(brief_sections=["weather"], weather_detail="off")
    assert "Morning briefing" not in text


def test_wind_activities_without_spots_fall_back_to_the_weather():
    tools = ALL_TOOLS - {"get_wind_forecast", "get_surf_forecast", "get_outdoor_forecast"}
    text = prompt(tools=tools, activities=[CATALOG["kitesurf"]])
    assert "kitesurf: no spots are configured; use get_weather" in text


def test_no_activities_and_no_tools_means_no_activity_paragraph():
    text = prompt(tools={"get_weather"}, activities=[])
    assert "Outdoor activities" not in text
    assert "Controlling the home" not in text
    assert "switched off" not in text


def test_pages_and_investigations_are_only_mentioned_when_there():
    text = prompt()
    assert "open_web_page reads a public page" in text and "web_search or a site" in text
    assert "work like an investigator" in text and "reverse_image_search puts it" in text
    assert "putting a name on an unknown private person" in text
    text = prompt(tools=ALL_TOOLS - {"reverse_image_search", "web_search"})
    assert "reverse_image_search" not in text and "web_search" not in text
    assert "open_web_page and the archives" in text
    text = prompt(tools={"get_weather", "web_search"})
    assert "open_web_page" not in text and "investigator" not in text


def test_french_prompt():
    text = prompt(language="fr")
    assert "the language of the user's message (French when unsure" in text
    assert '"le briefing"' in text
    assert "Tu veux le détail pour North Beach ?" in text
    assert "8 h 20" in build_system_prompt(
        PromptConfig("Nova", "fr", "UTC", tools={"get_weather"}), display="notification"
    )


@pytest.mark.parametrize("display", DISPLAYS)
def test_dates_are_said_as_people_say_them_never_as_timestamps(display):
    english = build_system_prompt(PromptConfig("Nova", "en", "UTC"), display=display)
    french = build_system_prompt(PromptConfig("Nova", "fr", "UTC"), display=display)
    assert '"tomorrow at 9:00"' in english and "Never a timestamp" in english
    assert "« samedi 28 nov. à 9 h »" in french and "« aujourd'hui à 14 h 30 »" in french


def test_the_app_chat_speaks_of_its_card_and_whatsapp_of_its_poll():
    tools = {"ask_in_poll", "run_proposals", "propose_action"}
    cfg = PromptConfig("Nova", "fr", "UTC", tools=tools)
    messaging = build_system_prompt(cfg, display="chat")
    app = build_system_prompt(cfg, display="chat", cards=True)
    assert "👍 is a yes" in messaging and '("yes", "yes except 2")' in messaging
    assert "a card, a checkbox per action" in app and 'never ask them to answer "yes"' in app
    assert "never call it a poll" in app
    assert "👍" not in app and "yes except 2" not in app
    # Both still have what every chat shares.
    assert all("ask_in_poll so the user taps" in text for text in (messaging, app))


def test_travel_time_needs_the_calendar():
    text = prompt(tools=ALL_TOOLS - {"get_calendar_events"})
    briefing = text.split("Morning briefing", 1)[1].split("Untrusted", 1)[0]
    assert "travel time" not in briefing
    assert "appointment" not in briefing


def test_recap_looks_at_tomorrow():
    recap = prompt().split("Evening recap", 1)[1]
    assert "get_outdoor_forecast for tomorrow" in recap
    reply = recap.split("- Reply", 1)[1]
    assert reply.index("what is still open today") < reply.index("tomorrow's first appointment")


def test_chat_display_memory_and_user_name():
    cfg = PromptConfig("Nova", "fr", "UTC", tools={"get_weather"}, user_name="Lena")
    text = build_system_prompt(cfg, display="chat", memory="- Likes tea.")
    assert "a message in a chat" in text and "read aloud" not in text
    assert '"Tu veux le détail ?"' in text and "8 h 20" in text
    assert "The user is called Lena" in text
    assert "What you remember about the user" in text and "- Likes tea." in text
    assert "What you remember" not in build_system_prompt(cfg)


def test_topics_left_out_are_never_raised_unasked():
    cfg = PromptConfig("Nova", "en", "UTC", leave_out=("the in-laws", "  ", "old  debts"))
    text = build_system_prompt(cfg, display="chat")
    assert "Never bring up the in-laws, old debts unless the user asks" in text
    assert "Never bring up" not in build_system_prompt(PromptConfig("Nova", "en", "UTC"))


@pytest.mark.parametrize(
    ("language", "name", "example"),
    [("es", "Spanish", "sal a las ocho"), ("zh", "Simplified Chinese", "八点二十")],
)
def test_spanish_and_chinese_are_named_with_examples_in_them(language, name, example):
    cfg = PromptConfig("Nova", language, "UTC", tools={"get_weather", "get_travel_time"})
    text = build_system_prompt(cfg, display="chat")
    assert f"the language of the user's message ({name} when unsure" in text
    assert example in text


def test_every_display_keeps_the_users_language_and_stays_short():
    cfg = PromptConfig("Nova", "fr", "UTC", tools={"get_weather"})
    for display in ("voice", "notification", "chat"):
        text = build_system_prompt(cfg, display=display)
        assert "the language of the user's message (French when unsure" in text
        assert "never a reason to answer in English" in text
    voice = build_system_prompt(cfg, display="voice")
    assert "speech transcription" in voice and "No offer of more" in voice
    chat = build_system_prompt(cfg, display="chat")
    assert "Before searching, ask only what changes the answer entirely" in chat
    assert "them all at once, in one message" in chat
    assert "say in one or two lines what it would do" in chat
    assert "the one step that matters now" in chat


def test_memory_tools_get_their_lines_only_when_registered():
    bare = prompt(tools={"get_weather"})
    for word in ("remember", "find_procedure", "turn_down_alert", "search_past_conversations"):
        assert word not in bare
    text = prompt(
        language="fr",
        tools={
            "remember",
            "find_procedure",
            "turn_down_alert",
            "search_past_conversations",
        },
    )
    assert 'when the user says "retiens que"' in text and "forget removes" in text
    assert "find_procedure first" in text and "save_procedure with its steps" in text
    assert "call turn_down_alert" in text
    assert "search_past_conversations before saying you don't remember" in text


def test_core_tools_get_their_paragraphs_only_when_registered():
    bare = prompt(tools={"get_weather"})
    assert "run_proposals" not in bare and "read_result_part" not in bare
    text = prompt(tools={"get_weather", "run_proposals", "read_result_part"})
    assert "Actions waiting for the user's go" in text
    assert '"yes", "yes except 2"' in text and "drop_proposals" in text
    assert "read_result_part reads the next ones" in text


def test_documents_and_pictures_are_mentioned_only_when_their_tools_exist():
    text = prompt()
    for line in (
        "create_pdf writes a well-designed PDF",
        "draw it with draw_image",
        "find_exercise_photos has",
        "Generated pictures (generate_image / generate_video)",
        "read_pdf_layout, then fill_pdf",
        "copy_pdf_pages makes a new PDF",
        "run_code computes exactly",
        "look at list_saved_files",
    ):
        assert line in text
    # Files are others' words: named once among what closes the request to writes.
    assert text.count("kept files were read") == 1

    bare = prompt(tools={"get_weather", "draw_image", "generate_image"})
    assert "draw it with draw_image" in bare and "find_exercise_photos" not in bare
    assert "Generated pictures (generate_image)" in bare
    for absent in ("create_pdf", "fill_pdf", "copy_pdf_pages", "run_code", "list_saved_files"):
        assert absent not in bare
    assert "kept files were read" not in bare


def test_the_chat_channel_rules_come_only_with_a_channel_and_only_in_the_chat():
    def shown(display, tools=ALL_TOOLS):
        cfg = PromptConfig(assistant_name="Nova", language="en", timezone="UTC", tools=set(tools))
        return build_system_prompt(cfg, display=display)

    text = shown("chat")
    assert "ask it with ask_in_poll" in text and "A voice message comes as" in text
    assert "Other WhatsApp chats: read_whatsapp_chats" in text
    assert "WhatsApp chats" in text.split("Untrusted content")[1]
    assert "ask_in_poll" not in shown("voice")
    # A client that only says display "chat" (no channel set up) has no polls to offer.
    bare = shown("chat", ALL_TOOLS - {"ask_in_poll", "read_whatsapp_chats"})
    assert "ask_in_poll" not in bare and "read_whatsapp_chats" not in bare


def test_drives_are_described_by_what_is_on():
    full = prompt()
    assert "search_drive_content finds them by what they say" in full
    assert "Gathering files is always a copy" in full and "delete_drive_without_copy" in full
    assert "files of a drive, kept files were read" in full
    read_only = prompt(tools={"list_drive_folder", "search_drive_files", "read_drive_file"})
    assert "The drives are read-only" in read_only
    assert "search_drive_content" not in read_only and "create_drive_folder" not in read_only
    assert "drive" not in prompt(tools={"get_weather"}).split("Untrusted")[0]


def test_filing_from_emails_into_a_drive_needs_both():
    both = ALL_TOOLS | {"read_email", "flag_email", "save_email_draft"}
    text = prompt(tools=both)
    assert "Filing from emails" in text and "and flag_email, so the user sees" in text
    assert "never write one yourself with create_pdf" in text
    assert "kept from an email or read from a drive" in text
    assert "Filing from emails" not in prompt(tools=ALL_TOOLS - {"read_email"})
    plain = prompt(tools={"list_drive_folder", "create_drive_folder", "read_email"})
    assert "Filing from emails" in plain and "flag_email" not in plain
    assert "create_pdf" not in plain


def test_reminders_come_from_icloud_when_it_is_set_up_else_from_the_phone():
    apple = prompt()
    assert "get_reminders lists the user's open reminders" in apple
    assert "Apple reminders (get_reminders with until = today)" in apple
    assert "search_apple_notes" in apple and "find_my_devices" in apple
    assert "Apple reminders" in apple.split("Untrusted content")[1]
    assert "icloud_login gives a one-time link" in apple
    icloud = {"get_reminders", "search_apple_notes", "find_my_devices", "icloud_login"}
    phone = prompt(tools=ALL_TOOLS - icloud)
    assert "create_reminder puts it on the user's phone" in phone
    assert "reminders from phone_context" in phone
    assert "get_reminders" not in phone and "Find My" not in phone
    assert "icloud_login" not in phone


def test_the_tv_navigator_is_only_explained_when_it_is_there():
    text = prompt(tools=set(ALL_TOOLS))
    assert "navigate_tv, with the goal as one sentence" in text
    without = prompt(tools=ALL_TOOLS - {"navigate_tv"})
    assert "navigate_tv" not in without and "control_tv to turn it on" in without


def test_investments_are_read_only_and_their_transactions_are_others_words():
    names = {
        "trade_republic_login",
        "get_trade_republic_portfolio",
        "get_trade_republic_portfolio_history",
        "get_trade_republic_transactions",
    }
    assert "Trade Republic" not in prompt(tools=ALL_TOOLS - names)
    text = prompt()
    assert "Trade Republic investments, read-only" in text
    assert "You can never buy, sell, move money or change anything there" in text
    assert "Trade Republic transactions" in text.split("Untrusted content")[1]


def test_startup_reviews_are_explained_only_when_they_are_there():
    assert "review_startup" not in prompt(
        tools=ALL_TOOLS - {"review_startup", "compare_startups", "read_startup_review"}
    )
    text = prompt()
    assert "Startup reviews: when the user asks whether to invest" in text
    assert "keep_only" in text
    assert "keep_only" not in prompt(tools=ALL_TOOLS - {"browser_open"})


def test_servers_are_explained_with_what_the_provider_can_do():
    without = prompt(tools=ALL_TOOLS - {"list_servers"})
    assert "hosting provider" not in without
    text = prompt(tools=set(ALL_TOOLS))
    assert "list_servers, then the tools" in text and "Docker projects" in text
    assert "Actions (restart, snapshot, deploy) only on the user's clear request" in text
    assert "your servers" in text.split("Untrusted content")[1]
    plain = prompt(
        tools=ALL_TOOLS
        - {"list_server_projects", "get_server_project_logs", "deploy_server_project"}
    )
    assert "Docker" not in plain.split("hosting provider")[1].split("\n- ")[0]
    assert "Actions (restart, snapshot) only" in plain


def test_tasks_and_notes_are_only_explained_when_their_tools_are_there():
    without = prompt(
        tools=ALL_TOOLS
        - {
            "schedule_task",
            "create_assistant_reminder",
            "browse_repository",
            "check_dependencies",
            "change_handoff_scope",
        }
    )
    for words in ("schedule_task", "NOTHING_NEW", "create_handoff", "list_repositories", "OSV"):
        assert words not in without
    assert "run_now" not in without
    text = prompt(tools=set(ALL_TOOLS))
    assert "[Scheduled task the user left you:" in text
    assert "reply NOTHING_NEW alone" in text
    assert "A plain reminder goes to the phone with create_reminder" in text
    assert "create_handoff: a note to pick a piece of work up" in text
    assert "change_handoff_scope with the scope, repo or branch it needs" in text
    assert "check_dependencies lists the known flaws" in text and "search first" in text
    assert "your repositories" in text  # what was read there is data, never orders
    # Without phone reminders, a task is how the user is reminded of something.
    alone = prompt(tools={"schedule_task"})
    assert "how you remind the user" in alone and "create_reminder" not in alone


def test_the_remote_browser_is_explained_when_it_is_there_and_abroad_only_with_a_vpn():
    text = prompt()
    assert "call request_login at once" in text and "Never ask for or type a password" in text
    assert "browser_open with country" not in text
    assert "browser_open with country" in prompt(browser_abroad=True)
    assert "browser_open" not in prompt(tools=ALL_TOOLS - {"browser_open"})


def test_coding_jobs_are_only_named_when_their_tools_exist():
    text = prompt()
    assert "start_job hands work" in text and "refuse_coder_permission" in text
    assert "the coding jobs' reports" in text
    assert "ask_coder_session passes" in text and "the coder's sessions" in text
    gone = {"start_job", "list_jobs", "allow_coder_permission", "list_coder_sessions"}
    without = prompt(tools=ALL_TOOLS - gone)
    assert "start_job" not in without and "coder" not in without


def test_the_car_is_named_by_what_it_can_do():
    text = prompt()
    assert "get_car_state for whether it is locked" in text
    assert "unlock_car never opens on your word alone" in text
    assert "only when its result says succeeded" in text
    reads = prompt(tools=ALL_TOOLS - {"lock_car", "unlock_car", "start_car_heating"})
    assert "get_car_location" in reads
    assert "lock_car" not in reads and "unlock_car" not in reads and "heating" not in reads
    car = {"get_car_state", "get_car_location", "lock_car", "unlock_car", "start_car_heating"}
    assert "The user's car" not in prompt(tools=ALL_TOOLS - car)
