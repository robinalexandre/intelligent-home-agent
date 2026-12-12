"""The hub's optional features (docs/hub-api.md §2.5): one list, ``FEATURES``, read by
``GET /about`` (what the app shows), ``GET /features`` and ``PUT /features/{name}`` (what
the user turns off and on again from the app).

A feature is on when the server is set up for it and the user did not turn it off. Its
setting in ``.env`` is the default; a switch made in the app is kept in
``<HUB_DIR>/features.json`` and wins over it, at startup too. Turning a feature off hides it
from the app and answers its routes ``404``; its data stays where it is, so turning it on
again brings everything back.

A new feature the app checks for adds one ``Feature`` to ``FEATURES``. So does a new item of
the setup (``feature_groups.ITEMS``): the app's list shows everything the setup offers.
"""

from __future__ import annotations

import json
import logging
import os
import re
import tempfile
import threading
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from fastapi import APIRouter, FastAPI, Request, Response
from pydantic import SecretStr

from lineup_agent import feature_groups, feature_settings, kb_store, server_bricks
from lineup_agent.config import Settings
from lineup_agent.hub import (
    ROUTE,
    AppDevice,
    HubError,
    invalid,
    not_found,
    read_json,
    request_language,
    respond,
)
from lineup_agent.hub_messages import localize
from lineup_agent.hub_store import iso
from lineup_agent.service_switches import ServiceSwitches
from lineup_agent.vaults import bitwarden_ready, onepassword_ready

log = logging.getLogger(__name__)

FEATURES_FILE = "features.json"
# Always served while the hub is on: they are not features one can turn off. The overview
# (Today, hub_overview.py) is built from what the features on serve, so it needs no switch.
CORE = frozenset({"devices", "settings", "overview"})


@dataclass(frozen=True)
class Feature:
    """One optional feature of the app.

    - ``name``: its name in ``GET /about`` (``also``: other names it lists there).
    - ``setting``: what turns it on in ``.env``. When it names a boolean setting
      (``MEALS_ENABLED``), the app may turn the feature on as well as off, and the switch
      replaces that setting at startup. Otherwise (``NOTES_REPO``) the app may only hide
      it, and only once the server runs it.
    - ``label``: its name for the user, ``{"en", "fr", "es", "zh"}``.
    - ``needs``: what to do on the server when the app cannot turn it on, in the same four.
    - ``about``: what it does, in one short line for the app's list, in the same four; the
      catalogue's line (docs/features.md) said shorter.
    - ``paths``: its routes under ``/hub/v1``, answered ``404`` while it is off; ``*`` is one
      path segment, and a path also covers what is under it.
    - ``requires``: for a boolean setting, whether the rest of what it needs is set, so the
      app may turn it on without a new secret.
    - ``switch``: false when the app has its own place for it (push, ``per_device``), or
      when only the server's ``.env`` may turn it on or off (the hub's handoff signing, and
      for now what the setup offers that the app cannot set yet: Telegram, the drives, the
      connectors…); the app then only sees it, and ``features.json`` never changes it.
    - ``runs``: for a feature of the assistant (dreams, the car): whether it runs with these
      settings; a switch applies at the server's next start. It is in ``GET /about`` only
      when it has a screen (``paths``, the dreams) and its module serves it.
    - ``off``: for such a feature whose setting is not a plain on/off (``CAR_PROVIDER``), the
      settings that turn it off at startup; turned on again, ``.env`` applies.
    - ``service``: where a warden runs the optional services (deploy/hostinger.yml,
      service_switches.py), the one this feature needs: the app's switch asks the warden to
      turn it on or off, and the agent starts again with its settings.
    - ``within``: a screen over another feature's data (the Mails screen over the standing
      approvals): off whenever that feature is.
    - ``via``: features the app turns on that bring this one with them (the requests come
      with the chat).
    - ``not_in_app``: why the app cannot turn it on, in the four languages, when neither a
      switch nor a Configure sheet (feature_settings.CONFIGS) can: what only the server may
      decide, or a container to run next to it.
    """

    name: str
    setting: str
    label: dict[str, str]
    needs: dict[str, str]
    about: dict[str, str]
    paths: tuple[str, ...] = ()
    also: tuple[str, ...] = ()
    requires: Callable[[Settings], bool] | None = None
    switch: bool = True
    per_device: bool = False
    runs: Callable[[Settings], bool] | None = None
    off: dict[str, Any] | None = None
    service: str | None = None
    within: str | None = None
    via: tuple[str, ...] = ()
    not_in_app: dict[str, str] | None = None

    @property
    def set_in(self) -> str:
        """Where the user turns it on and off once it is set up: ``app`` (this list),
        ``device`` (each device's notification settings) or ``server`` (its ``.env``)."""
        if self.switch:
            return "app"
        return "device" if self.per_device else "server"

    @property
    def in_app(self) -> bool:
        """Shown by the app: listed in ``GET /about`` while it runs."""
        return self.runs is None or bool(self.paths)

    @property
    def field(self) -> str | None:
        """The boolean setting the app's switch replaces, if there is one."""
        field = Settings.model_fields.get(self.setting.lower())
        return self.setting.lower() if field is not None and field.annotation is bool else None

    @property
    def names(self) -> tuple[str, ...]:
        return (self.name, *self.also)

    def text(self, words: dict[str, str], language: str) -> str:
        return words.get(language) or words["en"]


def _wizard(en: str, fr: str, es: str, zh: str) -> dict[str, str]:
    return {
        "en": f"{en}: run the setup wizard on the server (python scripts/setup.py).",
        "fr": f"{fr} : lancez l'assistant de configuration sur le serveur "
        "(python scripts/setup.py).",
        "es": f"{es}: ejecuta el asistente de configuración en el servidor "
        "(python scripts/setup.py).",
        "zh": f"{zh}：请在服务器上运行配置向导（python scripts/setup.py）。",
    }


def _about(en: str, fr: str, es: str, zh: str) -> dict[str, str]:
    return {"en": en, "fr": fr, "es": es, "zh": zh}


def _writable_mail(settings: Settings) -> bool:
    return settings.chat_enabled and any(account.write for account in settings.mail_accounts)


def _mail_watch_ready(settings: Settings) -> bool:
    """What main.build_mail_watch needs besides MAIL_REALTIME: a mailbox and a way to tell."""
    reach = settings.tasks_store != "off" and (settings.chat_enabled or bool(settings.ntfy_url))
    return reach and any(account.realtime for account in settings.mail_accounts)


def _sentinel_ready(settings: Settings) -> bool:
    reach = settings.chat_enabled or bool(settings.ntfy_url)
    watched = (
        settings.nuki_api_token is not None
        or settings.netatmo_refresh_token is not None
        or settings.router_enabled
    )
    return reach and watched


def _memory_notes_ready(settings: Settings) -> bool:
    """The memory on, and somewhere to write its notes: this server's (kb_store.py) or a
    notes repository."""
    where = kb_store.on_server(settings) or settings.notes_on
    return where and settings.memory_store != "off"


