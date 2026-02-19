#!/usr/bin/env python3
"""
Test script for Upwork Scanner timeout fixes
Verifies all timing requirements
"""

import subprocess
import time
import sys

def run_test(name, args, expected_max):
    """Run a test and verify execution time"""
    print(f"\n{'='*60}")
    print(f"TEST: {name}")
    print(f"Expected: <{expected_max}s")
    print('='*60)
    
    start = time.time()
    result = subprocess.run(
        ['python3', 'scripts/upwork_scanner_browser.py'] + args,
        capture_output=True,
        text=True,
        timeout=expected_max + 10  # Hard kill buffer
    )
    elapsed = time.time() - start
    
    print(f"Exit code: {result.returncode}")
    print(f"Execution time: {elapsed:.1f}s")
    print(result.stdout[-500:] if len(result.stdout) > 500 else result.stdout)
    if result.stderr:
        print("STDERR:", result.stderr[-200:])
    
    passed = elapsed < expected_max
    status = "✅ PASS" if passed else "❌ FAIL"
    print(f"{status} (required <{expected_max}s, got {elapsed:.1f}s)")
    
    return passed, elapsed

def main():
    print("🧪 Upwork Scanner Timeout Fix Tests")
    print("Testing all timing requirements...")
    
    results = []
    
    # Test 1: No jobs scenario (HTTP only, should be <5s)
    passed, t = run_test(
        "No Jobs - HTTP Quick Exit",
        ['--search', 'xyzxyzxyz12345', '--max-time', '60'],
        5.0
    )
    results.append(("No jobs HTTP", passed, t))
    
    # Test 2: Single search term (<30s)
    passed, t = run_test(
        "Single Search Term",
        ['--search', 'python', '--max-time', '30'],
        30.0
    )
    results.append(("Single search", passed, t))
    
    # Test 3: Multiple search terms with early exit (<60s)
    passed, t = run_test(
        "Multiple Terms with Early Exit",
        ['--search', 'python', 'excel', 'data', '--max-time', '60'],
        60.0
    )
    results.append(("Multiple terms", passed, t))
    
    # Test 4: Full scan (<90s)
    passed, t = run_test(
        "Full Scan (All Terms)",
        ['--search', 'python automation', 'excel vba', 'data scraping', 'api development', '--max-time', '90'],
        90.0
    )
    results.append(("Full scan", passed, t))
    
    # Summary
    print("\n" + "="*60)
    print("📊 TEST SUMMARY")
    print("="*60)
    
    for name, passed, t in results:
        status = "✅" if passed else "❌"
        print(f"{status} {name}: {t:.1f}s")
    
    all_passed = all(p for _, p, _ in results)
    
    print("\n" + "="*60)
    if all_passed:
        print("🎉 ALL TESTS PASSED!")
        print("Timeout fixes working correctly.")
        return 0
    else:
        print("⚠️  SOME TESTS FAILED")
        print("Review timing requirements.")
        return 1

if __name__ == "__main__":
    sys.exit(main())
