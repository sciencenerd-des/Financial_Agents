#!/usr/bin/env python3
"""
Trade Alert Notifier
Sends trade opportunities to Telegram for manual approval
"""
import asyncio
import json
import os
import sys
from datetime import datetime
from typing import Dict, Optional
import aiohttp

# Telegram config - NO FALLBACKS for security
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
TELEGRAM_USER_ID = os.getenv("TELEGRAM_USER_ID")

# Validate required environment variables
def validate_environment():
    """Validate that all required environment variables are set."""
    required = ['TELEGRAM_BOT_TOKEN']
    missing = [var for var in required if not os.getenv(var)]
    if missing:
        raise RuntimeError(f"Missing required environment variables: {', '.join(missing)}")
    if not TELEGRAM_USER_ID:
        raise RuntimeError("TELEGRAM_USER_ID environment variable is required")

# Trading config
PAPER_TRADING = os.getenv("PAPER_TRADING", "true").lower() == "true"
INITIAL_CAPITAL = float(os.getenv("INITIAL_CAPITAL", "10000"))


async def send_trade_alert(trade_data: Dict) -> bool:
    """Send trade alert to Telegram for approval."""
    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
    
    # Format the trade alert
    strategy = trade_data.get("strategy", "Unknown")
    direction = trade_data.get("direction", "NEUTRAL")
    confidence = trade_data.get("confidence", 0)
    rr = trade_data.get("risk_reward", 0)
    entry = trade_data.get("entry_price", "-")
    stop = trade_data.get("stop_loss", "-")
    target = trade_data.get("target", "-")
    max_loss = trade_data.get("max_loss", "-")
    plan_id = trade_data.get("plan_id", "")
    
    mode = "📝 PAPER TRADING" if PAPER_TRADING else "🔴 LIVE TRADING"
    
    message = f"""🤵 **Trade Alert - Approval Required**

{mode}

**Strategy:** {strategy}
**Direction:** {direction}
**Confidence:** {confidence}%
**Risk:Reward:** 1:{rr}

**Trade Details:**
• Entry: ₹{entry}
• Stop Loss: ₹{stop}
• Target: ₹{target}
• Max Loss: ₹{max_loss}

**Plan ID:** `{plan_id}`

✅ **Reply APPROVE {plan_id}** to execute
❌ **Reply REJECT {plan_id}** to skip

⏰ Valid for next 5 minutes
"""
    
    async with aiohttp.ClientSession() as session:
        try:
            async with session.post(url, json={
                "chat_id": TELEGRAM_USER_ID,
                "text": message,
                "parse_mode": "Markdown"
            }) as resp:
                if resp.status == 200:
                    print(f"[{datetime.now()}] Trade alert sent: {plan_id}")
                    return True
                else:
                    print(f"[{datetime.now()}] Failed to send alert: {resp.status}")
                    return False
        except Exception as e:
            print(f"[{datetime.now()}] Error sending alert: {e}")
            return False


async def main():
    """Entry point - can be called with trade data."""
    # Validate environment before doing anything
    validate_environment()
    
    # If called with JSON argument, parse it
    if len(sys.argv) > 1:
        try:
            trade_data = json.loads(sys.argv[1])
            await send_trade_alert(trade_data)
        except json.JSONDecodeError:
            print("Error: Invalid JSON argument")
            sys.exit(1)
    else:
        # Test mode - send sample alert
        test_trade = {
            "strategy": "Bull Call Debit Spread",
            "direction": "BULLISH",
            "confidence": 82,
            "risk_reward": 1.68,
            "entry_price": "25,500",
            "stop_loss": "25,400",
            "target": "25,650",
            "max_loss": "₹285",
            "plan_id": "TEST-001"
        }
        await send_trade_alert(test_trade)


if __name__ == "__main__":
    asyncio.run(main())