FEATURES: tuple[Feature, ...] = (
    Feature(
        "push",
        "HUB_PUSH",
        {"en": "Notifications", "fr": "Notifications", "es": "Notificaciones", "zh": "通知"},
        _wizard(
            "Needs HUB_PUSH and its keys",
            "Il faut HUB_PUSH et ses clés",
            "Necesita HUB_PUSH y sus claves",
            "需要 HUB_PUSH 及其密钥",
        ),
        _about(
            "A push when something needs you, with its actions.",
            "Une notification quand quelque chose t'attend, avec ses actions.",
            "Un aviso cuando algo te necesita, con sus acciones.",
            "有事需要你时推送通知，并附上可执行的操作。",
        ),
        switch=False,
        per_device=True,
    ),
    Feature(
        "reminders",
        "NOTES_REPO",
        {"en": "Reminders", "fr": "Rappels", "es": "Recordatorios", "zh": "提醒"},
        _wizard(
            "Needs a notes repository (NOTES_REPO)",
            "Il faut un dépôt de notes (NOTES_REPO)",
            "Necesita un repositorio de notas (NOTES_REPO)",
            "需要一个笔记仓库（NOTES_REPO）",
        ),
        _about(
            "Your reminders, added, snoozed and closed from the app.",
            "Tes rappels, ajoutés, reportés et terminés depuis l'app.",
            "Tus recordatorios: los añades, pospones y cierras desde la app.",
            "在 App 中添加、推迟和完成你的提醒。",
        ),
        paths=("/reminders",),
    ),
    Feature(
        "handoffs",
        "NOTES_REPO",
        {"en": "Handoffs", "fr": "Passations", "es": "Handoffs", "zh": "交接"},
        _wizard(
            "Needs a notes repository (NOTES_REPO)",
            "Il faut un dépôt de notes (NOTES_REPO)",
            "Necesita un repositorio de notas (NOTES_REPO)",
            "需要一个笔记仓库（NOTES_REPO）",
        ),
        _about(
            "Notes to pick a piece of work up on another computer.",
            "Des notes pour reprendre un travail sur un autre ordinateur.",
            "Notas para retomar un trabajo en otro ordenador.",
            "用笔记在另一台电脑上接着做之前的工作。",
        ),
        paths=("/handoffs", "/repos"),
    ),
    Feature(
        "tasks",
        "NOTES_REPO",
        {
            "en": "Assistant tasks",
            "fr": "Tâches de l'assistant",
            "es": "Tareas del asistente",
            "zh": "助手的任务",
        },
        _wizard(
            "Needs a notes repository (NOTES_REPO)",
            "Il faut un dépôt de notes (NOTES_REPO)",
            "Necesita un repositorio de notas (NOTES_REPO)",
            "需要一个笔记仓库（NOTES_REPO）",
        ),
        _about(
            "What the assistant will run by itself, and when.",
            "Ce que l'assistant lancera de lui-même, et quand.",
            "Lo que el asistente hará por su cuenta, y cuándo.",
            "助手会自行执行的事情，以及执行时间。",
        ),
        paths=("/tasks",),
    ),
    Feature(
        "requests",
        # Served with any chat the assistant answers in (hub_assistant.open_assistant): the
        # app's own (HUB_CHAT, on by default), Telegram or WhatsApp. Not one boolean, so the
        # app's switch hides it and never turns HUB_CHAT off.
        "HUB_CHAT, WAHA_URL or TELEGRAM_BOT_TOKEN",
        {
            "en": "Requests to the assistant",
            "fr": "Demandes à l'assistant",
            "es": "Peticiones al asistente",
            "zh": "交给助手的请求",
        },
        _wizard(
            "Needs a chat: the app's (HUB_CHAT), Telegram or WhatsApp",
            "Il faut une discussion : celle de l'app (HUB_CHAT), Telegram ou WhatsApp",
            "Necesita un chat: el de la app (HUB_CHAT), Telegram o WhatsApp",
            "需要一个聊天渠道：App 内聊天（HUB_CHAT）、Telegram 或 WhatsApp",
        ),
        _about(
            "Hand something to the assistant; it answers in your chat.",
            "Confie quelque chose à l'assistant ; il répond dans ta discussion.",
            "Encárgale algo al asistente; te responde en tu chat.",
            "把事情交给助手，它会在你的聊天里回复。",
        ),
        paths=("/assistant/requests",),
        via=("chat", "telegram"),
    ),
    Feature(
        "chat",
        "HUB_CHAT",
        {
            "en": "Chat with the assistant",
            "fr": "Discussion avec l'assistant",
            "es": "Chat con el asistente",
            "zh": "与助手聊天",
        },
        _wizard("Needs HUB_CHAT", "Il faut HUB_CHAT", "Necesita HUB_CHAT", "需要 HUB_CHAT"),
        _about(
            "Write or talk to the assistant right in the app.",
            "Écris ou parle à l'assistant directement dans l'app.",
            "Escribe o habla con el asistente desde la propia app.",
            "直接在 App 里给助手发消息或语音。",
        ),
        paths=("/chat",),
    ),
    Feature(
        "jobs",
        "JOBS_RUNNER",
        {
            "en": "Coding jobs",
            "fr": "Tâches de code",
            "es": "Trabajos de código",
            "zh": "编程任务",
        },
        _wizard(
            "Needs coding jobs (JOBS_RUNNER)",
            "Il faut les tâches de code (JOBS_RUNNER)",
            "Necesita los trabajos de código (JOBS_RUNNER)",
            "需要编程任务（JOBS_RUNNER）",
        ),
        _about(
            "A note or a pull request handed to a coding job.",
            "Une note ou une pull request confiée à une tâche de code.",
            "Una nota o una pull request encargada a un trabajo de código.",
            "把一条笔记或一个拉取请求交给编程任务处理。",
        ),
        paths=("/handoffs/*/assistant", "/handoffs/*/scope"),
        not_in_app=_about(
            "Coding jobs run in a container of their own or at Anthropic, set up on the server "
            "with scripts/jobs_setup.py.",
            "Les tâches de code tournent dans leur propre conteneur ou chez Anthropic, "
            "installés sur le serveur avec scripts/jobs_setup.py.",
            "Los trabajos de código se ejecutan en su propio contenedor o en Anthropic, "
            "instalados en el servidor con scripts/jobs_setup.py.",
            "编程任务在独立容器或 Anthropic 上运行，需在服务器上用 scripts/jobs_setup.py 设置。",
        ),
    ),
    Feature(
        "handoff_signing",
        "HUB_SIGNING",
        {
            "en": "Handoffs that run by themselves",
            "fr": "Passations qui se lancent seules",
            "es": "Handoffs que se ejecutan solos",
            "zh": "自动运行的交接",
        },
        _wizard(
            "Needs a notes repository (NOTES_REPO) and HUB_SIGNING",
            "Il faut un dépôt de notes (NOTES_REPO) et HUB_SIGNING",
            "Necesita un repositorio de notas (NOTES_REPO) y HUB_SIGNING",
            "需要一个笔记仓库（NOTES_REPO）和 HUB_SIGNING",
        ),
        _about(
            "A handoff runs on one of your computers with no one there.",
            "Une passation se lance sur un de tes ordinateurs, sans personne devant.",
            "Un handoff se ejecuta en uno de tus ordenadores sin que nadie esté delante.",
            "交接会在你的某台电脑上自动运行，无需有人在场。",
        ),
        paths=("/handoffs/*/launch", "/handoff-key", "/handoff-trust"),
        requires=lambda s: bool(s.notes_repo or s.notes_dir),
        switch=False,
        not_in_app=_about(
            "A signed note runs on your computers by itself: the server's settings turn "
            "signing on, and each computer allows it there. From the app you can only ask, "
            "so a lost phone never can.",
            "Une note signée se lance seule sur tes ordinateurs : les réglages du serveur "
            "activent la signature, et chaque ordinateur l'autorise lui-même. Depuis l'app, "
            "tu peux seulement le demander, pour qu'un téléphone perdu ne le puisse jamais.",
            "Una nota firmada se ejecuta sola en tus ordenadores: los ajustes del servidor "
            "activan la firma, y cada ordenador lo autoriza él mismo. Desde la app solo "
            "puedes pedirlo, para que un teléfono perdido nunca pueda.",
            "签名的笔记会在你的电脑上自动运行：由服务器设置开启签名，并由每台电脑自行允许。"
            "在应用中你只能发出请求，因此丢失的手机永远无法开启。",
        ),
    ),
    Feature(
        "wake",
        "WAKE_DEVICES",
        {
            "en": "Wake your computers",
            "fr": "Réveiller tes ordinateurs",
            "es": "Despertar tus ordenadores",
            "zh": "唤醒你的电脑",
        },
        _wizard(
            "Needs the computers to wake (WAKE_DEVICES)",
            "Il faut les ordinateurs à réveiller (WAKE_DEVICES)",
            "Necesita los ordenadores que despertar (WAKE_DEVICES)",
            "需要要唤醒的电脑（WAKE_DEVICES）",
        ),
        _about(
            "A computer at home is woken when a handoff or its browser waits for it.",
            "Un ordinateur à la maison est réveillé quand une passation ou son navigateur "
            "l'attend.",
            "Un ordenador en casa se despierta cuando un handoff o su navegador lo espera.",
            "有交接或其浏览器在等待时，唤醒家里的电脑。",
        ),
        runs=lambda s: bool(s.wake_devices),
        off={"wake_devices": []},
    ),
    Feature(
        "kb",
        "KB_URL",
        {
            "en": "Knowledge base",
            "fr": "Base de connaissances",
            "es": "Base de conocimiento",
            "zh": "知识库",
        },
        _wizard(
            "Needs the kb service (compose/kb.yml, KB_URL)",
            "Il faut le service kb (compose/kb.yml, KB_URL)",
            "Necesita el servicio kb (compose/kb.yml, KB_URL)",
            "需要 kb 服务（compose/kb.yml，KB_URL）",
        ),
        _about(
            "Your notes, searched and drawn as a map.",
            "Tes notes, cherchées et dessinées en carte.",
            "Tus notas, con búsqueda y dibujadas como un mapa.",
            "你的笔记，可搜索，并绘成一张地图。",
        ),
        paths=("/kb",),
        also=("knowledge",),
        not_in_app=_about(
            "The knowledge base is a container next to the agent (compose/kb.yml), added on "
            "the server.",
            "La base de connaissances est un conteneur à côté de l'agent (compose/kb.yml), "
            "ajouté sur le serveur.",
            "La base de conocimiento es un contenedor junto al agente (compose/kb.yml), "
            "añadido en el servidor.",
            "知识库是与助手并行运行的容器（compose/kb.yml），需在服务器上添加。",
        ),
    ),
    Feature(
        "guides",
        "GUIDES_ENABLED",
        {
            "en": "Workouts and recipes",
            "fr": "Séances et recettes",
            "es": "Entrenamientos y recetas",
            "zh": "训练和食谱",
        },
        _wizard(
            "Needs GUIDES_ENABLED",
            "Il faut GUIDES_ENABLED",
            "Necesita GUIDES_ENABLED",
            "需要 GUIDES_ENABLED",
        ),
        _about(
            "Workout programmes, recipes and guides to follow.",
            "Programmes de sport, recettes et guides à suivre.",
            "Programas de entrenamiento, recetas y guías para seguir.",
            "可照着做的训练计划、食谱和指南。",
        ),
        paths=("/guides", "/logs", "/exercises", "/workouts", "/images"),
    ),
    Feature(
        "meals",
        "MEALS_ENABLED",
        {
            "en": "Food journal",
            "fr": "Journal alimentaire",
            "es": "Diario de comidas",
            "zh": "饮食日志",
        },
        _wizard(
            "Needs MEALS_ENABLED",
            "Il faut MEALS_ENABLED",
            "Necesita MEALS_ENABLED",
            "需要 MEALS_ENABLED",
        ),
        _about(
            "Meals noted with a photo or a few words, and the day's totals.",
            "Tes repas notés d'une photo ou de quelques mots, et le total du jour.",
            "Tus comidas, anotadas con una foto o unas palabras, y el total del día.",
            "用一张照片或几句话记下每餐，并汇总当天的总量。",
        ),
        paths=("/meals", "/meal-photos"),
    ),
    Feature(
        "goals",
        "GOALS_ENABLED",
        {
            "en": "Goals and activity",
            "fr": "Objectifs et activité",
            "es": "Objetivos y actividad",
            "zh": "目标与活动",
        },
        _wizard(
            "Needs GOALS_ENABLED",
            "Il faut GOALS_ENABLED",
            "Necesita GOALS_ENABLED",
            "需要 GOALS_ENABLED",
        ),
        _about(
            "A few long-term goals, and this week's activity at a glance.",
            "Quelques objectifs à long terme, et ton activité de la semaine en un coup d'œil.",
            "Unos pocos objetivos a largo plazo y tu actividad de la semana de un vistazo.",
            "几个长期目标，以及一眼看清的本周活动。",
        ),
        paths=("/goals", "/activity"),
    ),
    Feature(
        "apple_health",
        "APPLE_HEALTH_ENABLED",
        {"en": "Apple Health", "fr": "Apple Santé", "es": "Apple Salud", "zh": "苹果健康"},
        _wizard(
            "Needs APPLE_HEALTH_ENABLED",
            "Il faut APPLE_HEALTH_ENABLED",
            "Necesita APPLE_HEALTH_ENABLED",
            "需要 APPLE_HEALTH_ENABLED",
        ),
        _about(
            "Steps, workouts, sleep and more from Apple Health, sent to this server only.",
            "Pas, séances, sommeil et plus depuis Apple Santé, envoyés à ce serveur seulement.",
            "Pasos, entrenamientos, sueño y más desde Apple Salud, enviados solo a este servidor.",
            "来自苹果健康的步数、训练、睡眠等数据，只发送到这台服务器。",
        ),
        paths=("/health",),
        requires=lambda s: s.hub_enabled,
    ),
    Feature(
        "projects",
        "PROJECTS_ENABLED",
        {"en": "Projects", "fr": "Projets", "es": "Proyectos", "zh": "项目"},
        _wizard(
            "Needs PROJECTS_ENABLED",
            "Il faut PROJECTS_ENABLED",
            "Necesita PROJECTS_ENABLED",
            "需要 PROJECTS_ENABLED",
        ),
        _about(
            "Plan any long task in dated steps: you validate, each step becomes a reminder.",
            "Planifie une longue tâche en étapes datées : tu valides, chaque étape est un rappel.",
            "Planifica una tarea larga en pasos con fecha: tú validas y cada paso es un aviso.",
            "把长期任务拆成带日期的步骤：你确认后，每一步都会成为提醒。",
        ),
        paths=("/projects",),
    ),
    Feature(
        "watches",
        "WATCHES_ENABLED",
        {"en": "Watches", "fr": "Veilles", "es": "Seguimientos", "zh": "关注"},
        _wizard(
            "Needs WATCHES_ENABLED",
            "Il faut WATCHES_ENABLED",
            "Necesita WATCHES_ENABLED",
            "需要 WATCHES_ENABLED",
        ),
        _about(
            "A search or a price followed across sites; told only when it changes.",
            "Une recherche ou un prix suivi sur plusieurs sites ; dit seulement quand ça bouge.",
            "Una búsqueda o un precio seguido en varios sitios; avisado solo cuando cambia.",
            "在多个网站关注一个搜索或价格；只在有变化时告诉你。",
        ),
        paths=("/watches",),
    ),
    Feature(
        "location",
        "LOCATION_ENABLED",
        {
            "en": "Location and places",
            "fr": "Position et lieux",
            "es": "Ubicación y lugares",
            "zh": "位置和地点",
        },
        _wizard(
            "Needs LOCATION_ENABLED",
            "Il faut LOCATION_ENABLED",
            "Necesita LOCATION_ENABLED",
            "需要 LOCATION_ENABLED",
        ),
        _about(
            "Where you are, your places and what waits for one.",
            "Où tu es, tes lieux et ce qui attend que tu y sois.",
            "Dónde estás, tus lugares y lo que espera a que llegues a uno.",
            "你在哪里、你的地点，以及等你到达某处时要做的事。",
        ),
        paths=("/location",),
    ),
    Feature(
        "sessions",
        "HUB_SESSIONS",
        {
            "en": "Coding sessions",
            "fr": "Sessions de code",
            "es": "Sesiones de código",
            "zh": "编程会话",
        },
        _wizard(
            "Needs HUB_SESSIONS",
            "Il faut HUB_SESSIONS",
            "Necesita HUB_SESSIONS",
            "需要 HUB_SESSIONS",
        ),
        _about(
            "Your coding sessions from every computer, read and searched.",
            "Tes sessions de code de chaque ordinateur, lues et cherchées.",
            "Tus sesiones de código de todos tus ordenadores, para leerlas y buscar en ellas.",
            "来自每台电脑的编程会话，可阅读和搜索。",
        ),
        paths=("/sessions",),
        # Talking to a session and starting one from the app (hub_sessions_remote.py),
        # each computer turned on in the app and on the computer itself; with the dev
        # activity, a PR's or a run's failure offered to its session (hub_session_drafts.py).
        also=("sessions_remote", "dev_to_session"),
    ),
    Feature(
        "dev",
        "HUB_DEV",
        {
            "en": "Dev activity",
            "fr": "Activité de dev",
            "es": "Actividad de desarrollo",
            "zh": "开发动态",
        },
        _wizard(
            "Needs HUB_DEV, a notes repository (NOTES_REPO) and GITHUB_TOKEN",
            "Il faut HUB_DEV, un dépôt de notes (NOTES_REPO) et GITHUB_TOKEN",
            "Necesita HUB_DEV, un repositorio de notas (NOTES_REPO) y GITHUB_TOKEN",
            "需要 HUB_DEV、一个笔记仓库（NOTES_REPO）和 GITHUB_TOKEN",
        ),
        _about(
            "Pull requests, reviews and pipeline runs that need you.",
            "Les pull requests, revues et pipelines qui t'attendent.",
            "Las pull requests, revisiones y pipelines que te esperan.",
            "等你处理的拉取请求、审查和流水线。",
        ),
        paths=("/dev", "/github"),
        requires=lambda s: bool(s.github_token and (s.notes_repo or s.notes_dir)),
        # A GitHub PR's changed files read for the app's diff view (hub_pr_files.py), and
        # its conversation and the actions taken in it (hub_pr_actions.py), and the
        # deployments waiting for the user's review (hub_deployments.py).
        also=("dev_pr_files", "dev_pr_actions", "dev_deployments"),
    ),
    Feature(
        "autonomy",
        "STANDING_APPROVALS",
        {
            "en": "Standing approvals",
            "fr": "Accords permanents",
            "es": "Autorizaciones permanentes",
            "zh": "长期授权",
        },
        _wizard(
            "Needs STANDING_APPROVALS",
            "Il faut STANDING_APPROVALS",
            "Necesita STANDING_APPROVALS",
            "需要 STANDING_APPROVALS",
        ),
        _about(
            "Small jobs the assistant may do without asking you.",
            "Les petites actions que l'assistant peut faire sans te demander.",
            "Las pequeñas tareas que el asistente puede hacer sin preguntarte.",
            "助手无需问你就能做的小事。",
        ),
        paths=("/autonomy",),
    ),
    Feature(
        "followups",
        "FOLLOW_UPS",
        {
            "en": "Email follow-ups",
            "fr": "Relances d'e-mails",
            "es": "Seguimiento de correos",
            "zh": "邮件跟进",
        },
        _wizard(
            "Needs a mailbox with write access and a chat",
            "Il faut une boîte mail en écriture et une discussion",
            "Necesita un buzón con permiso de escritura y un chat",
            "需要一个可写入的邮箱和一个聊天渠道",
        ),
        _about(
            "An email you sent with no reply gets a follow-up on your tap.",
            "Un mail envoyé resté sans réponse est relancé d'un tap.",
            "Un correo que enviaste y sigue sin respuesta se reenvía con un toque.",
            "发出后没有回音的邮件，轻点一下即可跟进。",
        ),
        paths=("/followups",),
        requires=_writable_mail,
    ),
    Feature(
        "mail_folders",
        "MAIL_FOLDER_SUGGESTIONS",
        {
            "en": "Folder suggestions for emails",
            "fr": "Suggestions de dossier pour les mails",
            "es": "Carpetas sugeridas para los correos",
            "zh": "邮件文件夹建议",
        },
        _wizard(
            "Needs a mailbox with write access",
            "Il faut une boîte mail en écriture",
            "Necesita un buzón con permiso de escritura",
            "需要一个可写入的邮箱",
        ),
        _about(
            "The email you read gets one of your folders, filed on your tap.",
            "Le mail que tu lis se voit proposer un de tes dossiers, rangé d'un tap.",
            "Al correo que lees se le propone una de tus carpetas; se archiva con un toque.",
            "为你正在读的邮件推荐一个文件夹，轻点一下即可归档。",
        ),
        paths=("/mail",),
        requires=lambda s: any(account.write for account in s.mail_accounts),
    ),
    Feature(
        "mail_automations",
        # A screen over the standing approvals of mail writes: the app may hide it, and it
        # goes with them when they are turned off.
        "STANDING_APPROVALS and a mailbox with write access",
        {
            "en": "Mail automations",
            "fr": "Automatismes des mails",
            "es": "Automatizaciones del correo",
            "zh": "邮件自动处理",
        },
        _wizard(
            "Needs STANDING_APPROVALS and a mailbox with write access",
            "Il faut STANDING_APPROVALS et une boîte mail en écriture",
            "Necesita STANDING_APPROVALS y un buzón con permiso de escritura",
            "需要 STANDING_APPROVALS 和一个可写入的邮箱",
        ),
        _about(
            "What the assistant does to your emails by itself, paused or undone in a tap.",
            "Ce que l'assistant fait seul sur tes mails, mis en pause ou annulé d'un tap.",
            "Lo que el asistente hace solo con tus correos; lo pausas o deshaces con un toque.",
            "助手自动处理你邮件的操作，轻点一下即可暂停或撤销。",
        ),
        paths=("/mail/automations",),
        within="autonomy",
    ),
    Feature(
        "mail_send",
        "MAIL_SEND",
        {
            "en": "Sending emails",
            "fr": "Envoi de mails",
            "es": "Envío de correos",
            "zh": "发送邮件",
        },
        _wizard(
            "Needs a mailbox with write access and an SMTP server",
            "Il faut une boîte mail en écriture et un serveur SMTP",
            "Necesita un buzón con acceso de escritura y un servidor SMTP",
            "需要一个可写入的邮箱和一个 SMTP 服务器",
        ),
        _about(
            "A draft leaves only when you tap Send on that exact email.",
            "Un brouillon ne part que quand tu appuies sur Envoyer pour ce mail précis.",
            "Un borrador solo sale cuando tocas Enviar en ese mismo correo.",
            "只有当你在这封邮件上点按“发送”时，草稿才会发出。",
        ),
        # Turned off in the app, every send still held is cancelled at once
        # (MailOutbox.enabled), so its cancel route has nothing left to stop.
        paths=("/mail/send",),
        requires=lambda s: any(a.write and a.smtp_server for a in s.mail_accounts),
    ),
    Feature(
        "accounts",
        "ACCOUNTS_IN_APP",
        {"en": "Accounts", "fr": "Comptes", "es": "Cuentas", "zh": "账户"},
        _wizard(
            "Needs ACCOUNTS_IN_APP",
            "Il faut ACCOUNTS_IN_APP",
            "Necesita ACCOUNTS_IN_APP",
            "需要 ACCOUNTS_IN_APP",
        ),
        _about(
            "Your mailboxes, calendars and contacts, added and paused from here.",
            "Tes boîtes mail, agendas et contacts, ajoutés et mis en pause d'ici.",
            "Tus buzones, calendarios y contactos, añadidos y pausados desde aquí.",
            "你的邮箱、日历和联系人，在这里添加和暂停。",
        ),
        paths=("/accounts",),
    ),
    Feature(
        "sentinel",
        "SENTINEL",
        {
            "en": "Home sentinel",
            "fr": "Sentinelle de la maison",
            "es": "Centinela de la casa",
            "zh": "家中哨兵",
        },
        _wizard(
            "Needs Netatmo or Nuki and a way to reach you (a chat or ntfy)",
            "Il faut Netatmo ou Nuki et un moyen de vous joindre (une discussion ou ntfy)",
            "Necesita Netatmo o Nuki y una forma de avisarte (un chat o ntfy)",
            "需要 Netatmo 或 Nuki，以及一种联系你的方式（聊天或 ntfy）",
        ),
        _about(
            "An alert for a new device, motion while you're away, a low battery.",
            "Une alerte pour un nouvel appareil, un mouvement en ton absence, une pile faible.",
            "Un aviso por un dispositivo nuevo, movimiento en tu ausencia o una pila baja.",
            "出现新设备、你不在家时有动静或电池电量低时提醒你。",
        ),
        paths=("/sentinel",),
        requires=_sentinel_ready,
        via=("home_devices", "router"),
    ),
    Feature(
        "portrait",
        "MEMORY_STORE or FORESIGHT_ENABLED",
        {
            "en": "What the assistant knows of you",
            "fr": "Ce que l'assistant sait de toi",
            "es": "Lo que el asistente sabe de ti",
            "zh": "助手对你的了解",
        },
        _wizard(
            "Needs the memory (MEMORY_STORE) or foresight (FORESIGHT_ENABLED)",
            "Il faut la mémoire (MEMORY_STORE) ou les prévisions (FORESIGHT_ENABLED)",
            "Necesita la memoria (MEMORY_STORE) o las previsiones (FORESIGHT_ENABLED)",
            "需要记忆（MEMORY_STORE）或预见（FORESIGHT_ENABLED）",
        ),
        _about(
            "What the assistant learned about you, line by line.",
            "Ce que l'assistant a appris de toi, ligne par ligne.",
            "Lo que el asistente ha aprendido de ti, línea a línea.",
            "助手了解到的关于你的事，逐条列出。",
        ),
        paths=("/portrait",),
    ),
    # The assistant's own, switched for the next start. The dreams have a screen too
    # (hub_dreams.py), listed in GET /about while they run.
    Feature(
        "dreams",
        "DREAMS_ENABLED",
        {
            "en": "Night dreams",
            "fr": "Rêves de la nuit",
            "es": "Sueños de la noche",
            "zh": "夜间梦境",
        },
        _wizard(
            "Needs DREAMS_ENABLED",
            "Il faut DREAMS_ENABLED",
            "Necesita DREAMS_ENABLED",
            "需要 DREAMS_ENABLED",
        ),
        _about(
            "Each night it goes over your day and keeps one thought.",
            "Chaque nuit, il repasse ta journée et en garde une pensée.",
            "Cada noche repasa tu día y se queda con una idea.",
            "每晚回顾你的一天，并留下一个想法。",
        ),
        paths=("/dreams",),
        runs=lambda s: s.dreams_enabled,
    ),
    Feature(
        "foresight",
        "FORESIGHT_ENABLED",
        {
            "en": "Foresight and ideas",
            "fr": "Prévisions et idées",
            "es": "Previsiones e ideas",
            "zh": "预见和想法",
        },
        _wizard(
            "Needs the night dreams (DREAMS_ENABLED)",
            "Il faut les rêves (DREAMS_ENABLED)",
            "Necesita los sueños de la noche (DREAMS_ENABLED)",
            "需要夜间梦境（DREAMS_ENABLED）",
        ),
        _about(
            "It guesses your next day and keeps the kinds of guesses that come true.",
            "Il devine ton lendemain et garde les intuitions qui se vérifient.",
            "Adivina cómo será tu día siguiente y se queda con las intuiciones que aciertan.",
            "它会预测你的第二天，并保留那些应验的推测。",
        ),
        requires=lambda s: s.dreams_enabled,
        runs=lambda s: s.foresight_enabled and s.dreams_enabled,
    ),
    Feature(
        "mail_realtime",
        "MAIL_REALTIME",
        {
            "en": "New mail as it arrives",
            "fr": "Nouveaux mails en temps réel",
            "es": "Correo nuevo al momento",
            "zh": "新邮件实时提醒",
        },
        _wizard(
            "Needs a mailbox (MAIL_ACCOUNTS) and a way to reach you (a chat or ntfy)",
            "Il faut une boîte mail (MAIL_ACCOUNTS) et un moyen de vous joindre (une "
            "discussion ou ntfy)",
            "Necesita un buzón (MAIL_ACCOUNTS) y una forma de avisarte (un chat o ntfy)",
            "需要一个邮箱（MAIL_ACCOUNTS）和一种联系你的方式（聊天或 ntfy）",
        ),
        _about(
            "New mail that matters, told within a minute.",
            "Les nouveaux mails importants, signalés dans la minute.",
            "Los correos nuevos importantes, avisados en menos de un minuto.",
            "重要的新邮件，一分钟内告诉你。",
        ),
        requires=_mail_watch_ready,
        runs=lambda s: s.mail_realtime and _mail_watch_ready(s),
    ),
    Feature(
        "memory_notes",
        "MEMORY_NOTES",
        {
            "en": "The assistant's memory on the knowledge map",
            "fr": "La mémoire de l'assistant sur la carte des connaissances",
            "es": "La memoria del asistente en el mapa del conocimiento",
            "zh": "助手的记忆显示在知识地图上",
        },
        _wizard(
            "Needs the knowledge base (compose/kb.yml) and the memory on",
            "Il faut la base de connaissances (compose/kb.yml) et la mémoire",
            "Necesita la base de conocimiento (compose/kb.yml) y la memoria activada",
            "需要知识库（compose/kb.yml）并开启记忆",
        ),
        _about(
            "What it remembers, filed by subject among your notes.",
            "Ce qu'il retient, rangé par sujet parmi tes notes.",
            "Lo que recuerda, ordenado por temas entre tus notas.",
            "它记住的内容，按主题归入你的笔记中。",
        ),
        requires=_memory_notes_ready,
        runs=lambda s: s.memory_notes and _memory_notes_ready(s),
    ),
    Feature(
        "workouts",
        "WITHINGS_CLIENT_ID",
        {
            "en": "Sport sessions from Withings",
            "fr": "Séances de sport Withings",
            "es": "Entrenamientos de Withings",
            "zh": "来自 Withings 的运动记录",
        },
        _wizard(
            "Needs the Withings login",
            "Il faut la connexion Withings",
            "Necesita iniciar sesión en Withings",
            "需要登录 Withings",
        ),
        _about(
            "Your weight, sleep and workouts from Withings.",
            "Ton poids, ton sommeil et tes séances depuis Withings.",
            "Tu peso, tu sueño y tus entrenamientos desde Withings.",
            "来自 Withings 的体重、睡眠和训练数据。",
        ),
        runs=lambda s: bool(s.withings_client_id and s.withings_client_secret),
        off={"withings_client_id": None},
    ),
    Feature(
        "investments",
        "TRADE_REPUBLIC_PHONE",
        {
            "en": "Investments (Trade Republic)",
            "fr": "Placements (Trade Republic)",
            "es": "Inversiones (Trade Republic)",
            "zh": "投资（Trade Republic）",
        },
        _wizard(
            "Needs the Trade Republic login",
            "Il faut la connexion Trade Republic",
            "Necesita iniciar sesión en Trade Republic",
            "需要登录 Trade Republic",
        ),
        _about(
            "Positions, gains and cash, read only.",
            "Positions, plus-values et liquidités, en lecture seule.",
            "Posiciones, plusvalías y efectivo, solo lectura.",
            "持仓、收益和现金，只读。",
        ),
        runs=lambda s: bool(s.trade_republic_phone and s.trade_republic_pin),
        off={"trade_republic_phone": None},
    ),
    Feature(
        "startup_reviews",
        "STARTUP_REVIEWS_ENABLED",
        {
            "en": "Startup reviews",
            "fr": "Analyses de startups",
            "es": "Análisis de startups",
            "zh": "初创公司分析",
        },
        _wizard(
            "Needs STARTUP_REVIEWS_ENABLED and the documents extra",
            "Il faut STARTUP_REVIEWS_ENABLED et l'extra documents",
            "Necesita STARTUP_REVIEWS_ENABLED y el extra documents",
            "需要 STARTUP_REVIEWS_ENABLED 和 documents 扩展",
        ),
        _about(
            "A deal's documents checked on the web: a verdict and a PDF memo.",
            "Les documents d'un dossier vérifiés sur le web : un avis et un mémo PDF.",
            "Los documentos de una operación verificados en la web: veredicto y memorando PDF.",
            "在网上核实项目文件：给出结论和 PDF 备忘录。",
        ),
        runs=lambda s: s.startup_reviews_enabled,
    ),
    Feature(
        "car",
        "CAR_PROVIDER",
        {"en": "Car", "fr": "Voiture", "es": "Coche", "zh": "汽车"},
        _wizard(
            "Needs CAR_PROVIDER and the car's login",
            "Il faut CAR_PROVIDER et la connexion",
            "Necesita CAR_PROVIDER y el inicio de sesión del coche",
            "需要 CAR_PROVIDER 和汽车账号登录",
        ),
        _about(
            "Locked or not, fuel or charge, range and service due.",
            "Verrouillée ou non, carburant ou charge, autonomie et entretien.",
            "Si está cerrado, el combustible o la carga, la autonomía y la próxima revisión.",
            "是否已上锁、油量或电量、续航和保养时间。",
        ),
        runs=lambda s: s.car_enabled,
        off={"car_provider": ""},
    ),
    Feature(
        "cameras",
        "CAMERAS_RTSP",
        {
            "en": "Camera snapshots",
            "fr": "Photos des caméras",
            "es": "Fotos de las cámaras",
            "zh": "摄像头快照",
        },
        _wizard(
            "Needs CAMERAS_RTSP",
            "Il faut CAMERAS_RTSP",
            "Necesita CAMERAS_RTSP",
            "需要 CAMERAS_RTSP",
        ),
        _about(
            "A fresh picture from a camera, with a line describing it.",
            "Une photo prise à l'instant par une caméra, avec une ligne qui la décrit.",
            "Una foto recién tomada por una cámara, con una línea que la describe.",
            "摄像头刚拍下的照片，附一句描述。",
        ),
        runs=lambda s: s.cameras_rtsp is not None,
        off={"cameras_rtsp": None},
    ),
    Feature(
        "router",
        "ROUTER_PROVIDER",
        {
            "en": "Home router (devices on the network)",
            "fr": "Box (appareils du réseau)",
            "es": "Router de casa (dispositivos de la red)",
            "zh": "家用路由器（网络中的设备）",
        },
        _wizard(
            "Needs ROUTER_PROVIDER and its password",
            "Il faut ROUTER_PROVIDER et son mot de passe",
            "Necesita ROUTER_PROVIDER y su contraseña",
            "需要 ROUTER_PROVIDER 及其密码",
        ),
        _about(
            "The devices on your network and who is home.",
            "Les appareils de ton réseau et qui est à la maison.",
            "Los dispositivos de tu red y quién está en casa.",
            "你网络中的设备，以及谁在家。",
        ),
        runs=lambda s: s.router_enabled,
        off={"router_provider": ""},
    ),
    Feature(
        "leaving_home",
        "DEPARTURE_ON_LEAVING_HOME",
        {
            "en": "Check the home when you leave your home zone",
            "fr": "Vérifier la maison quand tu quittes la zone de la maison",
            "es": "Revisar la casa cuando sales de la zona de casa",
            "zh": "离开家附近区域时检查家里",
        },
        _wizard(
            "Needs LOCATION_ENABLED and DEPARTURE_CHECK",
            "Il faut LOCATION_ENABLED et DEPARTURE_CHECK",
            "Necesita LOCATION_ENABLED y DEPARTURE_CHECK",
            "需要 LOCATION_ENABLED 和 DEPARTURE_CHECK",
        ),
        _about(
            "What is still open or on, said as you go.",
            "Ce qui est encore ouvert ou allumé, dit au moment où tu pars.",
            "Lo que sigue abierto o encendido, dicho justo cuando te vas.",
            "你出门时，告诉你还有什么开着。",
        ),
        requires=lambda s: s.location_enabled and s.departure_check,
        runs=lambda s: s.departure_on_leaving_home and s.location_enabled and s.departure_check,
    ),
    Feature(
        "leaving_home_wifi",
        "DEPARTURE_WIFI_MINUTES",
        {
            "en": "Check the home when your phone leaves the Wi-Fi",
            "fr": "Vérifier la maison quand ton téléphone quitte le Wi-Fi",
            "es": "Revisar la casa cuando tu teléfono sale del Wi-Fi",
            "zh": "手机断开 Wi-Fi 时检查家里",
        },
        _wizard(
            "Needs DEPARTURE_WIFI_MINUTES and the router (ROUTER_PROVIDER)",
            "Il faut DEPARTURE_WIFI_MINUTES et la box (ROUTER_PROVIDER)",
            "Necesita DEPARTURE_WIFI_MINUTES y el router (ROUTER_PROVIDER)",
            "需要 DEPARTURE_WIFI_MINUTES 和路由器（ROUTER_PROVIDER）",
        ),
        _about(
            "The same check, started when your phone is gone a few minutes.",
            "La même vérification, quand ton téléphone est parti depuis quelques minutes.",
            "La misma revisión, cuando tu teléfono lleva unos minutos fuera.",
            "同样的检查，在手机离开几分钟后开始。",
        ),
        runs=lambda s: (
            s.departure_wifi_minutes > 0
            and s.router_enabled
            and s.departure_check
            and bool(s.departure_wifi_device.strip() or any(s.router_presence_devices))
        ),
        off={"departure_wifi_minutes": 0},
    ),
    Feature(
        "voice_replies",
        "ELEVENLABS_API_KEY",
        {
            "en": "Spoken replies",
            "fr": "Réponses vocales",
            "es": "Respuestas habladas",
            "zh": "语音回复",
        },
        _wizard(
            "Needs ELEVENLABS_API_KEY",
            "Il faut ELEVENLABS_API_KEY",
            "Necesita ELEVENLABS_API_KEY",
            "需要 ELEVENLABS_API_KEY",
        ),
        _about(
            "A voice message gets a voice note back.",
            "Un message vocal reçoit une réponse vocale.",
            "Un mensaje de voz recibe una nota de voz como respuesta.",
            "发语音消息，就收到语音回复。",
        ),
        runs=lambda s: s.elevenlabs_api_key is not None,
        off={"elevenlabs_api_key": None},
    ),
    Feature(
        "browser",
        "BROWSER_CDP_HOST",
        {
            "en": "Remote browser",
            "fr": "Navigateur à distance",
            "es": "Navegador remoto",
            "zh": "远程浏览器",
        },
        _wizard(
            "Needs the browser container (BROWSER_CDP_HOST)",
            "Il faut le navigateur (BROWSER_CDP_HOST)",
            "Necesita el contenedor del navegador (BROWSER_CDP_HOST)",
            "需要浏览器容器（BROWSER_CDP_HOST）",
        ),
        _about(
            "A real browser it uses on sites behind your login.",
            "Un vrai navigateur pour les sites où tu te connectes.",
            "Un navegador de verdad para los sitios en los que inicias sesión.",
            "一个真正的浏览器，用于需要你登录的网站。",
        ),
        runs=lambda s: bool(s.browser_cdp_host),
        off={"browser_cdp_host": None},
        service="browser",
        not_in_app=_about(
            "The browser is a container next to the agent (compose/browser.yml), added on the "
            "server; on a one-click install, its switch is here.",
            "Le navigateur est un conteneur à côté de l'agent (compose/browser.yml), ajouté "
            "sur le serveur ; sur une installation en un clic, son interrupteur est ici.",
            "El navegador es un contenedor junto al agente (compose/browser.yml), añadido en "
            "el servidor; en una instalación de un clic, su interruptor está aquí.",
            "浏览器是与助手并行运行的容器（compose/browser.yml），需在服务器上添加；一键安装时开关就在这里。",
        ),
    ),
    Feature(
        "password_fill",
        "BROWSER_PASSWORD_FILL",
        {
            "en": "Logins from your passwords",
            "fr": "Connexions depuis tes mots de passe",
            "es": "Inicios de sesión con tus contraseñas",
            "zh": "用你的密码登录",
        },
        _wizard(
            "Needs the remote browser (BROWSER_CDP_HOST)",
            "Il faut le navigateur à distance (BROWSER_CDP_HOST)",
            "Necesita el navegador remoto (BROWSER_CDP_HOST)",
            "需要远程浏览器（BROWSER_CDP_HOST）",
        ),
        _about(
            "Your phone's AutoFill types a login into the remote browser, on the site shown.",
            "Le remplissage auto de ton téléphone tape une connexion sur le site affiché.",
            "El autorrelleno del teléfono escribe un inicio de sesión en el sitio mostrado.",
            "手机的自动填充把登录信息填进远程浏览器，只填在显示的网站上。",
        ),
        paths=("browser/fill",),
        requires=lambda s: bool(s.browser_cdp_host),
    ),
    Feature(
        "vault_bitwarden",
        "BITWARDEN_ENABLED",
        {
            "en": "Bitwarden vault for logins",
            "fr": "Coffre Bitwarden pour les connexions",
            "es": "Bóveda de Bitwarden para iniciar sesión",
            "zh": "用于登录的 Bitwarden 密码库",
        },
        _wizard(
            "Needs the remote browser and a dedicated Bitwarden account",
            "Il faut le navigateur à distance et un compte Bitwarden dédié",
            "Necesita el navegador remoto y una cuenta de Bitwarden dedicada",
            "需要远程浏览器和一个专用的 Bitwarden 账户",
        ),
        _about(
            "Signs in from a dedicated Bitwarden or Vaultwarden vault, unseen by the assistant.",
            "Se connecte depuis un coffre Bitwarden ou Vaultwarden dédié, caché à l'assistant.",
            "Inicia sesión desde una bóveda dedicada de Bitwarden o Vaultwarden, oculta al "
            "asistente.",
            "浏览器从专用的 Bitwarden 或 Vaultwarden 密码库登录，助手看不到任何内容。",
        ),
        requires=lambda s: bool(s.browser_cdp_host) and bitwarden_ready(s),
    ),
    Feature(
        "vault_onepassword",
        "ONEPASSWORD_ENABLED",
        {
            "en": "1Password vault for logins",
            "fr": "Coffre 1Password pour les connexions",
            "es": "Bóveda de 1Password para iniciar sesión",
            "zh": "用于登录的 1Password 密码库",
        },
        _wizard(
            "Needs the remote browser and a 1Password service account",
            "Il faut le navigateur à distance et un compte de service 1Password",
            "Necesita el navegador remoto y una cuenta de servicio de 1Password",
            "需要远程浏览器和一个 1Password 服务账户",
        ),
        _about(
            "Signs in from one dedicated 1Password vault, read-only, unseen by the assistant.",
            "Se connecte depuis un coffre 1Password dédié, en lecture seule, caché à l'assistant.",
            "Inicia sesión desde una bóveda dedicada de 1Password, solo lectura, oculta al "
            "asistente.",
            "浏览器从一个专用的 1Password 密码库只读登录，助手看不到任何内容。",
        ),
        requires=lambda s: bool(s.browser_cdp_host) and onepassword_ready(s),
    ),
    Feature(
        "whatsapp",
        "WAHA_URL",
        {"en": "WhatsApp", "fr": "WhatsApp", "es": "WhatsApp", "zh": "WhatsApp"},
        _wizard(
            "Needs the WhatsApp gateway (WAHA_URL)",
            "Il faut la passerelle WhatsApp (WAHA_URL)",
            "Necesita la pasarela de WhatsApp (WAHA_URL)",
            "需要 WhatsApp 网关（WAHA_URL）",
        ),
        _about(
            "Talk to the assistant on WhatsApp, linked from here by its QR code.",
            "Parle à l'assistant sur WhatsApp, relié d'ici par son code QR.",
            "Habla con el asistente por WhatsApp, vinculado desde aquí con su código QR.",
            "在 WhatsApp 上和助手聊天，在这里扫描二维码即可关联。",
        ),
        runs=lambda s: bool(s.waha_url and s.waha_api_key),
        off={"waha_url": None},
        service="whatsapp",
        not_in_app=_about(
            "WhatsApp goes through a gateway container (compose/waha.yml), added on the "
            "server; on a one-click install, its switch is here.",
            "WhatsApp passe par un conteneur passerelle (compose/waha.yml), ajouté sur le "
            "serveur ; sur une installation en un clic, son interrupteur est ici.",
            "WhatsApp pasa por un contenedor pasarela (compose/waha.yml), añadido en el "
            "servidor; en una instalación de un clic, su interruptor está aquí.",
            "WhatsApp 通过网关容器（compose/waha.yml）连接，需在服务器上添加；"
            "一键安装时开关就在这里。",
        ),
    ),
    # What the setup offers besides: switched here, and set up from the app's Configure sheet
    # (feature_settings.CONFIGS). Off blanks their settings at startup, as for the car.
    Feature(
        "telegram",
        "TELEGRAM_BOT_TOKEN",
        {"en": "Telegram", "fr": "Telegram", "es": "Telegram", "zh": "Telegram"},
        _wizard(
            "Needs a Telegram bot (TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_IDS)",
            "Il faut un bot Telegram (TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_IDS)",
            "Necesita un bot de Telegram (TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_IDS)",
            "需要一个 Telegram 机器人（TELEGRAM_BOT_TOKEN、TELEGRAM_CHAT_IDS）",
        ),
        _about(
            "Talk to the assistant through a Telegram bot of your own.",
            "Parle à l'assistant par ton propre bot Telegram.",
            "Habla con el asistente a través de tu propio bot de Telegram.",
            "通过你自己的 Telegram 机器人和助手聊天。",
        ),
        runs=lambda s: s.telegram_enabled,
        off={"telegram_bot_token": None},
    ),
    Feature(
        "ntfy",
        "NTFY_URL",
        {
            "en": "Push notifications (ntfy)",
            "fr": "Notifications push (ntfy)",
            "es": "Notificaciones push (ntfy)",
            "zh": "推送通知（ntfy）",
        },
        _wizard(
            "Needs an ntfy topic (NTFY_URL)",
            "Il faut un sujet ntfy (NTFY_URL)",
            "Necesita un tema de ntfy (NTFY_URL)",
            "需要一个 ntfy 主题（NTFY_URL）",
        ),
        _about(
            "Briefings, reports and alerts pushed to any phone or computer.",
            "Briefings, comptes rendus et alertes poussés sur tout téléphone ou ordinateur.",
            "Resúmenes, informes y avisos enviados a cualquier teléfono u ordenador.",
            "简报、报告和提醒推送到任何手机或电脑。",
        ),
        runs=lambda s: bool(s.ntfy_url),
        off={"ntfy_url": None},
    ),
    Feature(
        "voice_messages",
        "WHISPER_MODEL",
        {
            "en": "Voice messages understood",
            "fr": "Messages vocaux compris",
            "es": "Entiende los mensajes de voz",
            "zh": "听懂语音消息",
        },
        _wizard(
            "Needs the voice extra and WHISPER_MODEL",
            "Il faut l'option voice et WHISPER_MODEL",
            "Necesita el extra voice y WHISPER_MODEL",
            "需要 voice 扩展和 WHISPER_MODEL",
        ),
        _about(
            "Talk instead of typing; your voice is turned into text on your server.",
            "Parle au lieu d'écrire ; ta voix devient du texte sur ton serveur.",
            "Habla en vez de escribir; tu voz se pasa a texto en tu servidor.",
            "说话代替打字；你的语音在你自己的服务器上转成文字。",
        ),
        runs=lambda s: bool(s.whisper_model),
        off={"whisper_model": ""},
    ),
    Feature(
        "icloud",
        "ICLOUD_APPLE_ID",
        {
            "en": "Apple Reminders, Notes and Find My",
            "fr": "Rappels, Notes et Localiser d'Apple",
            "es": "Recordatorios, Notas y Buscar de Apple",
            "zh": "Apple 提醒事项、备忘录和查找",
        },
        _wizard(
            "Needs an iCloud login (ICLOUD_APPLE_ID)",
            "Il faut une connexion iCloud (ICLOUD_APPLE_ID)",
            "Necesita iniciar sesión en iCloud (ICLOUD_APPLE_ID)",
            "需要登录 iCloud（ICLOUD_APPLE_ID）",
        ),
        _about(
            "Your Apple reminders, notes and devices, through your iCloud login.",
            "Tes rappels, notes et appareils Apple, par ta connexion iCloud.",
            "Tus recordatorios, notas y dispositivos de Apple, con tu sesión de iCloud.",
            "通过你的 iCloud 登录，读取 Apple 提醒事项、备忘录和设备。",
        ),
        runs=lambda s: bool(s.icloud_apple_id),
        off={"icloud_apple_id": None},
    ),
    Feature(
        "drives",
        "DRIVES",
        {
            "en": "Drives",
            "fr": "Espaces de stockage",
            "es": "Espacios de almacenamiento",
            "zh": "云盘和存储",
        },
        _wizard(
            "Needs the drive container and a drive (DRIVES)",
            "Il faut le conteneur des espaces et un espace (DRIVES)",
            "Necesita el contenedor de almacenamiento y un espacio (DRIVES)",
            "需要存储容器和一个存储空间（DRIVES）",
        ),
        _about(
            "Google Drive, iCloud Drive, OneDrive, your NAS: searched, read and filed.",
            "Google Drive, iCloud Drive, OneDrive, ton NAS : cherchés, lus et rangés.",
            "Google Drive, iCloud Drive, OneDrive, tu NAS: buscados, leídos y ordenados.",
            "Google Drive、iCloud 云盘、OneDrive、你的 NAS：搜索、阅读和整理。",
        ),
        runs=lambda s: bool(s.drive_url and s.drives),
        off={"drives": []},
    ),
    Feature(
        "pictures",
        "GENERATION_GEMINI_API_KEY or GENERATION_OPENAI_API_KEY",
        {
            "en": "Pictures and clips made for you",
            "fr": "Images et clips créés pour toi",
            "es": "Imágenes y clips hechos para ti",
            "zh": "为你生成的图片和短片",
        },
        _wizard(
            "Needs a Google or OpenAI key (GENERATION_GEMINI_API_KEY, GENERATION_OPENAI_API_KEY)",
            "Il faut une clé Google ou OpenAI (GENERATION_GEMINI_API_KEY, "
            "GENERATION_OPENAI_API_KEY)",
            "Necesita una clave de Google u OpenAI (GENERATION_GEMINI_API_KEY, "
            "GENERATION_OPENAI_API_KEY)",
            "需要 Google 或 OpenAI 密钥（GENERATION_GEMINI_API_KEY、GENERATION_OPENAI_API_KEY）",
        ),
        _about(
            "Pictures and short videos drawn by an AI from what you describe.",
            "Des images et de courtes vidéos dessinées par une IA d'après ta description.",
            "Imágenes y vídeos cortos que una IA crea a partir de lo que describes.",
            "根据你的描述，由 AI 生成图片和短视频。",
        ),
        runs=lambda s: bool(s.generation_gemini_api_key or s.generation_openai_api_key),
        off={
            "generation_gemini_api_key": None,
            "generation_openai_api_key": None,
            "generation_openai_base_url": None,
        },
    ),
    Feature(
        "home_devices",
        "HUE_BRIDGE_URL, NUKI_API_TOKEN, NETATMO_REFRESH_TOKEN…",
        {
            "en": "Lights, lock, TV, speaker, pets",
            "fr": "Lumières, serrure, télé, enceinte, animaux",
            "es": "Luces, cerradura, tele, altavoz, mascotas",
            "zh": "灯、门锁、电视、音箱、宠物",
        },
        _wizard(
            "Needs a device set up: Hue, Nuki, Netatmo, PetKit, Devialet, Android TV or Apple TV",
            "Il faut un appareil configuré : Hue, Nuki, Netatmo, PetKit, Devialet, Android TV "
            "ou Apple TV",
            "Necesita un dispositivo configurado: Hue, Nuki, Netatmo, PetKit, Devialet, Android "
            "TV o Apple TV",
            "需要配置一台设备：Hue、Nuki、Netatmo、PetKit、Devialet、Android TV 或 Apple TV",
        ),
        _about(
            "Hue, Nuki, Netatmo, PetKit, Devialet and TVs driven directly.",
            "Hue, Nuki, Netatmo, PetKit, Devialet et les télés pilotés directement.",
            "Hue, Nuki, Netatmo, PetKit, Devialet y las teles, controlados directamente.",
            "直接控制 Hue、Nuki、Netatmo、PetKit、Devialet 和电视。",
        ),
        runs=lambda s: bool(
            s.hue_bridge_url
            or s.nuki_api_token
            or s.netatmo_refresh_token
            or s.petkit_username
            or s.devialet_url
            or s.android_tv_host
            or s.apple_devices.strip()
        ),
        off={
            "hue_bridge_url": None,
            "nuki_api_token": None,
            "netatmo_refresh_token": None,
            "petkit_username": None,
            "devialet_url": None,
            "android_tv_host": None,
            "apple_devices": "",
        },
    ),
    Feature(
        "home_assistant",
        "HA_TOKEN",
        {
            "en": "Home Assistant",
            "fr": "Home Assistant",
            "es": "Home Assistant",
            "zh": "Home Assistant",
        },
        _wizard(
            "Needs a Home Assistant token (HA_URL, HA_TOKEN)",
            "Il faut un jeton Home Assistant (HA_URL, HA_TOKEN)",
            "Necesita un token de Home Assistant (HA_URL, HA_TOKEN)",
            "需要 Home Assistant 令牌（HA_URL、HA_TOKEN）",
        ),
        _about(
            "Whatever your Home Assistant controls, read and driven.",
            "Tout ce que pilote ton Home Assistant, lu et commandé.",
            "Todo lo que controla tu Home Assistant, leído y manejado.",
            "读取和控制你的 Home Assistant 所管理的一切。",
        ),
        runs=lambda s: s.ha_token is not None,
        off={"ha_token": None},
    ),
    Feature(
        "outdoor",
        "OUTDOOR_ACTIVITIES",
        {
            "en": "Wind, surf and weather windows",
            "fr": "Vent, surf et créneaux météo",
            "es": "Viento, surf y ventanas de buen tiempo",
            "zh": "风、浪和适宜天气时段",
        },
        _wizard(
            "Needs your activities (OUTDOOR_ACTIVITIES) and spots",
            "Il faut tes activités (OUTDOOR_ACTIVITIES) et tes spots",
            "Necesita tus actividades (OUTDOOR_ACTIVITIES) y tus spots",
            "需要你的活动（OUTDOOR_ACTIVITIES）和地点",
        ),
        _about(
            "The wind per spot, the waves per beach, a dry window for a ride.",
            "Le vent par spot, les vagues par plage, un créneau sec pour une sortie.",
            "El viento por spot, las olas por playa, una ventana seca para salir.",
            "每个地点的风、每片海滩的浪，以及适合出行的无雨时段。",
        ),
        runs=lambda s: bool(s.outdoor_activities),
        off={"outdoor_activities": []},
    ),
    Feature(
        "place_names",
        "LOCATION_PLACE_NAMES",
        {
            "en": "Streets and towns named",
            "fr": "Rues et villes nommées",
            "es": "Calles y ciudades con nombre",
            "zh": "街道和城镇名称",
        },
        _wizard(
            "Needs LOCATION_ENABLED",
            "Il faut LOCATION_ENABLED",
            "Necesita LOCATION_ENABLED",
            "需要 LOCATION_ENABLED",
        ),
        _about(
            "Your position said with its street and town, from OpenStreetMap.",
            "Ta position dite avec sa rue et sa ville, d'après OpenStreetMap.",
            "Tu posición dicha con su calle y su ciudad, según OpenStreetMap.",
            "根据 OpenStreetMap，用街道和城镇说出你的位置。",
        ),
        requires=lambda s: s.location_enabled,
        runs=lambda s: s.location_place_names and s.location_enabled,
    ),
    Feature(
        "departure_check",
        "DEPARTURE_CHECK",
        {
            "en": "The check before you leave",
            "fr": "Le point avant de partir",
            "es": "La revisión antes de salir",
            "zh": "出门前检查",
        },
        _wizard(
            "Needs DEPARTURE_CHECK",
            "Il faut DEPARTURE_CHECK",
            "Necesita DEPARTURE_CHECK",
            "需要 DEPARTURE_CHECK",
        ),
        _about(
            "What is still unlocked, on or playing, fixed on your yes.",
            "Ce qui est encore ouvert, allumé ou en lecture, réglé sur ton accord.",
            "Lo que sigue abierto, encendido o sonando, resuelto con tu sí.",
            "还没锁、还开着或还在播放的东西，经你同意后处理。",
        ),
        runs=lambda s: s.departure_check,
    ),
    Feature(
        "hosting",
        "HOSTING_API_TOKEN",
        {"en": "Your servers", "fr": "Tes serveurs", "es": "Tus servidores", "zh": "你的服务器"},
        _wizard(
            "Needs a hosting API token (HOSTING_PROVIDER, HOSTING_API_TOKEN)",
            "Il faut un jeton d'API d'hébergeur (HOSTING_PROVIDER, HOSTING_API_TOKEN)",
            "Necesita un token de API del proveedor (HOSTING_PROVIDER, HOSTING_API_TOKEN)",
            "需要托管服务商的 API 令牌（HOSTING_PROVIDER、HOSTING_API_TOKEN）",
        ),
        _about(
            "State, backups and logs of your servers at Hostinger or Hetzner Cloud.",
            "État, sauvegardes et journaux de tes serveurs chez Hostinger ou Hetzner Cloud.",
            "Estado, copias y registros de tus servidores en Hostinger o Hetzner Cloud.",
            "你在 Hostinger 或 Hetzner Cloud 上服务器的状态、备份和日志。",
        ),
        runs=lambda s: bool(s.hosting_provider and s.hosting_api_token),
        off={"hosting_api_token": None},
    ),
    Feature(
        "connectors",
        "MCP_SERVERS",
        {
            "en": "Connectors (MCP): your bank, your tools",
            "fr": "Connecteurs (MCP) : ta banque, tes outils",
            "es": "Conectores (MCP): tu banco, tus herramientas",
            "zh": "连接器（MCP）：你的银行和工具",
        },
        _wizard(
            "Needs the service's MCP server and a login (MCP_SERVERS)",
            "Il faut le serveur MCP du service et une connexion (MCP_SERVERS)",
            "Necesita el servidor MCP del servicio y un inicio de sesión (MCP_SERVERS)",
            "需要该服务的 MCP 服务器和登录（MCP_SERVERS）",
        ),
        _about(
            "Qonto or any service with an MCP server: read freely, changed on your yes.",
            "Qonto ou tout service avec un serveur MCP : lu librement, modifié sur ton accord.",
            "Qonto o cualquier servicio con servidor MCP: se lee libremente, se cambia con tu sí.",
            "Qonto 或任何有 MCP 服务器的服务：可随意读取，经你同意才修改。",
        ),
        runs=lambda s: bool(s.mcp_servers),
        off={"mcp_servers": []},
    ),
    Feature(
        "web_pages",
        "WEB_PAGES_ENABLED",
        {
            "en": "Public web pages read",
            "fr": "Pages web publiques lues",
            "es": "Lectura de páginas web públicas",
            "zh": "阅读公开网页",
        },
        _wizard(
            "Needs WEB_PAGES_ENABLED",
            "Il faut WEB_PAGES_ENABLED",
            "Necesita WEB_PAGES_ENABLED",
            "需要 WEB_PAGES_ENABLED",
        ),
        _about(
            "Public pages and documents read from site to site; hostile pages caught.",
            "Pages et documents publics lus de site en site ; les pages hostiles repérées.",
            "Páginas y documentos públicos leídos de sitio en sitio; detecta las hostiles.",
            "逐站阅读公开网页和文档，并识别恶意页面。",
        ),
        runs=lambda s: s.web_pages_enabled,
    ),
    Feature(
        "investigations",
        "INVESTIGATIONS_ENABLED",
        {
            "en": "Investigations",
            "fr": "Enquêtes",
            "es": "Investigaciones",
            "zh": "调查",
        },
        _wizard(
            "Needs INVESTIGATIONS_ENABLED",
            "Il faut INVESTIGATIONS_ENABLED",
            "Necesita INVESTIGATIONS_ENABLED",
            "需要 INVESTIGATIONS_ENABLED",
        ),
        _about(
            "A photo's metadata, a reverse image search, a domain's owner and archives.",
            "Les métadonnées d'une photo, une image retrouvée, un domaine et ses archives.",
            "Los metadatos de una foto, una búsqueda inversa de imagen, un dominio y su archivo.",
            "照片的元数据、以图搜图、域名的注册信息和存档。",
        ),
        runs=lambda s: s.investigations_enabled,
    ),
)

