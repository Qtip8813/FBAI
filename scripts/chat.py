"""Group chat with several models at once.  Buddy list: chatroom.yaml.  Keys: env vars or .env.

  python scripts/chat.py                # open http://127.0.0.1:8770
  python scripts/chat.py --demo         # canned replies, no keys, no network
  python scripts/chat.py --models GPT   # list the model ids that buddy's key can use
"""
import argparse
import sys
import tempfile
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from chatroom.config import load  # noqa: E402
from chatroom.providers import build  # noqa: E402
from chatroom.room import Hub  # noqa: E402
from chatroom.server import make_server  # noqa: E402
from start import load_env  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", default=ROOT / "chatroom.yaml")
    ap.add_argument("--demo", action="store_true")
    ap.add_argument("--models", metavar="NAME")
    ap.add_argument("--port", type=int)
    ap.add_argument("--no-browser", action="store_true")
    a = ap.parse_args()
    load_env()
    cfg = load(a.config)
    if a.models:
        b = next((b for b in cfg.buddies if b.name.lower() == a.models.lower()), None)
        if b is None:
            sys.exit(f"no buddy named {a.models}")
        print("\n".join(sorted(build(b).models())))
        return
    if a.demo:
        cfg.buddies = [b.model_copy(update={"provider": "demo", "model": "demo"}) for b in cfg.buddies]
        cfg.history_dir = tempfile.mkdtemp(prefix="chat-demo-")
    elif not Path(cfg.history_dir).is_absolute():
        cfg.history_dir = str(ROOT / cfg.history_dir)
    hub = Hub(cfg, {b.name: build(b) for b in cfg.buddies})
    srv = make_server(hub, cfg.host, a.port or cfg.port)
    url = f"http://127.0.0.1:{srv.server_address[1]}"
    print(f"{'DEMO ' if a.demo else ''}chat: {url}   (Ctrl+C to quit)")
    for p in hub.presence():
        print(f"  {p['name']:<10} {p['status']:<8} {p['why'] or p['model']}")
    if not a.no_browser:
        webbrowser.open(url)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
