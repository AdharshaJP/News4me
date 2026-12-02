"""Convenience wrapper: python scripts/seed.py  (same as `cd backend && python -m app.seed`)."""
import os
import subprocess
import sys

backend = os.path.join(os.path.dirname(__file__), "..", "backend")
sys.exit(subprocess.call([sys.executable, "-m", "app.seed"], cwd=backend))
