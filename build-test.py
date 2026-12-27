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

def os_binary_name():
  if sys.platform == "linux" or sys.platform == "linux2":
    return "ferry-linux"
  elif sys.platform == "darwin":
    return "ferry-linux"
  elif sys.platform == "win32":
    return "ferry-linux.exe"
  else:
    raise Excpetion(f'Unknown OS: sys.platform={sys.platform}')

cmd('cargo', 'build', '--release')

cmd(os.path.abspath(os.path.join('target', 'release', os_binary_name())), *sys.argv[1:] )


