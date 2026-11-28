"""Human-only: clear a max-drawdown halt / cooldown after you've reviewed what happened."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from echo.config import load_config
from echo.state import StateStore

cfg = load_config("config.yaml")
store = StateStore(cfg.schedule.state_dir)
st = store.load()
if st.breaker:
    st.breaker.update(halted=False, cooldown_until=None, consecutive_losses=0)
    store.save(st)
    print("breaker reset")
else:
    print("no breaker state")
