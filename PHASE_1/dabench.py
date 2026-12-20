"""Entry point for the bundled interpreter without an editable installation."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))
from data_agent_baseline.cli import main

if __name__ == "__main__":
    main()
