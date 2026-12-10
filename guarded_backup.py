#!/usr/bin/env python3
"""Compatibility entry point; implementation lives in airreps/."""
from airreps.guarded_backup import main

if __name__ == '__main__':
    raise SystemExit(main())
