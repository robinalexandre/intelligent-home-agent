"""A sample plugin (docs/plugins.md): one of everything a plugin may add. The tests load it
from this folder as PLUGINS_DIR, or by name with this folder on the path."""

from __future__ import annotations

import asyncio

from fastapi import APIRouter
from pydantic_settings import BaseSettings, SettingsConfigDict

from lineup_agent.hub import ROUTE, AppDevice
from lineup_agent.plugins import PluginContext
from lineup_agent.tools.base import Tool, ToolContext

# What the tests read back: the loop's rounds, the cleanups.
rounds: list[str] = []
stopped: list[str] = []


class SampleSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="SAMPLE_PLUGIN_", extra="ignore")

    greeting: str = "Hello"


def setup(ctx: PluginContext) -> None:
    config = ctx.config(SampleSettings)

    async def greet(args: dict, _: ToolContext) -> str:
        return f"{config.greeting}, {args.get('name') or 'there'}"

    ctx.add_tools(
        Tool(
            name="sample_greet",
            description="Greets someone by name.",
            input_schema={"type": "object", "properties": {"name": {"type": "string"}}},
            handler=greet,
        ),
        domain="sample",
    )
    ctx.describe_domain("sample", "Sample", "greets people")

    async def watch() -> None:
        rounds.append("ran")
        (ctx.data_dir / "seen.txt").write_text("1")
        await asyncio.Event().wait()

    ctx.background(watch, name="sample_watch", label="Sample watch", does="watches nothing")

    router = APIRouter()

    @router.get("/v1/sample")
    async def sample() -> dict:
        return {"greeting": config.greeting}

    @router.get(f"{ROUTE}/sample")
    async def sample_for_the_app(me: AppDevice) -> dict:
        return {"device": me.id}

    ctx.router(router)
    ctx.prompt("Sample plugin: greet people with sample_greet.")
    ctx.prompt(lambda: f"Sample greeting today: {config.greeting}.")
    ctx.on_stop(lambda: stopped.append("stopped"))
