"""Small helpers shared by all modules: config loading and logging."""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG = ROOT / "config" / "settings.yaml"


def load_config(path: str | Path | None = None) -> dict[str, Any]:
    """Reads the YAML settings file."""
    with open(path or DEFAULT_CONFIG, encoding="utf-8") as f:
        return yaml.safe_load(f)


def resolve(path: str | Path) -> Path:
    """Paths in the config are relative to the project root."""
    p = Path(path)
    return p if p.is_absolute() else ROOT / p


def timestamp() -> str:
    return datetime.now().strftime("%Y%m%d_%H%M%S")


@dataclass
class ProcessingLog(logging.Handler):
    """Logging handler that keeps every message so it can be written to Excel."""

    records: list[dict[str, str]] = field(default_factory=list)

    def __post_init__(self) -> None:
        logging.Handler.__init__(self)

    def emit(self, record: logging.LogRecord) -> None:
        self.records.append({
            "time": datetime.fromtimestamp(record.created).strftime("%Y-%m-%d %H:%M:%S"),
            "level": record.levelname,
            "step": record.name.split(".")[-1],
            "message": record.getMessage(),
        })

    def __hash__(self) -> int:  # logging needs handlers to be hashable
        return id(self)


def setup_logging(level: int = logging.INFO) -> ProcessingLog:
    """Logs to the console and into a ProcessingLog for the Excel report."""
    log = ProcessingLog()
    root = logging.getLogger("rateflow")
    root.setLevel(level)
    root.handlers.clear()
    console = logging.StreamHandler()
    console.setFormatter(logging.Formatter("%(asctime)s | %(levelname)-7s | %(name)s | %(message)s", "%H:%M:%S"))
    root.addHandler(console)
    root.addHandler(log)
    return log
