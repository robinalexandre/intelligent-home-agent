"""Plugins (docs/plugins.md): found by folder, by name or by entry point, set up through
their context, left out whole when they fail, and wired into the registry, the prompt, the
routes and the background loops."""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from lineup_agent import main, plugins
from lineup_agent.config import Settings, get_settings
from lineup_agent.prompts import PromptConfig, build_system_prompt
from lineup_agent.tools.base import Tool, ToolContext, ToolRegistry
from lineup_agent.tools.capabilities import overview

SAMPLES = Path(__file__).parent / "plugins"
AUTH = {"Authorization": "Bearer secret-token"}


def settings(**env: str) -> Settings:
    return Settings(_env_file=None, agent_api_token="t", llm_api_key="k", **env)


def load(**env: str) -> plugins.Plugins:
    return plugins.load_plugins(settings(**env), http=None)


def write(folder: Path, name: str, text: str) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_text(text)


@pytest.fixture(autouse=True)
def no_entry_points(monkeypatch):
    """Only the plugins a test gives: none from the packages installed here."""
    monkeypatch.setattr(plugins.importlib.metadata, "entry_points", lambda group: [])


def test_no_plugin_set_up_adds_nothing():
    found = load()
    assert found.names == [] and found.tools == [] and found.routers == []


def test_a_plugin_of_the_folder_adds_everything_it_set_up():
    found = load(plugins_dir=str(SAMPLES))
    assert found.names == ["sample_plugin"]
    assert [t.name for t in found.tools] == ["sample_greet"]
    assert found.domains == {"sample_greet": "sample"}
    assert len(found.loops) == 1 and [w.key for w in found.watchers] == ["sample_watch"]
    assert len(found.routers) == 1 and len(found.sections) == 2 and len(found.stops) == 1


def test_a_plugin_named_in_plugins_is_imported_and_a_name_met_twice_loads_once(monkeypatch):
    monkeypatch.syspath_prepend(str(SAMPLES))
    found = load(plugins="sample_plugin", plugins_dir=str(SAMPLES))
    assert found.names == ["sample_plugin"] and len(found.tools) == 1


def test_an_entry_point_is_loaded(monkeypatch):
    monkeypatch.syspath_prepend(str(SAMPLES))

    class Point:
        name = "sample"

        @staticmethod
        def load():
            import sample_plugin

            return sample_plugin

    monkeypatch.setattr(plugins.importlib.metadata, "entry_points", lambda group: [Point()])
    assert load().names == ["sample"]


def test_a_plugin_that_fails_is_left_out_whole_and_the_others_load(tmp_path, caplog):
    write(
        tmp_path,
        "a_broken.py",
        "from lineup_agent.tools.base import Tool\n"
        "def setup(ctx):\n"
        "    ctx.add_tools(Tool('broken_tool', 'd', {'type': 'object'}, None))\n"
        "    raise RuntimeError('no key')\n",
    )
    write(tmp_path, "b_no_setup.py", "VALUE = 1\n")
    write(tmp_path, "c_async.py", "async def setup(ctx):\n    pass\n")
    write(tmp_path, "d_bad_import.py", "import a_module_that_is_not_there\n")
    write(tmp_path, "e_not_a_tool.py", "def setup(ctx):\n    ctx.add_tools('sample')\n")
    write(tmp_path / "f_package", "__init__.py", "def setup(ctx):\n    ctx.prompt('package')\n")
    write(tmp_path, "_private.py", "raise SystemExit\n")
    write(tmp_path, "notes.txt", "not python\n")
    found = load(plugins_dir=str(tmp_path))
    assert found.names == ["f_package"] and found.tools == []
    assert found.sections == ["package"]
    for name in ("a_broken", "b_no_setup", "c_async", "d_bad_import", "e_not_a_tool"):
        assert f"Plugin {name} left out" in caplog.text


def test_a_missing_folder_is_logged(tmp_path, caplog):
    assert load(plugins_dir=str(tmp_path / "none")).names == []
    assert "is not a folder" in caplog.text


