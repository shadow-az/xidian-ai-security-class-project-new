"""Run the tests with the same module search path as the workflow server."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "workflow"))