BY_NAME: dict[str, Feature] = {feature.name: feature for feature in FEATURES}
_OWNER: dict[str, Feature] = {name: feature for feature in FEATURES for name in feature.names}


def _pattern(paths: Iterable[str]) -> re.Pattern[str] | None:
    parts = [re.escape(path).replace(r"\*", "[^/]+") for path in paths]
    return re.compile(f"(?:{'|'.join(parts)})(?:/.*)?") if parts else None


_PATHS = [(feature, _pattern(feature.paths)) for feature in FEATURES if feature.paths]


def feature_of(path: str) -> Feature | None:
    """The feature a hub path (``/meals/…``, without ``/hub/v1``) belongs to. A feature
    whose paths sit under another's (a coding job's handoff) is checked first."""
    found = [f for f, pattern in _PATHS if pattern is not None and pattern.fullmatch(path)]
    return max(found, key=lambda f: max(len(p) for p in f.paths), default=None)


# --- The user's choices ------------------------------------------------------------------


def _read_choices(path: Path) -> dict[str, bool]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as exc:
        log.warning("Hub features %s unreadable (%s): using the settings", path, exc)
        return {}
    if not isinstance(data, dict):
        log.warning("Hub features %s holds no object: using the settings", path)
        return {}
    return {k: v for k, v in data.items() if k in BY_NAME and isinstance(v, bool)}


