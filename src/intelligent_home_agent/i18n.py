"""Words the code itself says or listens for, per language.

The model answers in the configured language on its own; these are the few strings the
code needs: the fallback reply, the words that close a conversation, the requests that
start a briefing, the lines it writes under a reply (what waits for the user's go), and
examples in the prompt. English is the default and the fallback.
To add a language, copy the "en" entry and translate it.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Strings:
    name: str
    fallback_reply: str
    # A turn on the Claude subscription (engine.py): it ran out of rounds; and, without
    # an API key to take what the subscription can't, why there is no answer.
    stopped_reply: str
    subscription_no_file: str
    subscription_unavailable: str
    closing_words: frozenset[str]
    briefing_request: str
    recap_request: str
    briefing_phrases: str
    recap_phrases: str
    detail_offer: str
    number_examples: str
    leave_example: str
    # Heads the numbered list of actions waiting for the user's go, written by the code
    # under a reply; it names the words that run them, which the prompt tells the model.
    waiting_header: str
    # How a parked action reads in that list (tools pass their own values in).
    plan_summary: str
    search_summary: str
    open_page_summary: str
    connector_write_summary: str
    may_destroy: str
    # A write that ran without a go, noted under the reply so it never goes unseen.
    written_line: str
    # Example of offering details in a chat, for the prompt.
    chat_detail_offer: str
    # Names of the files the agent makes when the model gives none (tools/documents.py,
    # pdf_forms.py, illustrations.py, generation.py): the user sees them in the chat.
    document_title: str
    filled_suffix: str
    drawing_name: str
    animation_name: str
    image_name: str
    video_name: str
    # The two photos of an exercise: its start and end positions.
    exercise_steps: tuple[str, str]
    # The page of the iCloud login redone from the chat (icloud_web.ICloudLogin, main).
    icloud_page_title: str
    icloud_page_intro: str
    icloud_page_button: str
    icloud_link_invalid: str
    icloud_page_failed: str
    icloud_page_connected: str
    icloud_page_code_sent: str
    icloud_page_too_long: str
    # Memory (tools/memory.py, tools/procedures.py): how its writes read in that list,
    # and the words that ask to remember, for the prompt.
    remember_summary: str
    forget_summary: str
    procedure_summary: str
    remember_phrases: str
    # Mail and calendar writes, as the user reads them before giving their go.
    mail_headline: str
    draft_headline: str
    mail_flag_summary: str
    mail_create_folder_summary: str
    mail_move_summary: str
    draft_update_summary: str
    draft_delete_summary: str
    draft_change_recipients: str
    draft_nobody: str
    draft_change_subject: str
    draft_change_body: str
    draft_change_attach: str
    draft_change_remove: str
    draft_no_change: str
    calendar_add_summary: str
    calendar_where: str
    calendar_notes: str
    # A draft saved in the turn, noted under the reply so none goes unseen; and the
    # warning when it carries files after the request read content written by others.
    draft_line: str
    draft_files: str
    draft_check: str
    # A chat in a messaging app (chat_session.py, whatsapp.py, telegram.py): what the code
    # says there by itself, the choice that lists what waits for the user's go and its
    # two closing options, and what it answers to the user's picks.
    chat_stopped: str
    chat_file_unreadable: str
    chat_voice_unclear: str
    chat_still_working: str
    chat_reminders_not_created: str
    chat_choice_expired: str
    waiting_in_poll: str
    poll_name: str
    poll_validate: str
    poll_cancel: str
    poll_see_above: str
    poll_cancelled: str
    poll_cancelled_note: str
    poll_nothing_ticked: str
    go_done: str
    go_failed: str
    go_note: str
    # Marking other WhatsApp chats as read (tools/whatsapp_chats.py).
    whatsapp_mark_read_summary: str
    # Sets the register of a voice message for the speech model (transcription.py).
    voice_prompt: str
    # News of what runs in the background (progress.py).
    progress_waiting: str
    progress_late: str
    progress_share: str
    progress_item: str
    # Apple Reminders and Find My (tools/reminders.py, tools/find_my.py): their writes as
    # the user reads them before giving their go.
    reminder_create_summary: str
    reminder_update_summary: str
    reminder_complete_summary: str
    reminder_named: str
    reminder_in_list: str
    reminder_in_minutes: str
    reminder_due: str
    reminder_change_title: str
    reminder_change_notes: str
    device_ring_summary: str
    device_owner: str
    # File drives (tools/drives.py): how a write reads in the list of what waits. A place
    # is a drive's label and a path; an item of the local trash is where it was.
    drive_place: str
    drive_renamed: str
    drive_create_folder: str
    drive_copy: str
    drive_move: str
    drive_copy_folder: str
    drive_move_folder: str
    drive_save: str
    drive_delete_file: str
    drive_delete_empty_folder: str
    drive_delete_folder: str
    drive_delete_file_without_copy: str
    drive_delete_folder_without_copy: str
    drive_trash_item: str
    drive_trash_unknown: str
    drive_restore: str
    drive_purge: str
    # Home devices (docs/home-devices.md): how a parked action reads.
    lock_door_summary: str
    unlock_door_summary: str
    # The car (tools/car.py).
    car_default_name: str
    car_lock_summary: str
    car_heating_start_summary: str
    car_heating_stop_summary: str
    unlatch_door_summary: str
    camera_on_summary: str
    camera_off_summary: str
    # How the file of a camera's event picture or video is named (tools/cameras.py).
    camera_event_file: str
    camera_video_file: str
    pet_feed_summary: str
    pet_clean_summary: str
    # Pet supplies, pushed as notifications (pet_alerts.py).
    pet_alert_title: str
    pet_litter_name: str
    pet_feeder_name: str
    pet_litter_low: str
    pet_litter_low_no_level: str
    pet_food_low: str
    pet_food_low_no_level: str
    pet_bin_full: str
    pet_bin_again: str
    # Activity alerts, sent by the code when a good window is coming (activity_alerts.py).
    activity_alert_title: str
    activity_alert_label: str
    activity_alert_resume_label: str
    # {icon} {activity} {where} {day} {start} {end} {facts} {id}
    activity_alert_forecast: str
    # {icon} {activity} {where} {facts} {time} {station} {id}
    activity_alert_now: str
    activity_alert_wind: str  # {knots} {direction}
    activity_alert_gusts: str  # {gusts}
    activity_alert_waves: str  # {waves} {period}
    activity_alert_temperature: str  # {low} {high}
    activity_alert_rain: str  # {rain}
    activity_alert_wind_kmh: str  # {wind}
    activity_alert_distance: str  # {km}
    activity_alert_home: str
    activity_alert_today: str
    activity_alert_tomorrow: str
    activity_alert_weekdays: tuple[str, ...]  # Monday first
    # Catalog keys (activities.py) in this language; a key not listed is shown as it is.
    activity_names: dict[str, str]
    # Leaving home (departure.py): what was left, and each fix waiting for a go.
    departure_title: str
    departure_header: str
    departure_no_fix: str
    departure_unreadable: str
    departure_lock: str
    departure_lights: str
    departure_speaker: str
    departure_tv: str
    departure_apple: str
    departure_ha: str
    departure_door_open: str
    departure_not_locked: str
    departure_not_locked_ask: str
    departure_lock_fix: str
    departure_lights_on: str
    departure_and_more: str
    departure_lights_fix: str
    departure_light_fix: str
    departure_speaker_playing: str
    departure_speaker_fix: str
    departure_tv_on: str
    departure_tv_fix: str
    departure_apple_tv_on: str
    departure_apple_tv_fix: str
    departure_homepod_playing: str
    departure_homepod_fix: str
    departure_player_playing: str
    departure_player_fix: str
    # Leaving the car (POST /v1/car-left, departure.CarLeft); car_parts names the doors and
    # windows the maker reports (unknown names are shown as they come).
    car_left_title: str
    car_left_header: str
    car_left_unreadable: str
    car_left_silent: str
    car_left_not_locked: str
    car_left_open: str
    car_left_windows: str
    car_parts: dict[str, str]

    # Notes left for the user's coding sessions and scheduled tasks (tools/assistant_notes.py,
    # tools/scheduled_tasks.py): how their writes read before the user's go.
    assistant_reminder_label: str
    handoff_label: str
    note_label: str
    reminder_close_summary: str
    reminder_stop_summary: str
    reminder_delete_summary: str
    handoff_delete_summary: str
    task_label: str
    task_update_label: str
    task_delete_summary: str
    task_allow_jobs_summary: str
    task_forbid_jobs_summary: str
    task_all_repos: str
    task_job_started: str
    security_bump_title: str
    security_bump_summary: str
    # The titles of the briefing and the recap when they run by themselves (tasks.py).
    morning_briefing_title: str
    evening_recap_title: str
    # The user's servers at a hosting provider (tools/hosting.py): an action as the user
    # reads it before giving their go, and what a compose file asks for that gives a
    # container power over the host.
    hosting_server_summary: str
    hosting_project_summary: str
    hosting_actions: dict[str, str]
    hosting_deploy_summary: str
    hosting_deploy_warning: str
    hosting_risky: dict[str, str]
    # A question to a public open-data source (tools/open_data.py), waiting for the go.
    open_data_summary: str
    # A change to the grocery drive's cart or store (tools/groceries.py), waiting for the go.
    grocery_product: str
    grocery_add_summary: str
    grocery_quantity_summary: str
    grocery_remove_summary: str
    grocery_store_summary: str
    # Coding jobs (docs/jobs.md): how their writes read before the user's go, the line the
    # code writes above a coder's report, and the few words a runner adds to the coder's.
    job_on_repo: str
    job_start_summary: str
    job_ask_summary: str
    job_stop_summary: str
    job_label: str
    job_news_title: str
    job_head: str
    job_idle_head: str
    job_done_head: str
    job_failed_head: str
    job_stopped_head: str
    job_reply_head: str
    job_unfinished_head: str
    job_silent_head: str
    job_gone: str
    job_call_refused: str
    job_evaluation: str
    job_budget_reached: str
    # The nightly review (docs/review.md).
    review_title: str
    review_pull_request: str
    # A permission prompt of Claude Code in the coder (coder_approvals.py).
    coder_permission_title: str
    coder_permission_where: str
    coder_permission_question: str
    coder_permission_summary: str
    coder_permission_in_app: str
    coder_permission_timeout: str
    # News of the coder's Claude Code sessions (coder_sessions.py).
    coder_session_name: str
    coder_session_ended_head: str
    coder_session_answer_here: str
    coder_session_answer_in_app: str
    coder_session_ask_summary: str
    coder_restarted_head: str
    coder_restarted_cut: str
    coder_sessions_down_head: str
    coder_sessions_down: str
    # The page Withings brings the user back to after a login from withings_login's link.
    withings_login_done: str
    withings_login_cancelled: str
    withings_login_failed: str
    # The guides app (docs/guides.md): a session or circuit with no name, and how its
    # writes read before the user's go. The page's own words are in guides_words.py.
    guide_session_name: str
    guide_circuit_name: str
    guide_save_summary: str
    workout_session_summary: str
    meal_add_summary: str
    meal_estimate_summary: str


LANGUAGES: dict[str, Strings] = {
    "en": Strings(
        name="English",
        fallback_reply="Sorry, I couldn't finish that request.",
        stopped_reply='I stopped there: too many steps for one request. Say "continue" and '
        "I'll pick up where I left off.",
        subscription_no_file="I can't read a file sent to me on the Claude subscription "
        "alone: that takes an Anthropic API key (LLM_API_KEY).",
        subscription_unavailable="The Claude subscription can't answer right now (a usage "
        "limit or an error), and there is no API key to take over. Try again later.",
        closing_words=frozenset(
            "no thanks thank you that's all bye goodbye ok okay fine great perfect "
            "cool nothing else stop cheers done good".split()
        ),
        briefing_request="Give me the morning briefing",
        recap_request="Give me the evening recap",
        briefing_phrases='"the briefing", "my morning", "my day"',
        recap_phrases='"the recap", "my evening", "wrap up the day"',
        detail_offer='"Want the details for {spot}?"',
        number_examples="8:20, 13 knots, 1.5 m",
        leave_example='"leave at twenty past eight"',
        waiting_header='Waiting for your go ("yes", or "yes except 2"):',
        plan_summary="Plan: {plan}",
        search_summary='Search the web for "{query}" and carry on',
        open_page_summary="Open the page {url} and carry on with what it says",
        connector_write_summary="{label}{warning}: {tool} {arguments}",
        may_destroy=" (may delete or overwrite)",
        written_line="Written: {summary}",
        chat_detail_offer='"Want the details?"',
        document_title="Document",
        filled_suffix="filled",
        drawing_name="drawing",
        animation_name="animation",
        image_name="image",
        video_name="video",
        exercise_steps=("start", "end"),
        icloud_page_title="iCloud login",
        icloud_page_intro="The password of the Apple ID {apple_id} (not an app-specific "
        "password). It goes to Apple and is not kept.",
        icloud_page_button="Log in",
        icloud_link_invalid="This iCloud link is unknown or expired: ask {assistant} for a "
        "new one.",
        icloud_page_failed="The iCloud login did not go through (password refused or link "
        "expired): ask {assistant} for a new link.",
        icloud_page_connected="iCloud is connected again; you can close this page.",
        icloud_page_code_sent="Apple sent a 6-digit code to your devices: give it to "
        "{assistant} in the chat (valid 10 minutes). You can close this page.",
        icloud_page_too_long="Request too long.",
        remember_summary="Remember “{fact}”",
        forget_summary="Forget what I remember about “{words}”",
        procedure_summary="Keep the steps",
        remember_phrases='"remember that", "keep in mind", "note that I"',
        mail_headline='"{subject}" from {sender}',
        draft_headline='"{subject}" to {to}',
        mail_flag_summary="Flag the email {headline} ({account})",
        mail_create_folder_summary='Create the mail folder "{name}" ({account})',
        mail_move_summary=(
            'File into the folder "{folder}" ({target}) the email of {source} {headline}'
        ),
        draft_update_summary=(
            "Change the draft of {account} {headline}: {what} (the old one goes to the trash)"
        ),
        draft_delete_summary="Delete the draft of {account} {headline} (it goes to the trash)",
        draft_change_recipients="{field}: {value}",
        draft_nobody="nobody",
        draft_change_subject="subject: {subject}",
        draft_change_body="new text: {text}",
        draft_change_attach="attach {files}",
        draft_change_remove="remove {files}",
        draft_no_change="nothing changes",
        calendar_add_summary='Add to the calendar "{title}", from {start} to {end}{where}{notes}',
        calendar_where=", at {location}",
        calendar_notes=" (notes: {notes})",
        draft_line='Draft saved: {to}, "{subject}"{files}',
        draft_files=", attached: {files}",
        draft_check=(
            "Files attached after reading content written by others ({files}): check the "
            "recipients before sending."
        ),
        chat_stopped=(
            "I'm restarting and didn't finish answering this message: send it again in a minute."
        ),
        chat_file_unreadable=(
            "I can't get this file: PDF, images, text, voice messages and office files "
            "only, {megabytes} MB at most."
        ),
        chat_voice_unclear="I couldn't make out this voice message, can you write it?",
        chat_still_working=(
            "⏳ Still on your request ({minutes} min). I'll be back as soon as it's done."
        ),
        chat_reminders_not_created=(
            "I can't create reminders on your phone from this chat, ask by voice: {titles}."
        ),
        chat_choice_expired="This one is too old for me: ask me again.",
        waiting_in_poll="🕒 *Waiting for your go*, pick below 👇",
        poll_name="Which ones do I do? Tick, then Go",
        poll_validate="✅ Go",
        poll_cancel="❌ Cancel",
        poll_see_above="{number}. → see no. {number} above",
        poll_cancelled="Cancelled, I do nothing from this list.",
        poll_cancelled_note="Cancelled.",
        poll_nothing_ticked="Nothing ticked: tick what I should do, then Go.",
        go_done="✅ {summary}{note}",
        go_failed="❌ {summary}: {error}",
        go_note=" ({note})",
        whatsapp_mark_read_summary="Mark as read on WhatsApp the messages of: {names}",
        voice_prompt="Voice message to my assistant: remind me tomorrow, tonight, next week.",
        progress_waiting="waiting",
        progress_late="longer than expected, {minutes} min",
        progress_share="~{percent}% ({minutes} min of ~{estimate})",
        progress_item="{label}: {state}",
        reminder_create_summary='Create the reminder "{title}"{where}{when}{notes}',
        reminder_update_summary="Change the reminder {reminder}: {what}",
        reminder_complete_summary="Tick the reminder {reminder}",
        reminder_named='"{title}" ({list})',
        reminder_in_list=" in {list}",
        reminder_in_minutes="{minutes} min after your go",
        reminder_due="due {when}",
        reminder_change_title='title "{title}"',
        reminder_change_notes="notes: {notes}",
        device_ring_summary='Play a sound on "{name}" ({model}{whose})',
        device_owner=", {owner}'s",
        drive_place="{drive}: {path}",
        drive_renamed=' as "{name}"',
        drive_create_folder="Create the folder {place}",
        drive_copy="Copy {source} into {target}{renamed}",
        drive_move="Move {source} into {target}{renamed}",
        drive_copy_folder="Copy the folder {source} into {target}{renamed}",
        drive_move_folder="Move the folder {source} into {target}{renamed}",
        drive_save='Save "{name}" into {place}',
        drive_delete_file="Delete the file {place}",
        drive_delete_empty_folder="Delete the empty folder {place}",
        drive_delete_folder="Delete the folder {place} and everything in it",
        drive_delete_file_without_copy="Delete the file {place} without keeping a copy",
        drive_delete_folder_without_copy=(
            "Delete the folder {place} and everything in it, without keeping a copy"
        ),
        drive_trash_item="{place} ({files} file(s))",
        drive_trash_unknown="local copy {id}",
        drive_restore="Put {item} back in its drive, replacing nothing",
        drive_purge="Erase for good the local copy of {item}",
        assistant_reminder_label="Reminder for your coding sessions",
        handoff_label="Handoff note for your next coding session",
        note_label="“{title}” ({id})",
        reminder_close_summary="Mark the assistant reminder {label} done",
        reminder_stop_summary="Stop the repeating assistant reminder {label} for good",
        reminder_delete_summary="Delete the assistant reminder {label} for good",
        handoff_delete_summary="Delete the handoff note {path}",
        task_label="Scheduled task",
        task_update_label="Change the scheduled task",
        task_delete_summary="Delete the scheduled task {label} for good",
        task_allow_jobs_summary=(
            "Allow the task {label} to start coding jobs by itself on: {repos} ({limit} per "
            "run at most, for what its own request asks)"
        ),
        task_forbid_jobs_summary="Take back from the task {label} the right to start jobs",
        task_all_repos="all your repositories",
        task_job_started='🛠️ Job {job} started by the task: "{title}" on {repo}',
        security_bump_title="Security: {packages}",
        security_bump_summary=(
            "Start the security upgrade of {repo}'s dependencies (to the fixed versions "
            "OSV.dev gives)"
        ),
        morning_briefing_title="Morning briefing",
        evening_recap_title="Evening recap",
        lock_door_summary='Lock the door "{name}" (Nuki)',
        unlock_door_summary='Unlock the door "{name}" (Nuki)',
        car_default_name="the car",
        car_lock_summary="Lock {name}",
        car_heating_start_summary="Start the heating of {name} for {minutes} min",
        car_heating_stop_summary="Stop the heating of {name}",
        unlatch_door_summary='Open the door "{name}": unlock it and pull the latch (Nuki)',
        camera_event_file="event",
        camera_video_file="video",
        camera_on_summary=(
            "Netatmo: turn on monitoring of the camera {camera}; it detects and records "
            "events again"
        ),
        camera_off_summary=(
            "Netatmo: turn off monitoring of the camera {camera}; no detection, alert or "
            "recording until it is turned back on"
        ),
        pet_feed_summary=(
            "PetKit feeder{device}: dispense {portions} portion(s) of food now, on top of the"
            " planned meals"
        ),
        pet_clean_summary=(
            "PetKit litter box{device}: start a cleaning cycle now (it turns and empties the "
            "waste into the bin)"
        ),
        pet_alert_title="Pet supplies",
        pet_litter_name="Litter box",
        pet_feeder_name="Feeder",
        pet_litter_low="🐱 {name}: {level}% of litter left, time to add some.",
        pet_litter_low_no_level="🐱 {name}: the litter is low, time to add some.",
        pet_food_low="🍽️ {name}: {level}% of food left, time to refill it.",
        pet_food_low_no_level="🍽️ {name}: the food is low, time to refill it.",
        pet_bin_full="🗑️ {name}: the waste bin is full, it needs emptying{again}.",
        pet_bin_again=" (reminder)",
        activity_alert_title="Outdoor",
        activity_alert_label="Activity alert",
        activity_alert_resume_label="Activity alert back on",
        activity_alert_forecast=(
            "{icon} {activity} · {where}, {day} {start}–{end}: {facts}. (alert no. {id})"
        ),
        activity_alert_now=(
            "{icon} {activity} · {where}, now: {facts}, measured at {time} by {station}. "
            "(alert no. {id})"
        ),
        activity_alert_wind="{knots} kn {direction}",
        activity_alert_gusts="gusts {gusts} kn",
        activity_alert_waves="waves {waves} m, period {period} s",
        activity_alert_temperature="{low} to {high} °C",
        activity_alert_rain="rain {rain}%",
        activity_alert_wind_kmh="wind {wind} km/h",
        activity_alert_distance="{km} km away",
        activity_alert_home="home",
        activity_alert_today="today",
        activity_alert_tomorrow="tomorrow",
        activity_alert_weekdays=(
            "Monday",
            "Tuesday",
            "Wednesday",
            "Thursday",
            "Friday",
            "Saturday",
            "Sunday",
        ),
        activity_names={},
        departure_title="Leaving home",
        departure_header="🏠 You left, but:",
        departure_no_fix="I can't do anything about it from here.",
        departure_unreadable="⚠️ I couldn't read {what}.",
        departure_lock="the lock",
        departure_lights="the lights",
        departure_speaker="the speaker",
        departure_tv="the TV",
        departure_apple="the Apple TV and the HomePods",
        departure_ha="Home Assistant",
        departure_door_open='🚪 The door of "{name}" was left open.',
        departure_not_locked='🔓 "{name}" is not locked.',
        departure_not_locked_ask='🔓 "{name}" is not locked: ask me to lock it.',
        departure_lock_fix='Lock "{name}"',
        departure_lights_on="💡 {count} light(s) on: {names}.",
        departure_and_more=" and {count} more",
        departure_lights_fix="Turn off the lights",
        departure_light_fix='Turn off "{name}"',
        departure_speaker_playing="🔊 The speaker is still playing.",
        departure_speaker_fix="Put the speaker in standby",
        departure_tv_on="📽️ The {name} is still on{app}.",
        departure_tv_fix="Turn off the {name}",
        departure_apple_tv_on='📺 The Apple TV "{name}" is on{app}.',
        departure_apple_tv_fix='Turn off the Apple TV "{name}"',
        departure_homepod_playing='🔈 The HomePod "{name}" is still playing.',
        departure_homepod_fix='Pause the HomePod "{name}"',
        departure_player_playing='🔊 "{name}" is still playing.',
        departure_player_fix='Pause "{name}"',
        car_left_title="Leaving the car",
        car_left_header="🚗 You left {name}, but:",
        car_left_unreadable="⚠️ I couldn't read the car.",
        car_left_silent=(
            "📡 {name} has sent nothing since you left it (no network?): I don't know "
            "whether it is locked."
        ),
        car_left_not_locked="🔓 {name} is not locked.",
        car_left_open="🚪 Open: {parts}.",
        car_left_windows="🪟 Window(s) open: {parts}.",
        car_parts={
            "frontLeft": "front left",
            "frontRight": "front right",
            "rearLeft": "rear left",
            "rearRight": "rear right",
            "trunk": "trunk",
            "bonnet": "bonnet",
            "sunRoof": "sunroof",
            "sunRoofRear": "rear sunroof",
            "roofCover": "roof cover",
        },
        hosting_server_summary="{provider}: {what} on the server {server}",
        hosting_project_summary="{provider}: {what} “{project}” on the server {server}",
        hosting_actions={
            "restart_project": "restart",
            "start_project": "start",
            "stop_project": "stop",
            "update_project": "update (pull and recreate)",
            "restart_server": "restart the whole server",
            "snapshot_replacing": "take a snapshot (it replaces the previous one)",
            "snapshot_kept": "take a snapshot (kept, and billed, until you delete it)",
            "deploy_project": "deploy the Docker project",
        },
        hosting_deploy_summary="{head};{warning} compose: {compose}",
        hosting_deploy_warning=" ⚠️ {risks};",
        hosting_risky={
            "privileged": "privileged",
            "host_network": "the host's network",
            "host_pid": "the host's processes",
            "cap_add": "added capabilities",
            "docker_socket": "the Docker socket",
            "host_folder": "a folder of the host mounted",
        },
        open_data_summary="Ask {source}: {tool} {arguments}, then go on",
        grocery_product="“{name}” ({id})",
        grocery_add_summary="{vendor}: add {quantity} × {product} to the cart",
        grocery_quantity_summary="{vendor}: set {product} to {quantity} in the cart",
        grocery_remove_summary="{vendor}: remove {product} from the cart",
        grocery_store_summary="{vendor}: switch to the store {store}",
        job_on_repo=" on {repo}",
        job_start_summary='Start the job "{title}"{where}: {request}',
        job_ask_summary="Tell job {job}: {message}",
        job_stop_summary="Stop job {job}",
        job_label="Job {id}",
        job_news_title="Coding jobs",
        job_head='🛠️ Job {id} "{title}"',
        job_idle_head='🛠️ Job {id} "{title}" waits for your answer',
        job_done_head='✅ Job {id} "{title}" is done',
        job_failed_head='❌ Job {id} "{title}" failed',
        job_stopped_head='⏹️ Job {id} "{title}" stopped',
        job_reply_head='💬 Job {id} "{title}"',
        job_unfinished_head='⚠️ Job {id} "{title}" stopped without finishing',
        job_silent_head='⚠️ Job {id} "{title}" stopped without a word',
        job_gone="⚠️ The runner no longer knows this session: job closed. Start it again if needed.",
        job_call_refused="⛔ Call to {tool} refused: nobody watches the run.",
        job_evaluation="Evaluation: {result}. {explanation}",
        job_budget_reached="💸 The session's budget is reached: the job is paused.",
        review_title="Nightly review of {day}",
        review_pull_request="🌙 {title}: a pull request to read",
        coder_permission_title="Claude Code asks",
        coder_permission_where=", {folder}",
        coder_permission_question="🔐 Claude (code{where}) asks: {tool}",
        coder_permission_summary="Allow Claude Code{where}: {tool} {detail}",
        coder_permission_in_app="🔐 Claude (code{where}) waits for your go in the Claude "
        "app: {tool}.",
        coder_permission_timeout="⏱️ No answer: the request stays open in the Claude app.",
        coder_session_name='"{title}"',
        coder_session_ended_head="💬 Session {session} finished its turn",
        coder_session_answer_here="(Answer it here or in the Claude app.)",
        coder_session_answer_in_app="(Answer it in the Claude app.)",
        coder_session_ask_summary='Tell the coder\'s session "{session}": {message}',
        coder_restarted_head="🔄 The coder container restarted around {time}",
        coder_restarted_cut="It cut:\n{sessions}\nStart them again from the Claude app: "
        "one message is enough for them to go on.",
        coder_sessions_down_head="⚠️ The coder container stopped answering",
        coder_sessions_down="I no longer see its sessions.",
        withings_login_done="Withings is connected, you can close this page.",
        withings_login_cancelled="Withings login cancelled.",
        withings_login_failed="The Withings login did not go through: ask for a new link.",
        guide_session_name="Session {n}",
        guide_circuit_name="Circuit {n}",
        guide_save_summary="Save the guide “{title}” in the guides app",
        workout_session_summary="Note in the workout history: {guide}, {session}, {day} {time}",
        meal_add_summary="Note in the food journal: {moment}, {day} {time}: {text}",
        meal_estimate_summary="Estimate meal {id} of the food journal: {protein} g protein, "
        "{kcal} kcal",
    ),
    "fr": Strings(
        name="French",
        fallback_reply="Désolé, je n'ai pas réussi à terminer cette demande.",
        stopped_reply="Je m'arrête là : trop d'étapes pour une seule demande. Dis "
        "« continue » et je reprends où j'en étais.",
        subscription_no_file="Je ne peux pas lire un fichier envoyé avec l'abonnement "
        "Claude seul : il faut une clé d'API Anthropic (LLM_API_KEY).",
        subscription_unavailable="L'abonnement Claude ne peut pas répondre pour l'instant "
        "(limite d'usage ou erreur), et aucune clé d'API ne prend le relais. Réessaie "
        "plus tard.",
        closing_words=frozenset(
            "non merci beaucoup c'est tout bon rien d'autre stop ok d'accord ça ira parfait "
            "super nickel top cool au revoir pour moi".split()
        ),
        briefing_request="Fais-moi le briefing du matin",
        recap_request="Fais-moi le récap du soir",
        briefing_phrases='"le briefing", "mon point du matin", "ma journée"',
        recap_phrases='"le récap", "le point du soir", "ma soirée"',
        detail_offer='"Tu veux le détail pour {spot} ?"',
        number_examples="8h20, 13 nœuds, 1,5 m",
        leave_example='"pars à huit heures vingt"',
        waiting_header="En attente de ton accord (« oui », ou « oui sauf 2 ») :",
        plan_summary="Plan : {plan}",
        search_summary="Chercher sur le web « {query} » et reprendre",
        open_page_summary="Ouvrir la page {url} et reprendre avec ce qu'elle dit",
        connector_write_summary="{label}{warning} : {tool} {arguments}",
        may_destroy=" (peut supprimer ou écraser)",
        written_line="Écrit : {summary}",
        chat_detail_offer='"Tu veux le détail ?"',
        document_title="Document",
        filled_suffix="rempli",
        drawing_name="schéma",
        animation_name="animation",
        image_name="image",
        video_name="vidéo",
        exercise_steps=("départ", "arrivée"),
        icloud_page_title="Connexion iCloud",
        icloud_page_intro="Mot de passe de l'identifiant Apple {apple_id} (pas un mot de "
        "passe d'application). Il va à Apple et n'est pas gardé.",
        icloud_page_button="Se connecter",
        icloud_link_invalid="Ce lien iCloud est inconnu ou expiré : redemande-en un à {assistant}.",
        icloud_page_failed="La connexion iCloud n'a pas abouti (mot de passe refusé ou lien "
        "expiré) : redemande un lien à {assistant}.",
        icloud_page_connected="iCloud est reconnecté, tu peux fermer cette page.",
        icloud_page_code_sent="Apple a envoyé un code à 6 chiffres sur tes appareils : "
        "donne-le à {assistant} dans la conversation (valable 10 minutes). Tu peux "
        "fermer cette page.",
        icloud_page_too_long="Requête trop longue.",
        remember_summary="Retenir « {fact} »",
        forget_summary="Oublier ce que je retiens sur « {words} »",
        procedure_summary="Retenir la démarche",
        remember_phrases='"retiens que", "souviens-toi", "note que je"',
        mail_headline="« {subject} » de {sender}",
        draft_headline="« {subject} » à {to}",
        mail_flag_summary="Signaler le mail {headline} ({account})",
        mail_create_folder_summary="Créer le dossier de mails « {name} » ({account})",
        mail_move_summary=(
            "Ranger dans le dossier « {folder} » ({target}) le mail de {source} {headline}"
        ),
        draft_update_summary=(
            "Modifier le brouillon de {account} {headline} : {what} (l'ancien va à la corbeille)"
        ),
        draft_delete_summary=(
            "Supprimer le brouillon de {account} {headline} (il va à la corbeille)"
        ),
        draft_change_recipients="{field} : {value}",
        draft_nobody="personne",
        draft_change_subject="objet : {subject}",
        draft_change_body="nouveau texte : {text}",
        draft_change_attach="joindre {files}",
        draft_change_remove="retirer {files}",
        draft_no_change="rien ne change",
        calendar_add_summary=(
            "Ajouter au calendrier « {title} », du {start} au {end}{where}{notes}"
        ),
        calendar_where=", à {location}",
        calendar_notes=" (notes : {notes})",
        draft_line="Brouillon enregistré : {to}, « {subject} »{files}",
        draft_files=", pièces jointes : {files}",
        draft_check=(
            "Fichiers joints après lecture d'un contenu écrit par d'autres ({files}) : "
            "vérifie les destinataires avant d'envoyer."
        ),
        chat_stopped=(
            "Je redémarre et je n'ai pas fini de répondre à ce message : renvoie-le-moi "
            "dans une minute."
        ),
        chat_file_unreadable=(
            "Je ne peux pas récupérer ce fichier : PDF, images, texte, vocaux et fichiers "
            "bureautiques seulement, {megabytes} Mo max."
        ),
        chat_voice_unclear="Je n'ai pas réussi à comprendre ce vocal, tu peux me l'écrire ?",
        chat_still_working=(
            "⏳ Toujours sur ta demande ({minutes} min). Je reviens vers toi dès que c'est fini."
        ),
        chat_reminders_not_created=(
            "Je ne peux pas créer de rappel sur ton téléphone depuis ce chat, demande-le à "
            "la voix : {titles}."
        ),
        chat_choice_expired="Celui-ci est trop ancien pour moi : redemande-moi.",
        waiting_in_poll="🕒 *En attente de ton accord*, choisis ci-dessous 👇",
        poll_name="Je fais lesquels ? Coche, puis Valider",
        poll_validate="✅ Valider",
        poll_cancel="❌ Annuler",
        poll_see_above="{number}. → détail n°{number} ci-dessus",
        poll_cancelled="Annulé, je ne fais rien de cette liste.",
        poll_cancelled_note="Annulé.",
        poll_nothing_ticked="Rien de coché : coche ce que je fais, puis Valider.",
        go_done="✅ {summary}{note}",
        go_failed="❌ {summary} : {error}",
        go_note=" ({note})",
        whatsapp_mark_read_summary="Marquer comme lus sur WhatsApp les messages de : {names}",
        voice_prompt=(
            "Message vocal à mon assistant : rappelle-moi demain, ce soir, la semaine prochaine."
        ),
        progress_waiting="en attente",
        progress_late="plus long que prévu, {minutes} min",
        progress_share="~{percent} % ({minutes} min sur ~{estimate})",
        progress_item="{label} : {state}",
        reminder_create_summary="Créer le rappel « {title} »{where}{when}{notes}",
        reminder_update_summary="Modifier le rappel {reminder} : {what}",
        reminder_complete_summary="Cocher le rappel {reminder}",
        reminder_named="« {title} » ({list})",
        reminder_in_list=" dans {list}",
        reminder_in_minutes="{minutes} min après ton accord",
        reminder_due="pour le {when}",
        reminder_change_title="titre « {title} »",
        reminder_change_notes="notes : {notes}",
        device_ring_summary="Faire sonner « {name} » ({model}{whose})",
        device_owner=", de {owner}",
        drive_place="{drive} : {path}",
        drive_renamed=" sous le nom « {name} »",
        drive_create_folder="Créer le dossier {place}",
        drive_copy="Copier {source} dans {target}{renamed}",
        drive_move="Déplacer {source} dans {target}{renamed}",
        drive_copy_folder="Copier le dossier {source} dans {target}{renamed}",
        drive_move_folder="Déplacer le dossier {source} dans {target}{renamed}",
        drive_save="Enregistrer « {name} » dans {place}",
        drive_delete_file="Supprimer le fichier {place}",
        drive_delete_empty_folder="Supprimer le dossier vide {place}",
        drive_delete_folder="Supprimer le dossier {place} et tout son contenu",
        drive_delete_file_without_copy="Supprimer le fichier {place} sans en garder de copie",
        drive_delete_folder_without_copy=(
            "Supprimer le dossier {place} et tout son contenu, sans en garder de copie"
        ),
        drive_trash_item="{place} ({files} fichier(s))",
        drive_trash_unknown="copie locale {id}",
        drive_restore="Remettre {item} dans son drive, sans rien remplacer",
        drive_purge="Effacer pour de bon la copie locale de {item}",
        assistant_reminder_label="Rappel pour tes sessions de code",
        handoff_label="Note de passation pour ta prochaine session de code",
        note_label="« {title} » ({id})",
        reminder_close_summary="Acquitter le rappel de l'assistant de code {label}",
        reminder_stop_summary="Arrêter pour de bon le rappel répété {label}",
        reminder_delete_summary="Supprimer pour de bon le rappel de l'assistant de code {label}",
        handoff_delete_summary="Supprimer la note de passation {path}",
        task_label="Tâche planifiée",
        task_update_label="Modifier la tâche planifiée",
        task_delete_summary="Supprimer pour de bon la tâche planifiée {label}",
        task_allow_jobs_summary=(
            "Autoriser la tâche {label} à lancer elle-même des jobs de code sur : {repos} "
            "({limit} par exécution au plus, pour ce que sa demande prévoit)"
        ),
        task_forbid_jobs_summary="Retirer à la tâche {label} le droit de lancer des jobs",
        task_all_repos="tous tes dépôts",
        task_job_started="🛠️ Job {job} lancé par la tâche : « {title} » sur {repo}",
        security_bump_title="Sécurité : {packages}",
        security_bump_summary=(
            "Lancer la montée de sécurité des dépendances de {repo} (versions corrigées "
            "données par OSV.dev)"
        ),
        morning_briefing_title="Briefing du matin",
        evening_recap_title="Récap du soir",
        lock_door_summary="Verrouiller la porte « {name} » (Nuki)",
        unlock_door_summary="Déverrouiller la porte « {name} » (Nuki)",
        car_default_name="la voiture",
        car_lock_summary="Verrouiller {name}",
        car_heating_start_summary="Allumer le chauffage de {name} pendant {minutes} min",
        car_heating_stop_summary="Arrêter le chauffage de {name}",
        unlatch_door_summary="Ouvrir la porte « {name} » : déverrouiller et tirer le pêne (Nuki)",
        camera_event_file="événement",
        camera_video_file="vidéo",
        camera_on_summary=(
            "Netatmo : activer la surveillance de la caméra {camera} ; elle détecte et "
            "enregistre de nouveau les événements"
        ),
        camera_off_summary=(
            "Netatmo : couper la surveillance de la caméra {camera} ; plus aucune détection, "
            "alerte ni enregistrement jusqu'à ce qu'elle soit réactivée"
        ),
        pet_feed_summary=(
            "Distributeur PetKit{device} : donner maintenant {portions} portion(s) de "
            "croquettes, en plus des repas prévus"
        ),
        pet_clean_summary=(
            "Litière PetKit{device} : lancer maintenant un cycle de nettoyage (elle tourne et"
            " vide les déjections dans le bac)"
        ),
        pet_alert_title="Animaux",
        pet_litter_name="Litière",
        pet_feeder_name="Distributeur",
        pet_litter_low="🐱 {name} : plus que {level} % de litière, pense à en remettre.",
        pet_litter_low_no_level="🐱 {name} : la litière est basse, pense à en remettre.",
        pet_food_low="🍽️ {name} : plus que {level} % de croquettes, pense à le remplir.",
        pet_food_low_no_level="🍽️ {name} : la réserve de croquettes est basse, pense à la remplir.",
        pet_bin_full="🗑️ {name} : le bac à déchets est plein, il faut le vider{again}.",
        pet_bin_again=" (rappel)",
        activity_alert_title="Plein air",
        activity_alert_label="Alerte activité",
        activity_alert_resume_label="Alerte activité réactivée",
        activity_alert_forecast=(
            "{icon} {activity} · {where}, {day} {start}–{end} : {facts}. (alerte n°{id})"
        ),
        activity_alert_now=(
            "{icon} {activity} · {where}, maintenant : {facts}, mesuré à {time} par {station}. "
            "(alerte n°{id})"
        ),
        activity_alert_wind="{knots} nds {direction}",
        activity_alert_gusts="rafales {gusts} nds",
        activity_alert_waves="vagues {waves} m, période {period} s",
        activity_alert_temperature="{low} à {high} °C",
        activity_alert_rain="pluie {rain} %",
        activity_alert_wind_kmh="vent {wind} km/h",
        activity_alert_distance="à {km} km",
        activity_alert_home="maison",
        activity_alert_today="aujourd'hui",
        activity_alert_tomorrow="demain",
        activity_alert_weekdays=(
            "lundi",
            "mardi",
            "mercredi",
            "jeudi",
            "vendredi",
            "samedi",
            "dimanche",
        ),
        activity_names={
            "sailing": "voile",
            "cycling": "vélo",
            "running": "course à pied",
            "hiking": "randonnée",
            "skiing": "ski",
            "climbing": "escalade",
            "outdoors": "dehors",
        },
        departure_title="Départ",
        departure_header="🏠 Tu es parti, mais :",
        departure_no_fix="Je ne peux rien y faire d'ici.",
        departure_unreadable="⚠️ Je n'ai pas pu lire {what}.",
        departure_lock="la serrure",
        departure_lights="les lumières",
        departure_speaker="l'enceinte",
        departure_tv="la télé",
        departure_apple="l'Apple TV et les HomePods",
        departure_ha="Home Assistant",
        departure_door_open="🚪 La porte de « {name} » est restée ouverte.",
        departure_not_locked="🔓 « {name} » n'est pas fermée à clé.",
        departure_not_locked_ask="🔓 « {name} » n'est pas fermée à clé : demande-moi de la fermer.",
        departure_lock_fix="Fermer « {name} » à clé",
        departure_lights_on="💡 {count} lumière(s) allumée(s) : {names}.",
        departure_and_more=" et {count} autres",
        departure_lights_fix="Éteindre les lumières",
        departure_light_fix="Éteindre « {name} »",
        departure_speaker_playing="🔊 L'enceinte joue encore.",
        departure_speaker_fix="Mettre l'enceinte en veille",
        departure_tv_on="📽️ Encore en marche : {name}{app}.",
        departure_tv_fix="Éteindre : {name}",
        departure_apple_tv_on="📺 L'Apple TV « {name} » est allumée{app}.",
        departure_apple_tv_fix="Éteindre l'Apple TV « {name} »",
        departure_homepod_playing="🔈 Le HomePod « {name} » joue encore.",
        departure_homepod_fix="Mettre le HomePod « {name} » en pause",
        departure_player_playing="🔊 « {name} » joue encore.",
        departure_player_fix="Mettre « {name} » en pause",
        car_left_title="En quittant la voiture",
        car_left_header="🚗 Tu as quitté {name}, mais :",
        car_left_unreadable="⚠️ Je n'ai pas pu lire la voiture.",
        car_left_silent=(
            "📡 {name} n'a rien envoyé depuis que tu l'as quittée (pas de réseau ?) : je ne "
            "sais pas si elle est verrouillée."
        ),
        car_left_not_locked="🔓 {name} n'est pas verrouillée.",
        car_left_open="🚪 Ouvert : {parts}.",
        car_left_windows="🪟 Fenêtre(s) ouverte(s) : {parts}.",
        car_parts={
            "frontLeft": "avant gauche",
            "frontRight": "avant droite",
            "rearLeft": "arrière gauche",
            "rearRight": "arrière droite",
            "trunk": "coffre",
            "bonnet": "capot",
            "sunRoof": "toit ouvrant",
            "sunRoofRear": "toit ouvrant arrière",
            "roofCover": "rideau du toit",
        },
        hosting_server_summary="{provider} : {what} sur le serveur {server}",
        hosting_project_summary="{provider} : {what} « {project} » sur le serveur {server}",
        hosting_actions={
            "restart_project": "redémarrer",
            "start_project": "démarrer",
            "stop_project": "arrêter",
            "update_project": "mettre à jour (pull et recréer)",
            "restart_server": "redémarrer tout le serveur",
            "snapshot_replacing": "prendre un snapshot (remplace le précédent)",
            "snapshot_kept": "prendre un snapshot (gardé, et facturé, jusqu'à sa suppression)",
            "deploy_project": "déployer le projet Docker",
        },
        hosting_deploy_summary="{head} ;{warning} compose : {compose}",
        hosting_deploy_warning=" ⚠️ {risks} ;",
        hosting_risky={
            "privileged": "privileged",
            "host_network": "réseau de l'hôte",
            "host_pid": "processus de l'hôte",
            "cap_add": "capacités ajoutées",
            "docker_socket": "socket Docker",
            "host_folder": "dossier de l'hôte monté",
        },
        open_data_summary="Interroger {source} : {tool} {arguments}, puis reprendre",
        grocery_product="« {name} » ({id})",
        grocery_add_summary="{vendor} : ajouter {quantity} × {product} au panier",
        grocery_quantity_summary="{vendor} : mettre {product} à {quantity} dans le panier",
        grocery_remove_summary="{vendor} : retirer {product} du panier",
        grocery_store_summary="{vendor} : passer au magasin {store}",
        job_on_repo=" sur {repo}",
        job_start_summary="Lancer le job « {title} »{where} : {request}",
        job_ask_summary="Dire au job {job} : {message}",
        job_stop_summary="Arrêter le job {job}",
        job_label="Job {id}",
        job_news_title="Jobs de code",
        job_head="🛠️ Job {id} « {title} »",
        job_idle_head="🛠️ Job {id} « {title} » attend ta réponse",
        job_done_head="✅ Job {id} « {title} » terminé",
        job_failed_head="❌ Job {id} « {title} » en échec",
        job_stopped_head="⏹️ Job {id} « {title} » arrêté",
        job_reply_head="💬 Job {id} « {title} »",
        job_unfinished_head="⚠️ Job {id} « {title} » s'est arrêté sans finir",
        job_silent_head="⚠️ Job {id} « {title} » s'est arrêté sans rien dire",
        job_gone="⚠️ Le runner ne connaît plus cette session : job fermé. Relance-le si besoin.",
        job_call_refused="⛔ Appel {tool} refusé : personne ne surveille.",
        job_evaluation="Évaluation : {result}. {explanation}",
        job_budget_reached="💸 Budget de la session atteint : le job est en pause.",
        review_title="Revue de la nuit du {day}",
        review_pull_request="🌙 {title} : une PR à relire",
        coder_permission_title="Claude Code demande",
        coder_permission_where=", {folder}",
        coder_permission_question="🔐 Claude (code{where}) demande : {tool}",
        coder_permission_summary="Autoriser Claude Code{where} : {tool} {detail}",
        coder_permission_in_app="🔐 Claude (code{where}) attend ton accord dans l'app "
        "Claude : {tool}.",
        coder_permission_timeout="⏱️ Pas de réponse : la demande reste ouverte dans l'app Claude.",
        coder_session_name="« {title} »",
        coder_session_ended_head="💬 La session {session} a fini son tour",
        coder_session_answer_here="(Réponds-lui ici ou dans l'app Claude.)",
        coder_session_answer_in_app="(Réponds-lui dans l'app Claude.)",
        coder_session_ask_summary="Dire à la session « {session} » du coder : {message}",
        coder_restarted_head="🔄 Le container coder a redémarré vers {time}",
        coder_restarted_cut="Il a coupé :\n{sessions}\nRelance-les depuis l'app Claude : "
        "un message suffit pour qu'elles reprennent.",
        coder_sessions_down_head="⚠️ Le container coder ne répond plus",
        coder_sessions_down="Je ne vois plus ses sessions.",
        withings_login_done="Withings est connecté, tu peux fermer cette page.",
        withings_login_cancelled="Connexion Withings annulée.",
        withings_login_failed="La connexion Withings n'a pas abouti : redemande un lien.",
        guide_session_name="Séance {n}",
        guide_circuit_name="Circuit {n}",
        guide_save_summary="Enregistrer le guide « {title} » dans l'appli des guides",
        workout_session_summary="Noter dans l'historique des séances : {guide}, {session}, "
        "{day} {time}",
        meal_add_summary="Noter dans le journal alimentaire : {moment}, {day} {time} : {text}",
        meal_estimate_summary="Estimer le repas {id} du journal : {protein} g de protéines, "
        "{kcal} kcal",
    ),
}


def strings(language: str) -> Strings:
    return LANGUAGES.get(language, LANGUAGES["en"])
