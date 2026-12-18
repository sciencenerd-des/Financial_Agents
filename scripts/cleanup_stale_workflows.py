#!/usr/bin/env python3
"""
Cleanup stale workflows from gateway
Removes workflows older than 24 hours to prevent accumulation
"""

import asyncio
import httpx
from datetime import datetime, timedelta, timezone
import os

GATEWAY_URL = os.getenv('GATEWAY_URL', 'http://localhost:8000')

async def cleanup_stale_workflows():
    """Remove workflows older than 24 hours from gateway"""
    
    async with httpx.AsyncClient() as client:
        # Get all workflows (all statuses)
        statuses = ['created', 'planned', 'audited', 'awaiting_approval', 'approved', 'rejected', 'blocked', 'failed']
        
        total_deleted = 0
        cutoff = datetime.now(timezone.utc) - timedelta(hours=24)
        
        for status in statuses:
            try:
                resp = await client.get(f"{GATEWAY_URL}/v1/workflows?status={status}")
                if resp.status_code != 200:
                    continue
                    
                workflows = resp.json().get('workflows', [])
                
                for wf in workflows:
                    created_str = wf.get('created_at', '')
                    if not created_str:
                        continue
                    
                    try:
                        created = datetime.fromisoformat(created_str.replace('Z', '+00:00'))
                        if created < cutoff:
                            # Delete this stale workflow
                            wf_id = wf.get('workflow_id')
                            delete_resp = await client.delete(f"{GATEWAY_URL}/v1/workflows/{wf_id}")
                            if delete_resp.status_code in [200, 204]:
                                total_deleted += 1
                                print(f"🗑️  Deleted stale workflow: {wf_id[:8]}... (created {created.date()})")
                            else:
                                print(f"⚠️  Failed to delete {wf_id[:8]}: HTTP {delete_resp.status_code}")
                    except Exception as e:
                        print(f"⚠️  Error processing workflow: {e}")
                        
            except Exception as e:
                print(f"⚠️  Error fetching {status} workflows: {e}")
        
        print(f"\n✅ Cleanup complete: {total_deleted} stale workflow(s) removed")

if __name__ == "__main__":
    asyncio.run(cleanup_stale_workflows())
