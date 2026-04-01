#!/usr/bin/env python3
import subprocess
import sys
import time
import os

PORT = int(os.getenv("DASHBOARD_PORT", "9999"))

# Kill existing
subprocess.run("pkill -f dashboard.py", shell=True, capture_output=True)
time.sleep(1)

# Start new
proc = subprocess.Popen(
    [sys.executable, "dashboard.py"],
    stdout=open("/tmp/dash.log", "w"),
    stderr=subprocess.STDOUT,
    cwd="/Users/uppyp/Desktop/agent for science"
)

print(f"Started dashboard with PID {proc.pid}")
time.sleep(2)

# Test
import urllib.request
try:
    r = urllib.request.urlopen(f"http://localhost:{PORT}/")
    print(f"Status: {r.status}")
    print(f"Length: {len(r.read())}")
except Exception as e:
    print(f"Error: {e}")
