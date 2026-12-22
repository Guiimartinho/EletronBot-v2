#!/usr/bin/env python3
"""The robot does as you do: python mimic.py (--help for the options). The Studio must be running."""
import sys

from ebmimic.__main__ import main

if __name__ == "__main__":
    sys.exit(main())
