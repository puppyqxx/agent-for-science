#!/usr/bin/env python3
"""Test API response"""
import sys
sys.path.insert(0, '/Users/uppyp/Desktop/agent for science')

from dashboard import get_full_state, ensure_workspace
import json

ensure_workspace()

try:
    state = get_full_state()
    print("✅ get_full_state() success")
    print(f"Topic: {state.get('topic', 'N/A')[:30]}...")
    print(f"Stages: {len(state.get('stages', []))}")
    for s in state.get('stages', []):
        print(f"  - {s['name']}: {s['completed_count']}/{s['total_count']}")
except Exception as e:
    print(f"❌ Error: {e}")
    import traceback
    traceback.print_exc()
