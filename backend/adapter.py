"""CLI shortcut so `python adapter.py 600519` works directly from `backend/`."""
from app.intel.adapter import main

if __name__ == "__main__":
    raise SystemExit(main())