def with_choices(settings: Settings) -> Settings:
    """``settings`` with the boolean settings the app switched replaced by its choice, and
    the ``off`` settings of an assistant's feature turned off: what the server starts with.
    Without the hub, nothing changes."""
    if not settings.hub_enabled:
        return settings
    return _chosen(settings, _read_choices(Path(settings.hub_path) / FEATURES_FILE))


# The food journal is opt-in. A hub that ran before it was, with MEALS_ENABLED on and no
# switch from the app, keeps it only when a meal was noted in these last days; the choice is
# written as a switch from the app would be, once (OPT_IN_FILE marks it done). A new server,
# whose setup asked, keeps what .env says.
RECENT_MEALS_DAYS = 30
OPT_IN_FILE = "food-journal-opt-in"
OPT_IN_BY = "food-journal-opt-in"


def opt_in_meals(settings: Settings, now: datetime | None = None) -> bool | None:
    """Writes the food journal's choice in ``features.json`` on a hub that ran before (its
    ``hub.sqlite`` there) when ``.env`` turns the journal on and the app never switched it:
    on when meals were noted in the last ``RECENT_MEALS_DAYS`` days, whatever noted them,
    off otherwise. Returns the choice written, ``None`` when nothing changed."""
    if not settings.hub_enabled:
        return None
    hub = Path(settings.hub_path)
    marker = hub / OPT_IN_FILE
    if marker.exists():
        return None
    now = now or datetime.now(UTC)
    kept: bool | None = None
    if settings.meals_enabled and (hub / "hub.sqlite").exists():
        path = hub / FEATURES_FILE
        try:
            written = json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            written = {}
        except (OSError, ValueError):
            # Never written over here: the settings apply, as at startup; asked again next.
            return None
        if isinstance(written, dict) and "meals" not in written:
            from lineup_agent.meals import MealStore

            since = now - timedelta(days=RECENT_MEALS_DAYS)
            kept = MealStore(Path(settings.meals_path)).noted_since(since)
            FeatureSwitches(path, settings).set("meals", kept, OPT_IN_BY)
            log.info(
                "Food journal %s: %s in the last %d days",
                "kept on" if kept else "turned off",
                "meals noted" if kept else "no meal noted",
                RECENT_MEALS_DAYS,
            )
    hub.mkdir(mode=0o700, parents=True, exist_ok=True)
    marker.write_text(iso(now) + "\n", encoding="utf-8")
    return kept


