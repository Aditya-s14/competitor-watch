import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
DOCS = ROOT / "docs"


def _mini_toml(text):
    """Fallback for Python older than 3.11, which has no built-in TOML reader.
    Handles what the config file uses: [table], [[array of tables]], dotted
    sub-tables of the latest array item, and string / number / boolean values."""
    root = {}
    here = root
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        m = re.fullmatch(r"\[\[([\w.-]+)\]\]", line)
        if m:
            here = {}
            root.setdefault(m.group(1), []).append(here)
            continue
        m = re.fullmatch(r"\[([\w.-]+)\]", line)
        if m:
            here = root
            for part in m.group(1).split("."):
                node = here.setdefault(part, {})
                here = node[-1] if isinstance(node, list) else node
            continue
        key, _, value = line.partition("=")
        value = value.strip()
        if value.startswith("'"):
            value = value[1:value.index("'", 1)]            # literal string, no escapes
        elif value.startswith('"'):
            value = json.loads(re.match(r'"(?:[^"\\]|\\.)*"', value).group(0))
        else:
            value = json.loads(value.split("#")[0].strip())  # number / true / false
        here[key.strip()] = value
    return root


def load(path=None):
    path = Path(path) if path else ROOT / "config" / "companies.toml"
    try:
        import tomllib
        with open(path, "rb") as f:
            cfg = tomllib.load(f)
    except ModuleNotFoundError:
        cfg = _mini_toml(path.read_text(encoding="utf-8"))
    cfg.setdefault("settings", {})
    for c in cfg["company"]:
        c.setdefault("web_patterns", {})
    return cfg
