"""Entry point for the bundled interpreter without an editable installation."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))
from data_agent_baseline.cli import main

if __name__ == "__main__":
    main()