def test_the_plugins_settings_are_read_and_a_wrong_one_leaves_the_plugin_out(monkeypatch, caplog):
    monkeypatch.setenv("SAMPLE_PLUGIN_GREETING", "Bonjour")
    found = load(plugins_dir=str(SAMPLES))
    assert found.sections[1]() == "Sample greeting today: Bonjour."
    from pydantic_settings import BaseSettings

    class Needs(BaseSettings):
        sample_plugin_count: int

    monkeypatch.setenv("SAMPLE_PLUGIN_COUNT", "many")
    ctx = plugins.PluginContext("x", settings(), None, plugins.Plugins())
    with pytest.raises(plugins.PluginError, match="SAMPLE_PLUGIN_COUNT"):
        ctx.config(Needs)


def test_a_wrong_secret_setting_never_reaches_the_log(tmp_path, monkeypatch, caplog):
    secret = "sk-very-secret-value-4242"
    monkeypatch.setenv("SECRETIVE_TOKEN", secret)
    monkeypatch.setenv("SECRETIVE_PORT", secret)
    write(
        tmp_path,
        "a_config.py",
        "from pydantic import SecretStr\n"
        "from pydantic_settings import BaseSettings, SettingsConfigDict\n"
        "class Conf(BaseSettings):\n"
        "    model_config = SettingsConfigDict(env_prefix='SECRETIVE_', extra='ignore')\n"
        "    token: SecretStr\n"
        "    port: int\n"
        "def setup(ctx):\n"
        "    ctx.config(Conf)\n",
    )
    write(
        tmp_path,
        "b_own_model.py",
        "import os\n"
        "from pydantic import BaseModel\n"
        "class Conf(BaseModel):\n"
        "    port: int\n"
        "    keys: dict[str, int] = {}\n"
        "def setup(ctx):\n"
        "    secret = os.environ['SECRETIVE_PORT']\n"
        "    Conf(port=1, keys={secret: 1, 'k': secret})\n",
    )
    write(
        tmp_path,
        "c_validator.py",
        "from pydantic import field_validator\n"
        "from pydantic_settings import BaseSettings, SettingsConfigDict\n"
        "class Conf(BaseSettings):\n"
        "    model_config = SettingsConfigDict(env_prefix='SECRETIVE_', extra='ignore')\n"
        "    token: str\n"
        "    @field_validator('token')\n"
        "    @classmethod\n"
        "    def _check(cls, v):\n"
        "        assert v.startswith('ok'), f'bad token {v}'\n"
        "        raise ValueError(f'bad token {v}')\n"
        "def setup(ctx):\n"
        "    ctx.config(Conf)\n",
    )
    assert load(plugins_dir=str(tmp_path)).names == []
    logged = caplog.text + "".join(str(r.exc_info) for r in caplog.records if r.exc_info)
    assert "Plugin a_config left out" in logged and "PORT: int_parsing" in logged
    assert "Plugin b_own_model left out" in logged and "KEYS: int_parsing" in logged
    assert "Plugin c_validator left out" in logged and "TOKEN: assertion_error" in logged
    assert secret not in logged


def test_tools_install_into_the_registry_and_what_i_can_do_names_their_domain(caplog):
    found = load(plugins_dir=str(SAMPLES))

    async def other(args: dict, _: ToolContext) -> str:
        return ""

    clash = Tool("sample_greet", "The agent's own.", {"type": "object"}, other)
    found.tools.append(Tool("sample_greet", "Twice.", {"type": "object"}, other))
    registry = ToolRegistry([clash])
    found.install(registry)
    assert registry.get("sample_greet") is clash
    assert "Plugin tool sample_greet left out" in caplog.text
    assert registry.jobs == found.loops
    assert registry.watching["sample_watch"] is True

    registry = ToolRegistry()
    load(plugins_dir=str(SAMPLES)).install(registry)
    seen = overview(registry)
    assert {"key": "sample", "label": "Sample", "summary": "greets people"} in seen["domains"]
    assert {"label": "Sample watch", "on": True, "does": "watches nothing"} in seen["watchers"]
    assert overview(registry, "greets")["domains"][0]["tools"][0]["name"] == "sample_greet"


