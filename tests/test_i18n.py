"""The words the code writes itself: every language has every one of them, with the same
placeholders, and a language the code doesn't speak gets English."""

import dataclasses
import importlib.util
import json
import re
from pathlib import Path
from types import ModuleType

import pytest

from lineup_agent import feature_groups, hub_features, main_channels, speech
from lineup_agent.i18n import LANGUAGES, SUPPORTED_LANGUAGES, Strings, strings

ROOT = Path(__file__).resolve().parent.parent
ENGLISH = LANGUAGES["en"]
PLACEHOLDER = re.compile(r"\{[a-z_0-9]*\}")


def _module(name: str, path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _differences(path: str, english: object, other: object) -> list[str]:
    """Where ``other`` is not shaped like ``english``: a missing or extra key, another
    number of items, other placeholders."""
    if isinstance(english, str):
        if not isinstance(other, str):
            return [f"{path}: not text"]
        wanted, got = sorted(PLACEHOLDER.findall(english)), sorted(PLACEHOLDER.findall(other))
        return [] if wanted == got else [f"{path}: placeholders {got}, not {wanted}"]
    if isinstance(english, dict):
        if not isinstance(other, dict):
            return [f"{path}: not a table"]
        # English needs no names for the activities (the key is the name); others add them.
        if english and set(english) != set(other):
            return [f"{path}: keys {sorted(set(english) ^ set(other))}"]
        keys = english.keys() & other.keys()
        return [d for k in sorted(keys) for d in _differences(f"{path}[{k}]", english[k], other[k])]
    if isinstance(english, tuple | frozenset):
        if not isinstance(other, type(english)):
            return [f"{path}: not a {type(english).__name__}"]
        # The words a language listens for may be more or fewer than in English.
        if isinstance(english, frozenset) or "_words" in path:
            return [f"{path}: empty"] if english and not other else []
        if len(english) != len(other):
            return [f"{path}: {len(other)} items, not {len(english)}"]
        return [
            d
            for i, (a, b) in enumerate(zip(english, other, strict=True))
            for d in _differences(f"{path}[{i}]", a, b)
        ]
    return []


def test_the_code_speaks_four_languages():
    assert SUPPORTED_LANGUAGES == ("en", "fr", "es", "zh")
    assert tuple(LANGUAGES) == SUPPORTED_LANGUAGES


@pytest.mark.parametrize("language", ["fr", "es", "zh"])
def test_every_string_is_in_every_language_with_the_same_placeholders(language):
    table = LANGUAGES[language]
    problems = [
        difference
        for name in (field.name for field in dataclasses.fields(Strings))
        for difference in _differences(name, getattr(ENGLISH, name), getattr(table, name))
    ]
    assert problems == []


@pytest.mark.parametrize("language", ["fr", "es", "zh"])
def test_a_language_is_written_in_it_not_left_in_english(language):
    """A sentence is translated: only formats, names and a word that is the same in both
    ("Document", "Home Assistant", "Job {id}") may read as in English."""
    table = LANGUAGES[language]
    same = [
        field.name
        for field in dataclasses.fields(Strings)
        if isinstance(english := getattr(ENGLISH, field.name), str)
        and len(re.findall(r"[A-Za-z]{2,}", PLACEHOLDER.sub("", english))) > 2
        and getattr(table, field.name) == english
    ]
    assert same == []


def test_every_other_table_of_the_servers_words_speaks_every_language():
    """The words written outside i18n.py: the setup's groups, the app's list of features,
    the main chats, Siri's Shortcuts, the setup page and the phone's browser helper."""
    languages = set(LANGUAGES)
    for group in feature_groups.GROUPS:
        assert set(group.label) == languages, group.key
        for item in group.items:
            assert set(item.label) == languages, item.key
    for feature in hub_features.FEATURES:
        for words in (feature.label, feature.needs, feature.about):
            assert set(words) == languages, feature.name
    assert set(main_channels._MISSING) == languages
    assert set(speech._UNITS) == languages
    shortcuts = _module("build_shortcuts", ROOT / "scripts" / "build_shortcuts.py")
    assert set(shortcuts.STRINGS) == languages
    page = json.loads((ROOT / "scripts" / "setup_web" / "strings.json").read_text())
    assert set(page) == languages
    helper = (ROOT / "compose" / "browser" / "viewer" / "phone-helper.js").read_text()
    words = helper.split("var WORDS = {", 1)[1].split("\n  };", 1)[0]
    assert set(re.findall(r"^    (\w+): \{", words, re.MULTILINE)) == languages


@pytest.mark.parametrize(
    ("language", "name", "install"),
    [
        ("en", "English", "Install"),
        ("fr", "French", "Installer"),
        ("es", "Spanish", "Instalar"),
        ("zh", "Simplified Chinese", "安装"),
    ],
)
def test_each_language_gets_its_own_words(language, name, install):
    assert strings(language).name == name
    assert strings(language).update_install == install


@pytest.mark.parametrize("language", ["de", "pt", ""])
def test_a_language_the_code_does_not_speak_gets_english(language):
    assert strings(language) is ENGLISH
