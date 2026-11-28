"""Preview the dashboard with SAMPLE data (no keys, no network, no trading).  python scripts/ui_demo.py"""
import json
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from echo.state import StateStore
from echo.ui.server import make_server

tmp = Path(tempfile.mkdtemp())
store, jd = StateStore(tmp / "state"), tmp / "journal"
jd.mkdir()
now = datetime.now(timezone.utc).isoformat()
store.write_status({
    "updated_at": now, "action": "cycle (1 candidates)", "error": "", "mode": "live", "paper_endpoint": True, "killed": False,
    "market_open": True, "equity": 20.31, "cycles": 42, "candidates_today": 3,
    "positions": [{"symbol": "NVDA", "qty": 0.0521, "avg_entry": 191.9, "price": 193.4, "market_value": 10.08, "unrealized_pl": 0.08}],
    "breaker": {"session_start_equity": 20.0, "peak_equity": 20.31, "equity": 20.31, "consecutive_losses": 0, "halted": False, "tripped": False, "detail": ""},
    "market": [
        {"symbol": "NVDA", "price": 193.4, "volume_ratio": 2.4, "rsi14": 68, "vs_20d_high": 0.8, "atr_pct": 2.9, "status": "held"},
        {"symbol": "AMD", "price": 171.2, "volume_ratio": 2.2, "rsi14": 71, "vs_20d_high": 1.3, "atr_pct": 3.4, "status": "TRIGGER volume_spike(2.2x)+breakout_20d(+1.30%)"},
        {"symbol": "SPY", "price": 601.1, "volume_ratio": 0.9, "rsi14": 55, "vs_20d_high": -1.1, "atr_pct": 0.9, "status": "no trigger"},
        {"symbol": "TSLA", "price": 412.0, "volume_ratio": 1.1, "rsi14": 84, "vs_20d_high": 2.0, "atr_pct": 4.1, "status": "overextended"},
        {"symbol": "AAPL", "status": "cooldown"}],
    "settings": {"mode": "live", "paper_endpoint": True, "live_research_threshold": 85, "risk_score_threshold": 70,
                 "risk_per_trade_pct": 1.0, "max_position_pct": 50, "stop_loss_pct": 1.5, "max_open_positions": 1,
                 "max_consecutive_losses": 3, "model": "claude-opus-5-5", "watchlist": ["SPY", "AMD", "NVDA"]},
})
rows = [
    {"decided_at": now, "asset": "NVDA", "direction": "LONG", "action": "LIVE", "mode": "live", "research_score": 88.5, "risk_score": 78,
     "reasons": [], "order": {"notional_usd": 10.0, "stop_price": 189.0, "stop_loss_pct": 1.5, "risk_usd": 0.15},
     "reports": [{"role": "quant", "bias": "BULLISH", "confidence_score": 90, "key_points": ["breakout on 2.4x volume", "above SMA20/50"]},
                 {"role": "risk", "bias": "BULLISH", "confidence_score": 78, "key_points": ["earnings in 9 days"]}]},
    {"decided_at": now, "asset": "TSLA", "direction": "LONG", "action": "REJECT", "mode": "live", "research_score": 71, "risk_score": 55,
     "reasons": [{"code": "FC_RISK_SCORE", "detail": "55 < 70"}, {"code": "FC_DIRECTION", "detail": "['sentiment'] not BULLISH"}], "order": None, "reports": []},
    {"decided_at": now, "asset": "AMD", "direction": "LONG", "action": "PAPER", "mode": "live", "research_score": 79, "risk_score": 74,
     "reasons": [{"code": "PAPER_BELOW_LIVE", "detail": "79.0 < 85"}], "order": None, "reports": []}]
(jd / f"{datetime.now(timezone.utc):%Y-%m-%d}.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n")
srv = make_server(store, jd, port=8765)
print("SAMPLE DATA dashboard: http://127.0.0.1:8765   (compact overlay: ?compact)")
srv.serve_forever()