def test_the_persona_and_the_sections_reach_the_prompt(tmp_path, caplog):
    persona = tmp_path / "persona.md"
    persona.write_text("You are Nova. The lamp in the hall is called Moon.\n")
    text = plugins.read_persona(settings(persona_file=str(persona)))
    assert text == "You are Nova. The lamp in the hall is called Moon."

    def broken() -> str:
        raise RuntimeError("boom")

    cfg = PromptConfig("Nova", "en", "UTC", persona=text, sections=["Fixed.", broken, lambda: " "])
    system = build_system_prompt(cfg)
    assert "What your owner wrote about you" in system and "called Moon" in system
    assert (
        system.index("called Moon") < system.index("Fixed.")
        and "a plugin's prompt section failed" in caplog.text
    )
    assert "What your owner wrote" not in build_system_prompt(PromptConfig("Nova", "en", "UTC"))


def test_a_persona_file_that_cannot_be_read_or_is_too_long(tmp_path, caplog):
    assert plugins.read_persona(settings()) == ""
    assert plugins.read_persona(settings(persona_file=str(tmp_path / "none.md"))) == ""
    assert "PERSONA_FILE" in caplog.text
    long = tmp_path / "long.md"
    long.write_text("x" * (plugins.PERSONA_LIMIT + 10))
    assert len(plugins.read_persona(settings(persona_file=str(long)))) == plugins.PERSONA_LIMIT


def test_tell_works_once_the_agent_has_started():
    found = plugins.Plugins()
    ctx = plugins.PluginContext("sample", settings(), None, found)
    with pytest.raises(plugins.PluginError):
        asyncio.run(ctx.tell("hi"))
    said: list[tuple[str, str]] = []

    async def teller(title: str, text: str) -> None:
        said.append((title, text))

    found.teller = teller
    asyncio.run(ctx.tell("hi"))
    asyncio.run(ctx.tell("ho", "Title"))
    assert said == [("sample", "hi"), ("Title", "ho")]


def test_the_agent_runs_a_plugin_end_to_end(monkeypatch, tmp_path):
    from conftest import FakeLLM, text_response, tool_response

    for name in ("GITHUB_TOKEN", "ANTHROPIC_API_KEY", "NTFY_URL", "HA_TOKEN"):
        monkeypatch.delenv(name, raising=False)
    persona = tmp_path / "persona.md"
    persona.write_text("The hall lamp is called Moon.")
    for key, value in {
        "AGENT_API_TOKEN": "secret-token",
        "LLM_API_KEY": "sk-test",
        "WEB_SEARCH_ENABLED": "false",
        "HUB_ENABLED": "true",
        "PLUGINS_DIR": str(SAMPLES),
        "PERSONA_FILE": str(persona),
        "SAMPLE_PLUGIN_GREETING": "Hi",
    }.items():
        monkeypatch.setenv(key, value)
    fake = FakeLLM([tool_response(("c1", "sample_greet", {"name": "Sam"})), text_response("Done.")])
    monkeypatch.setattr(main, "build_llm_client", lambda *args: fake)
    get_settings.cache_clear()
    try:
        with TestClient(main.app) as client:
            loaded = sys.modules["lineup_plugins.sample_plugin"]
            assert client.get("/v1/sample").json() == {"greeting": "Hi"}
            assert client.get("/hub/v1/sample").status_code == 401
            reply = client.post("/v1/ask", json={"text": "greet Sam"}, headers=AUTH)
            assert reply.json()["reply"] == "Done."
            system = str(fake.requests[0]["system"])
            assert "called Moon" in system and "Sample greeting today: Hi." in system
            assert "Hi, Sam" in str(fake.requests[1]["messages"])
            assert loaded.rounds == ["ran"]
            data = Path(client.app.state.settings.data_dir) / "plugins" / "sample_plugin"
            assert (data / "seen.txt").read_text() == "1"
        assert loaded.stopped == ["stopped"]
        paths = {getattr(route, "path", None) for route in main.app.router.routes}
        assert "/v1/sample" not in paths and "/hub/v1/sample" not in paths
    finally:
        get_settings.cache_clear()