# Goals and the activity view are opt-in as well, decided once from the user's data: on when
# sport or activity data exists (a session logged in the last RECENT_SPORT_DAYS days, or
# Withings connected), off otherwise. ``.env`` turning it on, or a switch from the app,
# is never overridden.
RECENT_SPORT_DAYS = 30
GOALS_OPT_IN_FILE = "goals-opt-in"
GOALS_OPT_IN_BY = "goals-opt-in"


def opt_in_goals(settings: Settings, now: datetime | None = None) -> bool | None:
    """Writes the goals' choice in ``features.json`` once. Returns the choice written,
    ``None`` when nothing changed."""
    if not settings.hub_enabled:
        return None
    hub = Path(settings.hub_path)
    marker = hub / GOALS_OPT_IN_FILE
    if marker.exists():
        return None
    now = now or datetime.now(UTC)
    kept: bool | None = None
    path = hub / FEATURES_FILE
    try:
        written = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        written = {}
    except (OSError, ValueError):
        return None
    if isinstance(written, dict) and "goals" not in written and not settings.goals_enabled:
        kept = bool(settings.withings_client_id)
        if not kept and settings.guides_enabled:
            from lineup_agent.guides import GuideStore

            since = (now - timedelta(days=RECENT_SPORT_DAYS)).date().isoformat()
            store = GuideStore(Path(settings.guides_path), settings.timezone)
            kept = bool(store.logs_between(since, now.date().isoformat()))
        FeatureSwitches(path, settings).set("goals", kept, GOALS_OPT_IN_BY)
        log.info(
            "Goals %s: %s", "turned on" if kept else "left off", "sport data" if kept else "none"
        )
    hub.mkdir(mode=0o700, parents=True, exist_ok=True)
    marker.write_text(iso(now) + "\n", encoding="utf-8")
    return kept


