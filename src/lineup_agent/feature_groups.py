"""Everything Lineup can do, in the ten groups the setup offers them in: the setup page
(scripts/setup_web.py), the terminal wizard's menu (scripts/setup.py) and the hub's list of
what is still to connect (``GET /hub/v1/to-connect``, docs/hub-api.md §2.6) all read it.

An ``Item`` is one thing the user turns on. One that needs no secret turns on at once
(``on``: the settings it writes). One that needs an account, a key or a login (``connect``:
the settings that are there once it is connected) does not hold the setup up: its key goes
into ``WANTED_FEATURES``, and the app lists it as still to connect until one of those
settings is set.

Every optional feature of the hub (``hub_features.FEATURES``) belongs to exactly one item,
and every category of the site's catalogue (docs/features.md) to one group, or to
``BUILT_IN`` when nothing in it is a choice; tests/test_feature_groups.py keeps them so.

Standard library only: the wizard and the setup page import it before anything is installed.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass, field

# The published app's push relay, free, for every hub without an APNs key of its own:
# HUB_PUSH_RELAY_URL's default (hub_relay.py, docs/hub.md#push-notifications).
DEFAULT_PUSH_RELAY_URL = "https://lineup-agent.tech/relay/v1"


@dataclass(frozen=True)
class Item:
    key: str
    label: dict[str, str]
    # The hub_features.FEATURES names it turns on.
    hub: tuple[str, ...] = ()
    # Written when chosen: settings that need no secret.
    on: dict[str, str] = field(default_factory=dict)
    # Written when not chosen while what it requires is: a setting that is on by default.
    off: dict[str, str] = field(default_factory=dict)
    # Set once it is connected (any of them); empty: nothing to connect.
    connect: tuple[str, ...] = ()
    # Other items it needs, chosen with it.
    requires: tuple[str, ...] = ()
    # Chosen unless the user says otherwise.
    default: bool = False
    # The setup page's Lineup chat: always on there, the page pairs the app.
    fixed: bool = False
    # An optional part of the image (EXTRAS) it needs.
    extra: str | None = None
    # The file of compose/ that runs it, by its name (scripts/setup.py, add_file).
    compose: str | None = None
    # The terminal wizard's menu entry that sets it up (scripts/setup.py, FEATURES).
    wizard: str | None = None
    # Its page in docs/.
    doc: str = ""


@dataclass(frozen=True)
class Group:
    key: str
    emoji: str
    label: dict[str, str]
    items: tuple[Item, ...]
    # The site catalogue's categories (docs/features.md) it holds.
    categories: tuple[str, ...]


def _l(en: str, fr: str, es: str, zh: str) -> dict[str, str]:
    return {"en": en, "fr": fr, "es": es, "zh": zh}


GROUPS: tuple[Group, ...] = (
    Group(
        "learns",
        "🧠",
        _l(
            "What it learns from you",
            "Ce qu'il apprend de vous",
            "Lo que aprende de ti",
            "它从你身上学到的",
        ),
        (
            Item(
                "memory",
                _l("Its memory of you", "Sa mémoire de vous", "Su memoria de ti", "它对你的记忆"),
                hub=("portrait",),
                off={"MEMORY_STORE": "off"},
                default=True,
                wizard="memory",
                doc="memory.md",
            ),
            Item(
                "dreams",
                _l("Night dreams", "Rêves de la nuit", "Sueños de la noche", "夜间梦境"),
                hub=("dreams",),
                on={"DREAMS_ENABLED": "true"},
                default=True,
                wizard="night",
                doc="dreams.md",
            ),
            Item(
                "foresight",
                _l(
                    "Habits, ideas and a portrait",
                    "Habitudes, idées et portrait",
                    "Costumbres, ideas y un retrato",
                    "习惯、想法和画像",
                ),
                hub=("foresight",),
                on={"FORESIGHT_ENABLED": "true"},
                requires=("dreams",),
                default=True,
                wizard="night",
                doc="foresight.md",
            ),
            Item(
                "autonomy",
                _l(
                    "Standing approvals",
                    "Accords permanents",
                    "Autorizaciones permanentes",
                    "长期授权",
                ),
                hub=("autonomy",),
                on={"STANDING_APPROVALS": "true"},
                default=True,
                wizard="autonomy",
                doc="standing-approvals.md",
            ),
            # The notes on this server: nothing to connect. A notes repository to sync
            # with is an option of its own (the wizard's question, the page's detail).
            Item(
                "kb",
                _l(
                    "Your notes (knowledge base)",
                    "Vos notes (base de connaissances)",
                    "Tus notas (base de conocimiento)",
                    "你的笔记（知识库）",
                ),
                hub=("kb",),
                compose="kb",
                default=True,
                wizard="knowledge",
                doc="knowledge.md",
            ),
            Item(
                "memory_notes",
                _l(
                    "Its memory filed by subject",
                    "Sa mémoire rangée par sujet",
                    "Su memoria, ordenada por temas",
                    "它的记忆，按主题归类",
                ),
                hub=("memory_notes",),
                on={"MEMORY_NOTES": "true"},
                requires=("kb",),
                default=True,
                wizard="memory-notes",
                doc="memory-notes.md",
            ),
        ),
        ("learns", "memory"),
    ),
    Group(
        "talk",
        "💬",
        _l("Where to talk to it", "Où lui parler", "Dónde hablarle", "在哪里和它聊天"),
        (
            Item(
                "lineup",
                _l("The Lineup app", "L'app Lineup", "La app Lineup", "Lineup App"),
                hub=("chat", "requests"),
                default=True,
                fixed=True,
                wizard="hub",
                doc="hub.md",
            ),
            Item(
                "push",
                _l(
                    "The app's notifications",
                    "Les notifications de l'app",
                    "Las notificaciones de la app",
                    "App 通知",
                ),
                hub=("push",),
                # On by default, through the published app's relay: nothing to connect.
                off={"HUB_PUSH": "off"},
                default=True,
                wizard="hub",
                doc="hub.md",
            ),
            Item(
                "whatsapp",
                _l("WhatsApp", "WhatsApp", "WhatsApp", "WhatsApp"),
                hub=("whatsapp",),
                connect=("WHATSAPP_CHAT_ID",),
                wizard="whatsapp",
                doc="chat.md",
            ),
            Item(
                "telegram",
                _l("Telegram", "Telegram", "Telegram", "Telegram"),
                hub=("telegram",),
                connect=("TELEGRAM_BOT_TOKEN",),
                wizard="telegram",
                doc="chat.md",
            ),
            Item(
                "ntfy",
                _l(
                    "Push notifications (ntfy)",
                    "Notifications push (ntfy)",
                    "Notificaciones push (ntfy)",
                    "推送通知（ntfy）",
                ),
                hub=("ntfy",),
                connect=("NTFY_URL",),
                wizard="push",
                doc="setup.md",
            ),
            Item(
                "voice",
                _l(
                    "Voice messages understood",
                    "Messages vocaux compris",
                    "Entiende los mensajes de voz",
                    "听懂语音消息",
                ),
                hub=("voice_messages",),
                on={"WHISPER_MODEL": "small"},
                extra="voice",
                wizard="voice",
                doc="chat.md",
            ),
            Item(
                "voice_replies",
                _l(
                    "Spoken replies (ElevenLabs)",
                    "Réponses vocales (ElevenLabs)",
                    "Respuestas habladas (ElevenLabs)",
                    "语音回复（ElevenLabs）",
                ),
                hub=("voice_replies",),
                connect=("ELEVENLABS_API_KEY",),
                requires=("voice",),
                wizard="voice",
                doc="chat.md",
            ),
        ),
        ("talk", "app"),
    ),
    Group(
        "mail_calendar",
        "✉️",
        _l("Mail and calendar", "Mails et agenda", "Correo y agenda", "邮件和日历"),
        (
            Item(
                "mail",
                _l(
                    "Mail, new mail and follow-ups",
                    "Mails, nouveaux mails et relances",
                    "Correo, correos nuevos y seguimientos",
                    "邮件、新邮件和跟进",
                ),
                hub=("mail_realtime", "followups", "mail_folders", "mail_automations", "mail_send"),
                connect=("MAIL_ACCOUNTS",),
                wizard="mail",
                doc="mail-calendar.md",
            ),
            Item(
                "calendar",
                _l(
                    "Calendar and birthdays",
                    "Agenda et anniversaires",
                    "Agenda y cumpleaños",
                    "日历和生日",
                ),
                hub=("accounts",),
                connect=("CALDAV_URL",),
                wizard="calendar",
                doc="mail-calendar.md",
            ),
            Item(
                "apple",
                _l(
                    "Apple Reminders, Notes and Find My",
                    "Rappels, Notes et Localiser d'Apple",
                    "Recordatorios, Notas y Buscar de Apple",
                    "Apple 提醒事项、备忘录和查找",
                ),
                hub=("icloud",),
                connect=("ICLOUD_APPLE_ID",),
                wizard="apple",
                doc="apple.md",
            ),
        ),
        ("mail", "apps"),
    ),
    Group(
        "files",
        "📁",
        _l(
            "Files and documents",
            "Fichiers et documents",
            "Archivos y documentos",
            "文件和文档",
        ),
        (
            Item(
                "drives",
                _l(
                    "Your drives",
                    "Vos espaces de stockage",
                    "Tus espacios de almacenamiento",
                    "你的云盘和存储",
                ),
                hub=("drives",),
                connect=("DRIVES",),
                wizard="drives",
                doc="drives.md",
            ),
            Item(
                "pictures",
                _l(
                    "Pictures and clips made for you",
                    "Images et clips créés pour vous",
                    "Imágenes y clips hechos para ti",
                    "为你生成的图片和短片",
                ),
                hub=("pictures",),
                connect=("GENERATION_GEMINI_API_KEY", "GENERATION_OPENAI_API_KEY"),
                wizard="documents",
                doc="documents.md",
            ),
        ),
        ("files",),
    ),
    Group(
        "home_car",
        "🏠",
        _l("Home and car", "Maison et voiture", "Casa y coche", "家和车"),
        (
            Item(
                "devices",
                _l(
                    "Lights, lock, TV, speaker, pets",
                    "Lumières, serrure, télé, enceinte, animaux",
                    "Luces, cerradura, tele, altavoz, mascotas",
                    "灯、门锁、电视、音箱、宠物",
                ),
                hub=("home_devices",),
                connect=(
                    "HUE_BRIDGE_URL",
                    "NUKI_API_TOKEN",
                    "NETATMO_REFRESH_TOKEN",
                    "PETKIT_USERNAME",
                    "DEVIALET_URL",
                    "ANDROID_TV_HOST",
                    "APPLE_DEVICES",
                ),
                wizard="devices",
                doc="home-devices.md",
            ),
            Item(
                "home_assistant",
                _l("Home Assistant", "Home Assistant", "Home Assistant", "Home Assistant"),
                hub=("home_assistant",),
                connect=("HA_TOKEN",),
                wizard="home-assistant",
                doc="setup.md",
            ),
            Item(
                "cameras",
                _l("Cameras", "Caméras", "Cámaras", "摄像头"),
                hub=("cameras",),
                connect=("CAMERAS_RTSP", "AQARA_TOKEN"),
                wizard="devices",
                doc="home-devices.md",
            ),
            Item(
                "router",
                _l(
                    "Who is home (the router)",
                    "Qui est à la maison (la box)",
                    "Quién está en casa (el router)",
                    "谁在家（路由器）",
                ),
                hub=("router", "leaving_home_wifi"),
                connect=("ROUTER_PROVIDER",),
                wizard="devices",
                doc="home-devices.md",
            ),
            Item(
                "sentinel",
                _l(
                    "The home sentinel",
                    "La sentinelle de la maison",
                    "El centinela de la casa",
                    "家中哨兵",
                ),
                hub=("sentinel",),
                on={"SENTINEL": "true"},
                wizard="sentinel",
                doc="home-devices.md",
            ),
            Item(
                "leaving_home",
                _l(
                    "The home checked when you leave",
                    "La maison vérifiée quand vous partez",
                    "La casa revisada cuando sales",
                    "出门时检查家里",
                ),
                hub=("leaving_home",),
                on={"DEPARTURE_ON_LEAVING_HOME": "true"},
                requires=("location", "departure"),
                wizard="location",
                doc="home-devices.md",
            ),
            Item(
                "car",
                _l("The car", "La voiture", "El coche", "汽车"),
                hub=("car",),
                connect=("CAR_REFRESH_TOKEN",),
                wizard="devices",
                doc="home-devices.md",
            ),
        ),
        ("home", "car"),
    ),
    Group(
        "health_outdoors",
        "🏃",
        _l(
            "Health, sport, outdoors",
            "Santé, sport, dehors",
            "Salud, deporte, aire libre",
            "健康、运动、户外",
        ),
        (
            Item(
                "guides",
                _l(
                    "Workouts, recipes and guides",
                    "Séances, recettes et guides",
                    "Entrenamientos, recetas y guías",
                    "训练、食谱和指南",
                ),
                hub=("guides",),
                on={"GUIDES_ENABLED": "true"},
                default=True,
                wizard="guides",
                doc="guides.md",
            ),
            Item(
                "meals",
                _l("Food journal", "Journal alimentaire", "Diario de comidas", "饮食日志"),
                hub=("meals",),
                on={"MEALS_ENABLED": "true"},
                wizard="meals",
                doc="meals.md",
            ),
            Item(
                "goals",
                _l(
                    "Goals and activity",
                    "Objectifs et activité",
                    "Objetivos y actividad",
                    "目标与活动",
                ),
                hub=("goals",),
                on={"GOALS_ENABLED": "true"},
                wizard="goals",
                doc="goals.md",
            ),
            Item(
                "apple_health",
                _l("Apple Health", "Apple Santé", "Apple Salud", "苹果健康"),
                hub=("apple_health",),
                on={"APPLE_HEALTH_ENABLED": "true"},
                wizard="apple-health",
                doc="apple-health.md",
            ),
            Item(
                "projects",
                _l("Projects", "Projets", "Proyectos", "项目"),
                hub=("projects",),
                on={"PROJECTS_ENABLED": "true"},
                wizard="projects",
                doc="projects.md",
            ),
            Item(
                "workouts",
                _l(
                    "Withings: weight, sleep, workouts",
                    "Withings : poids, sommeil, séances",
                    "Withings: peso, sueño, entrenamientos",
                    "Withings：体重、睡眠、训练",
                ),
                hub=("workouts",),
                connect=("WITHINGS_CLIENT_ID",),
                wizard="health",
                doc="health.md",
            ),
            Item(
                "outdoor",
                _l(
                    "Wind, surf and weather windows",
                    "Vent, surf et créneaux météo",
                    "Viento, surf y ventanas de buen tiempo",
                    "风、浪和适宜天气时段",
                ),
                hub=("outdoor",),
                connect=("OUTDOOR_ACTIVITIES",),
                wizard="outdoor",
                doc="outdoor.md",
            ),
        ),
        ("health", "outdoors"),
    ),
    Group(
        "places",
        "📍",
        _l("Places", "Lieux", "Lugares", "地点"),
        (
            Item(
                "location",
                _l("Where you are", "Où vous êtes", "Dónde estás", "你在哪里"),
                hub=("location",),
                on={"LOCATION_ENABLED": "true"},
                wizard="location",
                doc="location.md",
            ),
            Item(
                "place_names",
                _l(
                    "Streets and towns named",
                    "Rues et villes nommées",
                    "Calles y ciudades con nombre",
                    "街道和城镇名称",
                ),
                hub=("place_names",),
                on={"LOCATION_PLACE_NAMES": "true"},
                requires=("location",),
                wizard="location",
                doc="location.md",
            ),
            Item(
                "departure",
                _l(
                    "The check before you leave",
                    "Le point avant de partir",
                    "La revisión antes de salir",
                    "出门前检查",
                ),
                hub=("departure_check",),
                off={"DEPARTURE_CHECK": "false"},
                default=True,
                doc="home-devices.md",
            ),
        ),
        ("places",),
    ),
    Group(
        "work_code",
        "💻",
        _l("Work and code", "Travail et code", "Trabajo y código", "工作和代码"),
        (
            Item(
                "github",
                _l(
                    "Reminders, handoffs and tasks (GitHub)",
                    "Rappels, passations et tâches (GitHub)",
                    "Recordatorios, handoffs y tareas (GitHub)",
                    "提醒、交接和任务（GitHub）",
                ),
                hub=("reminders", "handoffs", "tasks"),
                connect=("NOTES_REPO",),
                wizard="github",
                doc="tasks.md",
            ),
            Item(
                "dev",
                _l("Dev activity", "Activité de dev", "Actividad de desarrollo", "开发动态"),
                hub=("dev",),
                on={"HUB_DEV": "true"},
                requires=("github",),
                wizard="dev",
                doc="dev-activity.md",
            ),
            Item(
                "sessions",
                _l("Coding sessions", "Sessions de code", "Sesiones de código", "编程会话"),
                hub=("sessions",),
                on={"HUB_SESSIONS": "true"},
                wizard="sessions",
                doc="sessions.md",
            ),
            Item(
                "signing",
                _l(
                    "Handoffs that run by themselves",
                    "Passations qui se lancent seules",
                    "Handoffs que se ejecutan solos",
                    "自动运行的交接",
                ),
                hub=("handoff_signing",),
                on={"HUB_SIGNING": "true"},
                requires=("github",),
                wizard="signing",
                doc="hub.md",
            ),
            Item(
                "wake",
                _l(
                    "Wake your computers",
                    "Réveiller vos ordinateurs",
                    "Despertar tus ordenadores",
                    "唤醒你的电脑",
                ),
                hub=("wake",),
                connect=("WAKE_DEVICES",),
                wizard="wake",
                doc="wake.md",
            ),
            Item(
                "jobs",
                _l("Coding jobs", "Tâches de code", "Trabajos de código", "编程任务"),
                hub=("jobs",),
                connect=("JOBS_RUNNER",),
                wizard="jobs",
                doc="jobs.md",
            ),
            Item(
                "hosting",
                _l("Your servers", "Vos serveurs", "Tus servidores", "你的服务器"),
                hub=("hosting",),
                connect=("HOSTING_API_TOKEN",),
                wizard="hosting",
                doc="hosting.md",
            ),
        ),
        ("code", "tasks"),
    ),
    Group(
        "money",
        "💶",
        _l("Money", "Argent", "Dinero", "财务"),
        (
            Item(
                "investments",
                _l(
                    "Investments (Trade Republic)",
                    "Placements (Trade Republic)",
                    "Inversiones (Trade Republic)",
                    "投资（Trade Republic）",
                ),
                hub=("investments",),
                connect=("TRADE_REPUBLIC_PHONE",),
                wizard="investments",
                doc="investments.md",
            ),
            Item(
                "startup_reviews",
                _l(
                    "Startup reviews",
                    "Analyses de startups",
                    "Análisis de startups",
                    "初创公司分析",
                ),
                hub=("startup_reviews",),
                on={"STARTUP_REVIEWS_ENABLED": "true"},
                wizard="startups",
                doc="startup-reviews.md",
            ),
            # A bank, an accounting or a rental tool, through the service's own MCP server.
            Item(
                "connectors",
                _l(
                    "Connectors (MCP): your bank, your tools",
                    "Connecteurs (MCP) : votre banque, vos outils",
                    "Conectores (MCP): tu banco, tus herramientas",
                    "连接器（MCP）：你的银行和工具",
                ),
                hub=("connectors",),
                connect=("MCP_SERVERS",),
                doc="connectors.md",
            ),
        ),
        ("money",),
    ),
    Group(
        "web_browser",
        "🌐",
        _l("The web", "Le web", "La web", "网络"),
        (
            Item(
                "web_pages",
                _l(
                    "Public web pages read",
                    "Pages web publiques lues",
                    "Lectura de páginas web públicas",
                    "阅读公开网页",
                ),
                hub=("web_pages",),
                off={"WEB_PAGES_ENABLED": "false"},
                default=True,
                wizard="web",
                doc="web.md",
            ),
            Item(
                "watches",
                _l(
                    "Watches: searches and prices followed",
                    "Veilles : recherches et prix suivis",
                    "Seguimientos: búsquedas y precios seguidos",
                    "关注：搜索和价格跟踪",
                ),
                hub=("watches",),
                on={"WATCHES_ENABLED": "true"},
                wizard="watches",
                doc="watches.md",
            ),
            Item(
                "investigations",
                _l("Investigations", "Enquêtes", "Investigaciones", "调查"),
                hub=("investigations",),
                on={"INVESTIGATIONS_ENABLED": "true"},
                wizard="web",
                doc="web.md",
            ),
            Item(
                "browser",
                _l(
                    "A remote browser",
                    "Un navigateur à distance",
                    "Un navegador remoto",
                    "远程浏览器",
                ),
                # Logins filled from the phone's passwords or a vault (password_fill.py).
                hub=("browser", "password_fill", "vault_bitwarden", "vault_onepassword"),
                connect=("BROWSER_CDP_HOST",),
                wizard="browser",
                doc="browser.md",
            ),
        ),
        ("web",),
    ),
)
# Categories of the catalogue with nothing to choose: always there.
BUILT_IN = ("security", "hosting")

ITEMS: dict[str, Item] = {item.key: item for group in GROUPS for item in group.items}
GROUP_OF: dict[str, Group] = {item.key: group for group in GROUPS for item in group.items}
# The item each hub feature belongs to (hub_features.FEATURES names), for the app's list.
ITEM_OF_HUB: dict[str, Item] = {name: item for item in ITEMS.values() for name in item.hub}
# Values that mean "not set" for a setting read as text.
UNSET = {"", "off", "false", "0", "none", "[]"}


def defaults() -> list[str]:
    return [key for key, item in ITEMS.items() if item.default]


def with_requirements(chosen: Iterable[str]) -> list[str]:
    """The items chosen and every item they need, in the catalogue's order."""
    picked: set[str] = set()
    stack = [key for key in chosen if key in ITEMS]
    while stack:
        key = stack.pop()
        if key not in picked:
            picked.add(key)
            stack.extend(ITEMS[key].requires)
    return [key for key in ITEMS if key in picked]


def connected(item: Item, value: Callable[[str], object]) -> bool:
    """Whether one of the settings that come with a connection is set; ``value`` reads a
    setting by its name (from .env's text, or from Settings)."""
    for name in item.connect:
        found = value(name)
        if isinstance(found, str):
            if found.strip().lower() not in UNSET:
                return True
        elif found:
            return True
    return False


def wanted(raw: str | Iterable[str]) -> list[str]:
    """``WANTED_FEATURES`` as item keys: known ones, each once, in the catalogue's order."""
    names = raw.split(",") if isinstance(raw, str) else list(raw)
    given = {name.strip() for name in names}
    return [key for key in ITEMS if key in given and ITEMS[key].connect]


def still_to_connect(raw: str | Iterable[str], value: Callable[[str], object]) -> list[Item]:
    """The items chosen at setup that are not connected yet."""
    return [ITEMS[key] for key in wanted(raw) if not connected(ITEMS[key], value)]
