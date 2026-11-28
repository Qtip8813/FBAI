"""Run the bot: scheduler loop + local dashboard.

  export ALPACA_API_KEY=... ALPACA_SECRET_KEY=... ANTHROPIC_API_KEY=...
  python scripts/run_bot.py            # dashboard at http://127.0.0.1:8765  (add ?compact for the small overlay)

Kill switch: touch state/KILL (or the dashboard button). Remove the file to resume.
"""
import asyncio
import sys
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from echo.agents.llm import build_claude_agents
from echo.broker import AlpacaBroker
from echo.config import load_config
from echo.data import AlpacaData
from echo.journal import Journal
from echo.orchestrator import Echo
from echo.scheduler import Scheduler
from echo.scout import Scout
from echo.state import StateStore
from echo.ui.server import make_server
from echo.vault import VaultWriter


def main() -> None:
    cfg = load_config("config.yaml")
    broker, data = AlpacaBroker.from_env(cfg), AlpacaData.from_env()
    store = StateStore(cfg.schedule.state_dir)
    echo = Echo(cfg, build_claude_agents(cfg), broker.get_price,
                journal=Journal(cfg.journal.dir), broker=broker, vault=VaultWriter("vault"))
    sched = Scheduler(cfg, echo, Scout(data, cfg), data, broker, store)
    srv = make_server(store, cfg.journal.dir, cfg.ui.host, cfg.ui.port)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    print(f"mode={cfg.system.mode} paper_endpoint={cfg.broker.paper}  dashboard: http://{cfg.ui.host}:{cfg.ui.port}")
    asyncio.run(sched.run_forever())


if __name__ == "__main__":
    main()
