#!/usr/bin/env python3
"""Skill 入口：转发到仓库 scripts/eval_suite.py。"""
import subprocess
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[4]
raise SystemExit(subprocess.call([sys.executable, str(root / "scripts" / "eval_suite.py"), *sys.argv[1:]]))
