"""Connect the ragpack MCP server to AI clients by editing only their `ragpack` entry."""

import json
import os
import re
import shutil
import sys
import tomllib
from pathlib import Path


def _appdata() -> Path:
    return Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))


# Locations documented by each client; re-check when a client changes them.
CLIENTS = {
    "claude-code": lambda: Path.home() / ".claude.json",
    "claude-desktop": lambda: _appdata() / "Claude" / "claude_desktop_config.json",
    "codex": lambda: Path.home() / ".codex" / "config.toml",
    # Antigravity reads ~/.gemini/config/mcp_config.json (verified 2026-12-18; the file under
    # ~/.gemini/antigravity/ is not the one its MCP Servers panel loads).
    "antigravity": lambda: Path.home() / ".gemini" / "config" / "mcp_config.json",
}


def server_command() -> tuple[str, list[str]]:
    """The installed sidecar runs as itself; a development checkout runs through Python."""
    if getattr(sys, "frozen", False):
        return sys.executable, ["mcp"]
    return sys.executable, ["-m", "ragpack", "mcp"]


def _path(client: str) -> Path:
    if client not in CLIENTS:
        raise ValueError(f"unknown client {client!r}; choose one of {', '.join(CLIENTS)}")
    return CLIENTS[client]()


def _installed(client: str, path: Path) -> bool:
    folder = Path.home() / ".claude" if client == "claude-code" else path.parent
    return path.is_file() or folder.is_dir()


def _read(path: Path) -> tuple[str, object]:
    text = path.read_text(encoding="utf-8") if path.is_file() else ""
    try:
        data = tomllib.loads(text) if path.suffix == ".toml" else (json.loads(text) if text.strip() else {})
    except (json.JSONDecodeError, tomllib.TOMLDecodeError) as e:
        raise ValueError(f"cannot parse {path}: {e}; nothing was changed")
    return text, data


def status(client: str) -> dict:
    path = _path(client)
    result = {"client": client, "config_path": str(path)}
    if not _installed(client, path):
        return {**result, "status": "not-found"}
    try:
        _, data = _read(path)
    except ValueError as e:
        return {**result, "status": "not-connected", "error": str(e)}
    servers = data.get("mcp_servers" if path.suffix == ".toml" else "mcpServers") or {}
    return {**result, "status": "connected" if "ragpack" in servers else "not-connected"}


def _toml_without(text: str) -> str:
    return re.sub(r"(?ms)^\[mcp_servers\.ragpack\]\s*\n.*?(?=^\[|\Z)", "", text).rstrip() + "\n"


def _write(client: str, connect: bool) -> dict:
    path = _path(client)
    if not _installed(client, path):
        raise ValueError(f"{client} is not installed (no {path.parent})")
    text, data = _read(path)
    if path.suffix == ".toml":
        new = _toml_without(text)
        if connect:
            cmd, args = server_command()
            new += f"\n[mcp_servers.ragpack]\ncommand = {json.dumps(cmd)}\nargs = {json.dumps(args)}\n"
        tomllib.loads(new)  # never write an invalid file
    else:
        servers = data.setdefault("mcpServers", {})
        servers.pop("ragpack", None)
        if connect:
            cmd, args = server_command()
            servers["ragpack"] = {"type": "stdio", "command": cmd, "args": args} if client == "claude-code" \
                else {"command": cmd, "args": args}
        new = json.dumps(data, indent=2) + "\n"
    backup = None
    if path.is_file():
        backup = path.with_name(path.name + ".ragpack-backup")
        shutil.copy2(path, backup)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(new, encoding="utf-8")
    return {"client": client, "status": "connected" if connect else "not-connected",
            "backup": str(backup) if backup else None, "restart_needed": True}


def connect(client: str) -> dict:
    return _write(client, True)


def disconnect(client: str) -> dict:
    return _write(client, False)


def list_clients() -> list[dict]:
    return [status(c) for c in CLIENTS]
