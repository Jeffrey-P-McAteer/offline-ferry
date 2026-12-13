#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.10"
# dependencies = [
#
# ]
# ///


import os
import sys
import subprocess
import shlex

def cmd(*args):
  args = list(a for a in args if not a is None)
  print(f'> {shlex.join(args)}')
  try:
    subprocess.run(args, check=True)
  except:
    sys.exit(1)


cmd('cargo', 'build', '--release')



