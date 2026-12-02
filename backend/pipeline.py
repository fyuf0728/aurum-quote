"""CLI shortcut so `python pipeline.py 600519` works directly from `backend/`."""
from app.intel.pipeline import main

if __name__ == "__main__":
    raise SystemExit(main())
