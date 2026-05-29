from __future__ import annotations

from copy import deepcopy
from pathlib import Path
from typing import Any

import yaml


DEFAULT_CONFIG: dict[str, Any] = {
    "launcher": {
        "worker_startup_timeout_s": 10.0,
        "shutdown_timeout_s": 5.0,
    },
    "worker": {
        "endpoint": "tcp://127.0.0.1:5555",
        "request_timeout_ms": 30000,
    },
    "mcp": {
        "host": "0.0.0.0",
        "port": 8050,
        "path": "/mcp",
    },
    "artifacts": {
        "output_dir": "./artifacts",
    },
    "safety": {
        "simulation_mode": True,
        "allow_hardware_moves": False,
    },
    "tools": {
        "acquire_image_defaults": {
            "x_center": 0.0,
            "y_center": 0.0,
            "size_x": 10.0,
            "size_y": 10.0,
            "scan_step": 0.1,
            "exposure_time_s": 1.0,
        },
    },
}


def deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    merged = deepcopy(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = deep_merge(merged[key], value)
        else:
            merged[key] = value
    return merged


def load_config(path: str | None) -> dict[str, Any]:
    config = deepcopy(DEFAULT_CONFIG)
    if not path:
        return config

    config_path = Path(path)
    with config_path.open("r", encoding="utf-8") as stream:
        loaded = yaml.safe_load(stream) or {}
    if not isinstance(loaded, dict):
        raise ValueError(f"Config file must contain a YAML mapping: {config_path}")
    return deep_merge(config, loaded)


def ensure_artifact_dir(config: dict[str, Any]) -> Path:
    output_dir = Path(config["artifacts"]["output_dir"]).expanduser().resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    return output_dir
