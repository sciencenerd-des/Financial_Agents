#!/usr/bin/env python3
"""
Test script for Financial Agents cronjob integration.
Creates a workflow and verifies the /list endpoint works correctly.
"""

import os
import requests
import sys

GATEWAY_URL = os.getenv("GATEWAY_URL", "http://localhost:8000")
API_KEY = os.getenv("API_KEY", "fa-secure-api-key-change-in-production")
HEADERS = {"X-API-Key": API_KEY}


def test_list_workflows():
    """Test the list workflows endpoint."""
    print("=== Testing /v1/workflows endpoint ===\n")

    # Test 1: List all workflows
    print("1. Listing all workflows...")
    resp = requests.get(f"{GATEWAY_URL}/v1/workflows", headers=HEADERS)
    assert resp.status_code == 200, f"Failed: {resp.text}"
    data = resp.json()
    print(f"   ✓ Found {data['total']} workflow(s)")

    # Test 2: Filter by status
    print("\n2. Filtering by status='created'...")
    resp = requests.get(f"{GATEWAY_URL}/v1/workflows?status=created", headers=HEADERS)
    assert resp.status_code == 200
    data = resp.json()
    print(f"   ✓ Found {data['total']} created workflow(s)")

    # Test 3: Create a new workflow
    print("\n3. Creating new workflow...")
    resp = requests.post(
        f"{GATEWAY_URL}/v1/workflows/start",
        headers=HEADERS,
        json={
            "correlation_id": "cron-test-001",
            "payload": {"origin": "cronjob_test", "symbol": "BANKNIFTY"}
        }
    )
    assert resp.status_code == 200, f"Failed: {resp.text}"
    workflow = resp.json()
    workflow_id = workflow["workflow_id"]
    print(f"   ✓ Created workflow: {workflow_id}")

    # Test 4: Verify workflow appears in list
    print("\n4. Verifying workflow in list...")
    resp = requests.get(f"{GATEWAY_URL}/v1/workflows", headers=HEADERS)
    data = resp.json()
    workflow_ids = [w["workflow_id"] for w in data["workflows"]]
    assert workflow_id in workflow_ids, "Workflow not found in list!"
    print(f"   ✓ Workflow found in list")

    # Test 5: Get specific workflow
    print("\n5. Getting specific workflow...")
    resp = requests.get(f"{GATEWAY_URL}/v1/workflows/{workflow_id}", headers=HEADERS)
    assert resp.status_code == 200
    wf = resp.json()
    assert wf["workflow_id"] == workflow_id
    print(f"   ✓ Workflow retrieved: {wf['status']}")

    print("\n=== All tests passed! ===")
    return True


def simulate_cronjob_check():
    """Simulate what the cronjob does."""
    print("\n=== Simulating Cronjob Check ===\n")

    # Check for pending approvals
    resp = requests.get(f"{GATEWAY_URL}/v1/workflows?status=awaiting_approval", headers=HEADERS)
    data = resp.json()

    if data["total"] > 0:
        print(f"⚠️  {data['total']} workflow(s) awaiting approval:")
        for wf in data["workflows"]:
            print(f"   - {wf['workflow_id']}: {wf.get('reason', 'No reason')}")
    else:
        print("✓ No workflows awaiting approval")

    # Check for blocked workflows
    resp = requests.get(f"{GATEWAY_URL}/v1/workflows?status=blocked", headers=HEADERS)
    data = resp.json()

    if data["total"] > 0:
        print(f"\n🚫 {data['total']} workflow(s) blocked:")
        for wf in data["workflows"]:
            print(f"   - {wf['workflow_id']}: {wf.get('reason', 'No reason')}")
    else:
        print("✓ No blocked workflows")

    # Show all workflows
    resp = requests.get(f"{GATEWAY_URL}/v1/workflows?limit=10", headers=HEADERS)
    data = resp.json()
    print(f"\n📊 Total workflows: {data['total']}")

    return True


if __name__ == "__main__":
    try:
        test_list_workflows()
        simulate_cronjob_check()
        print("\n✅ All integration tests passed!")
        sys.exit(0)
    except Exception as e:
        print(f"\n❌ Test failed: {e}")
        sys.exit(1)