def _chosen(settings: Settings, choices: dict[str, bool]) -> Settings:
    update: dict[str, Any] = {}
    for name, on in choices.items():
        feature = BY_NAME[name]
        if not feature.switch or (feature.service and settings.service_switches_dir):
            # A service the warden runs: its settings in .env are already the switch's.
            continue
        if feature.field is not None:
            if getattr(settings, feature.field) != on:
                update[feature.field] = on
        elif not on and feature.off:
            update.update(feature.off)
    if update:
        log.info("Hub features switched in the app: %s", ", ".join(sorted(update)))
    return settings.model_copy(update=update) if update else settings


class FeatureSwitches:
    """The user's switches, shared by every device, kept in ``features.json`` (written
    atomically, mode 600): a feature named there takes that choice, the others their
    setting.

    ``defaults`` are the boolean settings as ``.env`` says (before ``with_choices``),
    ``started`` the features the server set up at startup, and ``live`` what may start or
    stop a feature while the server runs (``name -> (on) -> bool``, true when nothing is
    left for a restart)."""

    def __init__(
        self,
        path: Path,
        env: Settings,
        *,
        now: Callable[[], datetime] | None = None,
        base: Settings | None = None,
    ) -> None:
        self.path = path
        self.env = env
        # .env alone, before what the app set (feature_settings.py): what a change of those
        # settings is made over.
        self.base = base or env
        self.now = now or (lambda: datetime.now(UTC))
        self.live: dict[str, Callable[[bool], bool]] = {}
        self.pending: set[str] = set()
        self._lock = threading.Lock()
        self._choices = _read_choices(path)
        self.settings = feature_settings.AppSettings(path.parent)

    def chosen(self, env: Settings) -> Settings:
        """``env`` with the switches applied, as the server would start with it."""
        with self._lock:
            choices = dict(self._choices)
        return _chosen(env, choices)

    def choice(self, name: str) -> bool | None:
        with self._lock:
            return self._choices.get(name)

    def default(self, feature: Feature) -> bool:
        """On or off as ``.env`` says. A feature without a boolean setting is on once the
        server is set up for it."""
        if feature.field:
            return getattr(self.env, feature.field)
        return feature.runs(self.env) if feature.runs else True

    def wanted(self, feature: Feature) -> bool:
        choice = self.choice(feature.name) if feature.switch else None
        return self.default(feature) if choice is None else choice

    def set(self, name: str, on: bool, by: str) -> None:
        with self._lock:
            choices = {**self._choices, name: on}
            content: dict[str, Any] = dict(sorted(choices.items()))
            content.update({"updated_at": iso(self.now()), "updated_by": by})
            self.path.parent.mkdir(parents=True, exist_ok=True)
            handle, temporary = tempfile.mkstemp(dir=self.path.parent, prefix=".features-")
            try:
                with os.fdopen(handle, "w", encoding="utf-8") as file:
                    json.dump(content, file, ensure_ascii=False, indent=2)
                    file.write("\n")
                    file.flush()
                    os.fsync(file.fileno())
                os.replace(temporary, self.path)
            except BaseException:
                Path(temporary).unlink(missing_ok=True)
                raise
            self._choices = choices


