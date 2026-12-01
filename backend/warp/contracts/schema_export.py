"""Generate the committed JSON Schemas in /contracts from the Pydantic models (never hand-edit them)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from pydantic import BaseModel

from warp.contracts.agents import AgentResult
from warp.contracts.base import SCHEMA_VERSION
from warp.contracts.events import CandidateEvent
from warp.contracts.jobs import JobEnvelope
from warp.contracts.lifecycle import SignalEvent
from warp.contracts.proposal import TradeProposal
from warp.contracts.risk import RiskCheckInput, RiskDecision
from warp.contracts.telegram import TelegramSignalMessage

CONTRACTS: dict[str, type[BaseModel]] = {
    "candidate_event": CandidateEvent,
    "agent_result": AgentResult,
    "trade_proposal": TradeProposal,
    "risk_check_input": RiskCheckInput,
    "risk_decision": RiskDecision,
    "telegram_signal_message": TelegramSignalMessage,
    "job_envelope": JobEnvelope,
    "signal_event": SignalEvent,
}


def render(name: str, model: type[BaseModel]) -> str:
    schema = model.model_json_schema(mode="validation")
    schema["$schema"] = "https://json-schema.org/draft/2020-12/schema"
    schema["$id"] = f"https://warp.local/contracts/{name}.schema.json"
    schema["x-schema-version"] = SCHEMA_VERSION
    return json.dumps(schema, indent=2, sort_keys=True) + "\n"


def write_all(out_dir: Path) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    written = []
    for name, model in CONTRACTS.items():
        path = out_dir / f"{name}.schema.json"
        path.write_text(render(name, model))
        written.append(path)
    return written


def stale(out_dir: Path) -> list[str]:
    return [
        name
        for name, model in CONTRACTS.items()
        if not (p := out_dir / f"{name}.schema.json").is_file() or p.read_text() != render(name, model)
    ]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="warp-schemas")
    parser.add_argument("--out", default="contracts", type=Path)
    parser.add_argument("--check", action="store_true", help="fail if committed schemas are stale")
    args = parser.parse_args(argv)
    if args.check:
        bad = stale(args.out)
        for name in bad:
            print(f"stale schema: {name}")
        return 1 if bad else 0
    for path in write_all(args.out):
        print(f"wrote {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
