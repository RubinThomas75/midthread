import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOY = ROOT / "examples" / "toy"
SAGE = ROOT / "examples" / "sage"
for path in (TOY, SAGE):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))
