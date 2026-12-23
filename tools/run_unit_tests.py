#!/usr/bin/env python3
"""Run mock-based rules/security suites in separate processes, without a live site."""
import os
import pathlib
import subprocess
import sys

root=pathlib.Path(__file__).resolve().parents[1]
files=sorted((root/'tests').rglob('test_*.py'))
for p in files:
    # Loaded as a module, not run as a script: a script stops at its unittest.main(), so tests written below it never ran.
    env=dict(os.environ,PYTHONPATH=os.pathsep.join([str(p.parent),str(root),os.environ.get('PYTHONPATH','')]))
    result=subprocess.run([sys.executable,'-m','unittest',p.stem],cwd=root,env=env)
    if result.returncode:raise SystemExit(result.returncode)
print(f'{len(files)} isolated test suites passed; no live database used')
