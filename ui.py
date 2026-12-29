"""
Entry point for Streamlit application.
This file re-exports the main UI from the organized src/ui/ directory.
"""

import sys
import runpy
from pathlib import Path

# Add project root to path
project_root = Path(__file__).parent
sys.path.insert(0, str(project_root))

# Execute the actual Streamlit app module on every rerun.
# Importing with "from ... import *" can use Python's module cache,
# which prevents top-level UI code from re-running after widget clicks.
runpy.run_module("src.ui.ui", run_name="__main__")
