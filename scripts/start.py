"""One-command setup + run for Echo.  Keys are read from the environment or a git-ignored .env file;
anything missing is prompted for (secrets are not echoed) and can be saved to .env (chmod 600).

  python scripts/start.py            # check keys -> smoke test -> scan -> ask before starting the bot
  python scripts/start.py --smoke    # only the read-only Alpaca check
  python scripts/start.py --scan     # only the Scout scan (no LLM, no orders)
  python scripts/start.py --order    # smoke test + a $1 paper order with stop, then flatten
  python scripts/start.py --bot      # start the bot + dashboard (asks to confirm)
"""
import argparse
import getpass
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ENV_FILE = ROOT / ".env"
NEEDS = {  # name -> (prompt, secret?, required for)
    "ALPACA_API_KEY": ("Alpaca paper Key ID", False, {"smoke", "scan", "order", "bot"}),
    "ALPACA_SECRET_KEY": ("Alpaca paper Secret Key", True, {"smoke", "scan", "order", "bot"}),
    "ANTHROPIC_API_KEY": ("Anthropic API key", True, {"bot"}),
}


def load_env() -> None:
    if not ENV_FILE.exists():
        return
    for line in ENV_FILE.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip("'\""))


def ensure_keys(step: str) -> None:
    new: dict[str, str] = {}
    for name, (label, secret, steps) in NEEDS.items():
        if step in steps and not os.environ.get(name):
            val = (getpass.getpass if secret else input)(f"{label}: ").strip()
            if not val:
                sys.exit(f"{name} is required for '{step}'.")
            os.environ[name] = new[name] = val
    if new and input("Save to .env (git-ignored, chmod 600)? [y/N] ").lower() == "y":
        existing = ENV_FILE.read_text() if ENV_FILE.exists() else ""
        ENV_FILE.write_text(existing + "".join(f"{k}={v}\n" for k, v in new.items()))
        ENV_FILE.chmod(0o600)
        print(f"saved to {ENV_FILE}")


def run(script: str, *args: str) -> int:
    return subprocess.call([sys.executable, str(ROOT / "scripts" / script), *args], cwd=ROOT)


def check_deps() -> None:
    try:
        import alpaca, anthropic, pydantic, yaml  # noqa: F401
    except ImportError:
        print("installing dependencies...")
        subprocess.check_call([sys.executable, "-m", "pip", "install", "-e", str(ROOT)])


def confirm_bot() -> bool:
    sys.path.insert(0, str(ROOT))
    from echo.config import load_config
    c = load_config(ROOT / "config.yaml")
    where = "LIVE MONEY endpoint" if not c.broker.paper else "Alpaca PAPER account"
    print(f"\nmode={c.system.mode} | {where} | virtual equity cap={c.risk_management.equity_cap_usd}")
    if c.system.mode == "paper":
        print("mode 'paper' = DRY RUN: decisions are logged, no orders are placed.")
    if not c.broker.paper and os.environ.get("ECHO_ALLOW_LIVE_BROKER") != "yes":
        print("live endpoint is blocked (needs ECHO_ALLOW_LIVE_BROKER=yes)."); return False
    print("Each candidate costs ~4 Claude calls (cap: %d candidates/day)." % c.scout.max_candidates_per_day)
    return input("Start the bot? [y/N] ").lower() == "y"


def main() -> None:
    ap = argparse.ArgumentParser()
    for f in ("smoke", "scan", "order", "bot"):
        ap.add_argument(f"--{f}", action="store_true")
    a = ap.parse_args()
    load_env()
    check_deps()
    only = a.smoke or a.scan or a.order or a.bot

    if a.smoke or a.order or not only:
        ensure_keys("order" if a.order else "smoke")
        if run("alpaca_smoke.py", *(["--order"] if a.order else [])):
            sys.exit("Alpaca smoke test failed: check the keys are PAPER keys.")
    if a.scan or not only:
        ensure_keys("scan")
        run("scan_once.py")
    if a.bot or not only:
        ensure_keys("bot")
        if confirm_bot():
            run("run_bot.py")


if __name__ == "__main__":
    main()
