"""Read-only: run the Scout once against live Alpaca data and print candidates + features. No LLM, no orders.

  export ALPACA_API_KEY=... ALPACA_SECRET_KEY=...
  python scripts/scan_once.py
"""
import asyncio
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from echo.config import load_config
from echo.data import AlpacaData
from echo.scout import Scout


async def main() -> None:
    cfg = load_config("config.yaml")
    data = AlpacaData.from_env()
    hits = await Scout(data, cfg).scan(datetime.now(timezone.utc))
    if not hits:
        print("no candidates (market closed, stale prices, or nothing triggered)")
    for h in hits:
        print(h.opportunity.asset, h.opportunity.trigger)
        print(json.dumps(h.features, indent=2))
        print("news:", await data.news(h.opportunity.asset, 3))


asyncio.run(main())
