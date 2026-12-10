import os
import sys
from pathlib import Path

import httpx
import pytest

from research_tui import config as C
from research_tui.client import ResearchClient

FULL = """
user = "glob"
password = "hemlig"
web_url = "https://web.example.org/"

[services.api]
url = "https://api.example.org/"

[services.publications]
url = "https://pub.example.org"

[services.persons]
url = "https://persons.example.org"
user = "pers"
password = "annat"

[services.organizations]
url = "https://org.example.org"
"""


def write(tmp_path: Path, text: str, mode: int = 0o600) -> Path:
    p = tmp_path / "config.toml"
    p.write_text(text, encoding="utf-8")
    p.chmod(mode)
    return p


def test_load_full_file(tmp_path):
    cfg = C.load(write(tmp_path, FULL), env={})
    assert cfg.services["api"].url == "https://api.example.org"      # avslutande / tas bort
    assert cfg.web_url == "https://web.example.org"
    assert cfg.services["api"].user == "glob"                          # globala värden ärvs
    assert cfg.services["persons"].user == "pers"                      # per tjänst skriver över
    assert cfg.services["persons"].password == "annat"
    assert cfg.has_auth


def test_env_overrides_file(tmp_path):
    env = {"RESEARCH_USER": "env-user", "RESEARCH_PASS": "env-pass", "RESEARCH_API_URL": "https://override.example.org"}
    cfg = C.load(write(tmp_path, FULL), env=env)
    assert cfg.services["api"].url == "https://override.example.org"
    assert cfg.services["api"].user == "env-user"
    assert cfg.services["persons"].user == "pers"  # tjänstens egna inloggning vinner över global


def test_shorthand_and_no_auth(tmp_path):
    text = "\n".join(f'[services]\n' if i == 0 else "" for i in range(1))
    text += "\n".join(f'{n} = "https://{n}.example.org"' for n in C.SERVICES)
    cfg = C.load(write(tmp_path, text), env={})
    assert not cfg.has_auth
    assert cfg.services["persons"].url == "https://persons.example.org"


def test_missing_urls_explain_how_to_fix(tmp_path):
    with pytest.raises(C.ConfigError) as e:
        C.load(write(tmp_path, '[services.api]\nurl = "https://a.example.org"'), env={})
    assert "publications" in str(e.value) and "persons" in str(e.value)
    assert "api" not in str(e.value).split("saknas för:")[1].split("\n")[0]


def test_no_file_suggests_init(tmp_path):
    missing = tmp_path / "nope" / "config.toml"
    with pytest.raises(C.ConfigError) as e:
        C.load(missing, env={})
    assert "finns inte" in str(e.value)
    # utan explicit sökväg och utan fil: hänvisa till --init
    os.environ["RESEARCH_TUI_CONFIG"] = str(missing)
    try:
        with pytest.raises(C.ConfigError) as e:
            C.load(env={})
        assert "--init" in str(e.value)
    finally:
        del os.environ["RESEARCH_TUI_CONFIG"]


@pytest.mark.parametrize("text,needle", [
    ('foo = 1', "Okända inställningar"),
    ('[services.nope]\nurl = "https://x"', "Okänd tjänst"),
    ('[services.api]\nurll = "https://x"', "Okända inställningar"),
    ('[services.api]\nurl = "ftp://x"', "http"),
    ('user = 5', "måste vara text"),
    ('not toml [', "Kunde inte läsa"),
])
def test_bad_config_is_rejected(tmp_path, text, needle):
    with pytest.raises(C.ConfigError) as e:
        C.load(write(tmp_path, text), env={})
    assert needle in str(e.value)


def test_template_roundtrip_and_no_overwrite(tmp_path):
    p = C.write_template(tmp_path / "sub" / "config.toml")
    assert p.read_text(encoding="utf-8") == C.TEMPLATE
    with pytest.raises(C.ConfigError):
        C.write_template(p)                                  # skriver aldrig över
    with pytest.raises(C.ConfigError) as e:
        C.load(p, env={})                                    # tom mall ger tydligt fel
    assert "Adress saknas" in str(e.value)
    if os.name == "posix":
        assert (p.stat().st_mode & 0o777) == 0o600


def test_example_file_matches_template():
    example = Path(__file__).parent.parent / "config.example.toml"
    assert example.read_text(encoding="utf-8") == C.TEMPLATE


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX-rättigheter")
def test_warns_on_world_readable_password(tmp_path):
    cfg = C.load(write(tmp_path, FULL, mode=0o644), env={})
    assert any("chmod 600" in w for w in cfg.warnings)
    assert not C.load(write(tmp_path, FULL, mode=0o600), env={}).warnings


async def test_credentials_only_sent_to_their_own_service(tmp_path):
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen[request.url.host] = request.headers.get("authorization")
        return httpx.Response(200, json=[])

    cfg = C.load(write(tmp_path, FULL), env={})
    client = ResearchClient(cfg, transport=httpx.MockTransport(handler))
    await client.get("api", "/x")
    await client.get("persons", "/x")
    await client.aclose()
    assert seen["api.example.org"].startswith("Basic ")
    assert seen["persons.example.org"].startswith("Basic ")
    assert seen["api.example.org"] != seen["persons.example.org"]   # olika inloggning per tjänst


async def test_no_credentials_sent_without_config(tmp_path):
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["auth"] = request.headers.get("authorization")
        return httpx.Response(200, json=[])

    text = "\n".join(f'[services.{n}]\nurl = "https://{n}.example.org"' for n in C.SERVICES)
    client = ResearchClient(C.load(write(tmp_path, text), env={}), transport=httpx.MockTransport(handler))
    await client.get("api", "/x")
    await client.aclose()
    assert seen["auth"] is None
