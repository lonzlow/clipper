"""Load creator and app config, and .env keys."""
from __future__ import annotations

import os
import tomllib
from pathlib import Path

from pydantic import ValidationError

from clipper.models import AppConfig, CreatorConfig


def _read_toml(path: Path) -> dict:
    if not path.exists():
        raise FileNotFoundError(f"config file not found: {path}")
    with path.open("rb") as f:
        return tomllib.load(f)


def load_creator(slug: str, root: Path) -> CreatorConfig:
    path = root / "creators" / f"{slug}.toml"
    try:
        return CreatorConfig.model_validate(_read_toml(path))
    except ValidationError as e:
        details = "; ".join(f"{'.'.join(map(str, err['loc']))}: {err['msg']}" for err in e.errors())
        raise ValueError(f"{path.name}: {details}") from e


def load_app_config(root: Path) -> AppConfig:
    try:
        return AppConfig.model_validate(_read_toml(root / "config.toml"))
    except ValidationError as e:
        details = "; ".join(f"{'.'.join(map(str, err['loc']))}: {err['msg']}" for err in e.errors())
        raise ValueError(f"config.toml: {details}") from e


def load_env(path: Path) -> None:
    """Load KEY=VALUE lines into os.environ without overriding values already set."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        os.environ.setdefault(key.strip(), value)
