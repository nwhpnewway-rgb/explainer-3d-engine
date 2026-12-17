"""CLI entrypoint for `python3 -m sfx_kit`."""

from __future__ import annotations

import sys

from .wyzowl_sfx import main

if __name__ == "__main__":
    sys.exit(main())