def switches(app: FastAPI) -> FeatureSwitches | None:
    return getattr(app.state, "hub_switches", None)


def open_features(app: FastAPI, env: Settings, base: Settings | None = None) -> FeatureSwitches:
    """The switches, once the hub is open; ``env`` is the settings before ``with_choices``
    (``.env`` and what the app set), ``base`` ``.env`` alone."""
    app.state.hub_switches = FeatureSwitches(
        Path(env.hub_path) / FEATURES_FILE, env, base=base or env
    )
    return app.state.hub_switches


def _running(app: FastAPI) -> set[str]:
    """What the feature modules say they serve now (``app.state.hub_features``)."""
    return set(getattr(app.state, "hub_features", set()))


class _State:
    """Where one feature stands, for ``GET /features`` and the routes' gate."""

    def __init__(self, app: FastAPI, feature: Feature) -> None:
        held = switches(app)
        settings: Settings | None = getattr(app.state, "settings", None)
        self.wanted = held.wanted(feature) if held else True
        gates: ServiceSwitches | None = getattr(app.state, "service_switches", None)
        if feature.service is not None and gates is not None:
            self._service(feature, feature.service, gates, held, settings)
            return
        if feature.runs is not None:
            self._assistant_only(feature, held, settings, current_env(app))
            return
        running = feature.name in _running(app)
        if feature.within is not None and is_off(app, BY_NAME[feature.within]):
            running = False
        if feature.field is None:
            # Only hidden by the app: ready once the server runs it, or once the app set
            # what it needs (feature_settings.py), for the next start.
            env = current_env(app)
            self.ready = running or (env is not None and _configured(feature, env))
        else:
            started_on = settings is not None and bool(getattr(settings, feature.field))
            env = current_env(app)
            requires = feature.requires(env) if feature.requires and env else True
            # On at startup and still not running: something else it needs is missing.
            self.ready = running or (requires and not started_on)
        self.on = self.wanted and self.ready
        self.served = self.on and running
        self.restart_needed = feature.name in (held.pending if held else set()) or (
            self.on and not running
        )
        self.switchable = feature.switch and self.ready

    def _service(
        self,
        feature: Feature,
        service: str,
        gates: ServiceSwitches,
        held: FeatureSwitches | None,
        settings: Settings | None,
    ) -> None:
        """A feature whose service the warden runs: on as the warden says (or as just
        asked, until the agent starts again with it), served as this start's settings say."""
        asked = held.choice(feature.name) if held and feature.name in held.pending else None
        self.ready = gates.available(service)
        self.on = self.ready and (gates.is_on(service) if asked is None else asked)
        self.wanted = self.on
        self.served = settings is not None and feature.runs is not None and feature.runs(settings)
        self.restart_needed = asked is not None or self.on != self.served
        self.switchable = self.ready

    def _assistant_only(
        self,
        feature: Feature,
        held: FeatureSwitches | None,
        settings: Settings | None,
        env: Settings | None,
    ) -> None:
        """A feature of the assistant alone: it runs as the settings it started with say,
        and a switch waits for the next start."""
        assert feature.runs is not None
        running = settings is not None and feature.runs(settings)
        if feature.field is not None:
            self.ready = env is not None and (feature.requires(env) if feature.requires else True)
        else:
            # Only turned off from the app: on again is what .env sets up.
            self.ready = env is not None and feature.runs(env)
        self.on = self.wanted and self.ready
        self.served = running
        self.restart_needed = self.on != running
        self.switchable = feature.switch and self.ready


