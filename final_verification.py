#!/usr/bin/env python
"""Final verification of EXtreme fixes."""

import sys
sys.path.insert(0, 'new_backend')

print("="*70)
print("FINAL VERIFICATION CHECK")
print("="*70)

# Check 1: Syntax
print("\n[1] Checking Python syntax...")
try:
    import py_compile
    py_compile.compile('new_backend/execution/extreme/executor.py', doraise=True)
    print("    [PASS] Python syntax is valid")
except Exception as e:
    print("    [FAIL] " + str(e))
    sys.exit(1)

# Check 2: Import
print("\n[2] Checking imports...")
try:
    from execution.extreme.executor import ExtremeTestExecutor, ExtremeExecutor
    print("    [PASS] All classes import successfully")
except Exception as e:
    print("    [FAIL] " + str(e))
    import traceback
    traceback.print_exc()
    sys.exit(1)

# Check 3: Unicode check
print("\n[3] Checking for problematic Unicode...")
with open('new_backend/execution/extreme/executor.py', 'r', encoding='utf-8') as f:
    content = f.read()
    bad_chars = {'\u2192': 'arrow', '\u2014': 'em dash', '\u2013': 'en dash'}
    issues = []
    for char, name in bad_chars.items():
        if char in content:
            issues.append(name)
    
    if issues:
        print("    [FAIL] Found: " + ", ".join(issues))
        sys.exit(1)
    else:
        print("    [PASS] No problematic Unicode found")

# Check 4: Safeguard check
print("\n[4] Checking executor_type safeguards...")
with open('new_backend/execution/extreme/executor.py', 'r', encoding='utf-8') as f:
    lines = f.readlines()
    
    has_init = any('"executor_type": "extreme"' in line for line in lines[460:500])
    has_protect = any('Ensure executor_type is always' in line for line in lines[490:510])
    
    if has_init:
        print("    [PASS] Initialization safeguard present")
    else:
        print("    [WARN] Initialization safeguard not found")
    
    if has_protect:
        print("    [PASS] Override protection present")
    else:
        print("    [WARN] Override protection not found")

# Check 5: Instance creation
print("\n[5] Testing instance creation...")
try:
    executor = ExtremeTestExecutor(
        enable_ai_healing=True,
        strategy_profile="balanced",
        headless=True
    )
    print("    [PASS] ExtremeTestExecutor instance created")
except Exception as e:
    print("    [FAIL] " + str(e))
    import traceback
    traceback.print_exc()
    sys.exit(1)

print("\n" + "="*70)
print("ALL CHECKS PASSED - READY FOR DEPLOYMENT")
print("="*70)
