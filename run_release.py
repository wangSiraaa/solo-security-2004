#!/usr/bin/env python3
"""Entry point for the release drill: ``python3 run_release.py``.

Runs the four drill cases plus negative controls using the existing
``changebook`` catalog/preview CLI and the releasegate independence gate,
then writes all records under ``release/runs`` and ``release/OUTCOMES.json``.
Standard library only; Python 3.10+.
"""

from releasegate.runner import main

if __name__ == "__main__":
    raise SystemExit(main())
