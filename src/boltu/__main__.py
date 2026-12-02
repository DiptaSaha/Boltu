"""Module entrypoint for `python -m boltu`."""

from __future__ import annotations

import sys

from boltu.app import main

if __name__ == "__main__":
    raise SystemExit(main())
