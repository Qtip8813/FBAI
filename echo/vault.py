"""Writes decisions/executions into an Obsidian vault as markdown notes (write-only; the bot never reads the vault)."""
from __future__ import annotations

import re
from pathlib import Path

import yaml

from .broker import ExecutionResult
from .schemas import Decision


def _safe(s: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]", "_", s)[:40] or "x"


def _fence(text: str) -> str:
    """Untrusted text goes in a ```text block; neutralise any fence it contains."""
    return "```text\n" + text.replace("```", "'''") + "\n```"


def _front(d: dict) -> str:
    return "---\n" + yaml.safe_dump(d, sort_keys=False, allow_unicode=False, default_flow_style=False) + "---\n"


class VaultWriter:
    def __init__(self, root: str | Path):
        self.root = Path(root)

    def _put(self, rel: str, body: str) -> Path:
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(body)
        return p

    def _asset_note(self, asset: str) -> None:
        a = self.root / "Assets" / f"{_safe(asset)}.md"
        if not a.exists():
            self._put(f"Assets/{_safe(asset)}.md", f"# {asset}\n\nDecisions and executions link here via backlinks.\n")

    def write_decision(self, d: Decision) -> Path:
        sym = _safe(d.asset)
        name = f"{d.decided_at:%Y-%m-%d}/{d.decided_at:%H%M%S}-{sym}-{d.action.value}"
        fm = {
            "type": "decision", "asset": d.asset, "direction": d.direction.value, "action": d.action.value,
            "mode": d.mode, "research_score": d.research_score, "risk_score": d.risk_score,
            "reason_codes": sorted({r.code.value for r in d.reasons}),
            "notional_usd": d.order.notional_usd if d.order else None,
            "stop_price": d.order.stop_price if d.order else None,
            "decided_at": d.decided_at.isoformat(),
        }
        lines = [_front(fm), f"# {d.action.value} {d.direction.value} [[{sym}]]\n"]
        if d.reasons:
            lines.append("## Reasons\n")
            lines += [f"- **{r.code.value}**: {r.detail[:200].replace(chr(10), ' ')}" for r in d.reasons]
        lines.append("\n## Agent reports (untrusted text, stored verbatim)\n")
        for r in d.reports:
            lines.append(f"### {r.role}: {r.bias.value} {r.confidence_score}\n")
            lines.append(_fence("\n".join([*r.key_points, "", r.reasoning])))
        self._asset_note(d.asset)
        return self._put(f"Decisions/{name}.md", "\n".join(lines) + "\n")

    def write_execution(self, r: ExecutionResult, when: str) -> Path:
        sym = _safe(r.asset)
        fm = {"type": "execution", "asset": r.asset, "ok": r.ok, "filled_qty": r.filled_qty,
              "avg_price": r.avg_price, "stop_price": r.stop_price, "flattened": r.flattened,
              "entry_order_id": r.entry_order_id, "stop_order_id": r.stop_order_id}
        body = [_front(fm), f"# Execution [[{sym}]] ok={r.ok}\n"]
        body += [f"- **{x.code.value}**: {x.detail[:300].replace(chr(10), ' ')}" for x in r.reasons]
        self._asset_note(r.asset)
        return self._put(f"Executions/{_safe(when)}-{sym}.md", "\n".join(body) + "\n")
