#!/usr/bin/env python3
"""Compatibility entry point; implementation lives in airreps/."""
from airreps.preflight import main

if __name__ == '__main__':
    raise SystemExit(main())