def current_env(app: FastAPI) -> Settings | None:
    """The settings a feature is set up with now: ``.env`` and what the app set, the
    switches aside, with the mailboxes of the Accounts screen as they stand (accounts.py)."""
    held = switches(app)
    env = held.env if held else getattr(app.state, "settings", None)
    accounts = getattr(app.state, "accounts", None)
    if env is not None and accounts is not None:
        env = accounts.effective(env)
    return env


def _configured(feature: Feature, env: Settings) -> bool:
    config = feature_settings.config_of(feature.name)
    if config is None or not any(f.stored for f in config.fields):
        return False
    return feature_settings.configured(config, env, feature.requires)


def is_off(app: FastAPI, feature: Feature) -> bool:
    return not _State(app, feature).on


def listed(app: FastAPI) -> set[str]:
    """What ``GET /about`` lists: the core, and every feature running that is not off. A
    name no feature claims is listed as it runs."""
    names = set(CORE)
    for name in _running(app):
        owner = _OWNER.get(name)
        if owner is None or not is_off(app, owner):
            names.add(name)
    return names


def gate(request: Request, path: str) -> None:
    """Raises ``404`` for a route of a feature that is off (``path`` without ``/hub/v1``)."""
    feature = feature_of(path)
    if feature is not None and switches(request.app) is not None and is_off(request.app, feature):
        raise not_found(f"{feature.label['en']} is turned off on this hub.")


# --- Routes ------------------------------------------------------------------------------

router = APIRouter(prefix=ROUTE, include_in_schema=False)


_language = request_language

_NEEDS_EXTRA = {
    "en": "Needs the {extra} part of the server's image: add {extra} to EXTRAS on the server.",
    "fr": "Il faut la partie {extra} de l'image du serveur : ajoute {extra} à EXTRAS sur le "
    "serveur.",
    "es": "Necesita la parte {extra} de la imagen del servidor: añade {extra} a EXTRAS en el "
    "servidor.",
    "zh": "需要服务器镜像中的 {extra} 部分：请在服务器的 EXTRAS 中加入 {extra}。",
}


def configure_json(
    app: FastAPI, feature: Feature, language: str, state: _State | None = None
) -> dict[str, Any] | None:
    """What the app's Configure action shows on the row, when the feature has a sheet."""
    config = feature_settings.config_of(feature.name)
    held = switches(app)
    if config is None or held is None:
        return None
    return {
        "what": feature_settings.say(config.what, language),
        "configured": feature_settings.configured(config, current_env(app), feature.requires),
        "available": config.available(),
        "test": config.test is not None,
        "applies": config.applies,
    }


def _not_in_app(
    feature: Feature, state: _State, language: str, seen: server_bricks.Snapshot | None = None
) -> str | None:
    """Why the app cannot turn it on, when it cannot; on a server that does not run in
    Docker, that what it needs is added by hand."""
    config = feature_settings.config_of(feature.name)
    text: str | None = None
    if config is not None and not config.available() and config.extra:
        text = feature.text(_NEEDS_EXTRA, language).format(extra=config.extra)
    elif not (state.switchable or config is not None or feature.not_in_app is None):
        text = feature.text(feature.not_in_app, language)
    if text and seen is not None and seen.manual(feature.name):
        text = f"{text} {server_bricks.manual_text(language)}"
    return text


def _server_add(
    feature: Feature, state: _State, language: str, seen: server_bricks.Snapshot | None
) -> dict[str, Any] | None:
    """The row's "Add to the server", when the supervisor adds what it lacks
    (server_bricks.py): a container it is not set up for, or a part of the image."""
    part = server_bricks.part_of(feature.name)
    if seen is None or part is None:
        return None
    if part[0] == "extra":
        config = feature_settings.config_of(feature.name)
        if config is None or config.available():
            return None
    elif state.ready or state.switchable:
        return None
    return seen.server_add(feature.name, language)


def _as_json(
    app: FastAPI, feature: Feature, language: str, seen: server_bricks.Snapshot | None = None
) -> dict[str, Any]:
    state = _State(app, feature)
    held = switches(app)
    item = feature_groups.ITEM_OF_HUB.get(feature.name)
    group = feature_groups.GROUP_OF[item.key] if item else None
    return {
        "configure": configure_json(app, feature, language, state),
        "not_in_app": _not_in_app(feature, state, language, seen),
        "server_add": _server_add(feature, state, language, seen),
        "name": feature.name,
        "label": feature.text(feature.label, language),
        "setting": feature.setting,
        "on": state.on,
        "default": held.default(feature) if held else True,
        "served": state.served,
        "switchable": state.switchable,
        "missing": None if state.ready else feature.text(feature.needs, language),
        "restart_needed": state.restart_needed,
        "set_in": feature.set_in,
        "description": feature.text(feature.about, language),
        "group": group.key if group else None,
        "group_label": (group.label.get(language) or group.label["en"]) if group else None,
        "doc": item.doc if item else None,
    }


def _held(request: Request) -> FeatureSwitches:
    held = switches(request.app)
    if held is None:
        raise not_found("The hub is off on this server (HUB_ENABLED).")
    return held


@router.get("/features")
async def list_features(request: Request, me: AppDevice) -> Response:
    held = _held(request)
    language = _language(request)
    seen = await server_bricks.snapshot(request.app)
    features = [_as_json(request.app, feature, language, seen) for feature in FEATURES]
    restart = {
        "available": restart_available(request.app),
        "needed": bool(held.pending) or any(f["restart_needed"] for f in features),
    }
    return respond(request, {"features": features, "restart": restart})


def appliers(app: FastAPI) -> dict[str, Callable[[Settings], bool]]:
    """How the settings of a feature apply while the server runs (main.live_settings):
    ``name -> (settings) -> bool``, true when nothing is left for the next start."""
    return getattr(app.state, "settings_appliers", None) or {}


def apply_settings(app: FastAPI, name: str, attrs: Iterable[str]) -> bool:
    """Applies a feature's settings at once where the server knows how, with the switches
    as they stand; ``attrs``, the settings it changed, are then what the server runs with.
    False when the change waits for the next start."""
    held = switches(app)
    applier = appliers(app).get(name)
    if held is None or applier is None:
        return False
    chosen = held.chosen(held.env)
    try:
        done = applier(chosen)
    except Exception as exc:  # noqa: BLE001 - a failed live apply waits for the restart
        log.warning("Settings of %s not applied at once: %s", name, type(exc).__name__)
        return False
    if done and (settings := getattr(app.state, "settings", None)) is not None:
        app.state.settings = settings.model_copy(
            update={attr: getattr(chosen, attr) for attr in attrs}
        )
    return done


def restart_available(app: FastAPI) -> bool:
    """Whether something starts the agent again once it stops: Docker's ``restart:
    unless-stopped`` (every install of docs/install.md and docs/setup.md)."""
    return bool(getattr(app.state, "restart_available", False))


def _setting(settings: Settings) -> Callable[[str], object]:
    def value(name: str) -> object:
        found = getattr(settings, name.lower(), None)
        return found.get_secret_value() if isinstance(found, SecretStr) else found

    return value


@router.get("/to-connect")
async def to_connect(request: Request, me: AppDevice) -> Response:
    """What the user chose at setup that still needs an account, a key or a login
    (``WANTED_FEATURES``, docs/hub-api.md §2.6), read against ``.env`` as the server
    started: a feature the app turned off is not one to connect again."""
    held = switches(request.app)
    settings = held.env if held else request.app.state.settings
    language = _language(request)
    items = []
    for item in feature_groups.still_to_connect(settings.wanted_features, _setting(settings)):
        group = feature_groups.GROUP_OF[item.key]
        items.append(
            {
                "key": item.key,
                "label": item.label.get(language) or item.label["en"],
                "group": group.key,
                "group_label": group.label.get(language) or group.label["en"],
                "wizard": item.wizard,
                "doc": item.doc,
            }
        )
    return respond(request, {"count": len(items), "items": items})


@router.put("/features/{name}")
async def switch_feature(name: str, request: Request, me: AppDevice) -> Response:
    """Turns a feature on or off for every device. Off hides it at once and keeps its data;
    on starts it at once where it can, else at the server's next start
    (``restart_needed``)."""
    held = _held(request)
    feature = BY_NAME.get(name)
    if feature is None:
        raise not_found("No such feature.")
    body = await read_json(request)
    on = body.get("on")
    if not isinstance(on, bool):
        raise invalid("on", "on must be true or false.")
    state = _State(request.app, feature)
    if not feature.switch:
        where = "on each device" if feature.per_device else f"on the server ({feature.setting})"
        words = {
            language: localize(f"{label} is set {where}, not here.", language)
            for language, label in feature.label.items()
        }
        raise HubError(400, "bad_request", words["en"], words=words)
    if not state.ready:
        raise HubError(
            409,
            "not_set_up",
            feature.text(feature.needs, "en"),
            extra={"missing": feature.text(feature.needs, _language(request))},
            words=feature.needs,
        )
    before = state.on
    held.set(name, on, me.id)
    held.pending.discard(name)
    started = feature.name in _running(request.app)
    gates: ServiceSwitches | None = getattr(request.app.state, "service_switches", None)
    if feature.service is not None and gates is not None:
        # The warden turns the service on or off and writes its settings; the agent then
        # starts again with them (service_switches.watch_settings).
        if before != on or gates.is_on(feature.service) != on:
            gates.ask(feature.service, on)
            held.pending.add(name)
    elif feature.field is not None and (live := held.live.get(name)) is not None:
        if not live(on):
            held.pending.add(name)
    elif feature.field is None and feature.off and name in appliers(request.app):
        # A feature that is only tools, set from its sheet: rebuilt as switched, at once.
        if not apply_settings(request.app, name, feature.off):
            held.pending.add(name)
    elif feature.field is not None and started and not on:
        # Hidden now; what the assistant does with it (its tools, its watch) stops at the
        # next start.
        held.pending.add(name)
    if before != on:
        log.info("Hub feature %s turned %s by %s", name, "on" if on else "off", me.id)
        if (push := getattr(request.app.state, "hub_push", None)) is not None:
            # The other devices read GET /about again.
            push.refresh_devices({"features"}, [])
    return respond(request, {"feature": _as_json(request.app, feature, _language(request))})
