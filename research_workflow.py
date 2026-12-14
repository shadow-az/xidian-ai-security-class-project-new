"""Keep the original command-line entry point after moving the application."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent / "workflow"))
from workflow.research_workflow import *

if __name__ == "__main__":
    main()
