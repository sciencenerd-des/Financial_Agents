#!/usr/bin/env bash
# Financial Agents Cronjob - Check workflows and trigger actions
# Usage: check_workflows.sh [--status=<status>] [--action]

set -euo pipefail

GATEWAY_URL="${GATEWAY_URL:-http://localhost:8000}"
STATUS_FILTER="${1:-}"

# Parse args
if [[ "${1:-}" == --status=* ]]; then
    STATUS_FILTER="${1#*=}"
fi

RUN_ACTION=false
if [[ "${2:-}" == --action ]]; then
    RUN_ACTION=true
fi

echo "=== Financial Agents Cronjob ==="
echo "Time: $(date -Iseconds)"
echo "Gateway: $GATEWAY_URL"
echo ""

# Build query string
QUERY=""
if [[ -n "$STATUS_FILTER" ]]; then
    QUERY="?status=$STATUS_FILTER"
    echo "Filtering by status: $STATUS_FILTER"
fi

# Fetch workflows
RESPONSE=$(curl -s "$GATEWAY_URL/v1/workflows$QUERY" || echo '{"workflows":[],"total":0}')
TOTAL=$(echo "$RESPONSE" | jq -r '.total // 0')

echo "Found $TOTAL workflow(s)"
echo ""

if [[ "$TOTAL" -eq 0 ]]; then
    echo "No workflows to process."
    exit 0
fi

# Display workflows
echo "$RESPONSE" | jq -r '.workflows[] | "\(.workflow_id) | \(.status) | \(.correlation_id) | Created: \(.created_at)"'
echo ""

# Check for pending approvals
AWAITING=$(echo "$RESPONSE" | jq -r '[.workflows[] | select(.status == "awaiting_approval")] | length')
if [[ "$AWAITING" -gt 0 ]]; then
    echo "⚠️  $AWAITING workflow(s) awaiting approval!"
    echo ""
    echo "$RESPONSE" | jq -r '.workflows[] | select(.status == "awaiting_approval") | "  → \(.workflow_id) - Token: \(.approval_token)"'
    echo ""
fi

# Check for blocked workflows
BLOCKED=$(echo "$RESPONSE" | jq -r '[.workflows[] | select(.status == "blocked")] | length')
if [[ "$BLOCKED" -gt 0 ]]; then
    echo "🚫 $BLOCKED workflow(s) blocked by risk controls"
    echo ""
fi

# Action mode: trigger pre-market workflow if none exist today
if [[ "$RUN_ACTION" == true ]]; then
    echo "=== Action Mode ==="
    
    # Check if pre-market has run today
    TODAY=$(date +%Y-%m-%d)
    PREMARKET_COUNT=$(echo "$RESPONSE" | jq -r "[.workflows[] | select(.payload.origin == \"premarket\") | select(.created_at | startswith(\"$TODAY\"))] | length")
    
    if [[ "$PREMARKET_COUNT" -eq 0 ]]; then
        echo "No pre-market workflow found for today. Triggering..."
        
        # Run pre-market workflow script if it exists
        SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
        if [[ -f "$SCRIPT_DIR/../scripts/run_premarket_workflow.py" ]]; then
            cd "$SCRIPT_DIR/.."
            python scripts/run_premarket_workflow.py --capital 10000 --per-strategy-timeout 60 2>&1 || echo "Pre-market workflow failed"
        else
            echo "Pre-market script not found at $SCRIPT_DIR/../scripts/run_premarket_workflow.py"
        fi
    else
        echo "Pre-market workflow already run today ($PREMARKET_COUNT found)"
    fi
fi

echo ""
echo "=== Done ==="
