#!/usr/bin/env python3
"""
Upwork Job Scanner - Profile Optimized
Scans Upwork for jobs matching Biswajit's profile
"""
import asyncio
import json
import os
import re
from datetime import datetime
from typing import List, Dict, Optional
import aiohttp

# Profile-specific keywords (from upwork-profile-setup.md)
PRIMARY_KEYWORDS = [
    "python automation",
    "excel vba",
    "web scraping python",
    "data analysis python",
    "api integration",
    "financial modeling excel",
    "ai chatbot integration",
    "streamlit app",
    "fastapi developer",
    "document processing"
]

SECONDARY_KEYWORDS = [
    "trading bot python",
    "report automation",
    "dashboard development",
    "database design",
    "ocr document extraction",
    "ai document summarization",
    "python script",
    "excel macro",
    "data visualization",
    "full stack python"
]

NICHE_KEYWORDS = [
    "algorithmic trading",
    "options trading automation",
    "nse data analysis",
    "financial dashboard",
    "portfolio management system",
    "invoice processing automation",
    "contract analysis ai",
    "compliance automation",
    "audit automation",
    "government reporting"
]

ALL_KEYWORDS = PRIMARY_KEYWORDS + SECONDARY_KEYWORDS + NICHE_KEYWORDS

# Skills to look for
REQUIRED_SKILLS = ["Python", "Excel", "VBA", "API", "Automation"]
BONUS_SKILLS = ["AI", "Machine Learning", "Trading", "Finance", "Data Analysis"]

# Budget filters
MIN_BUDGET_HOURLY = 30  # $/hour
MIN_BUDGET_FIXED = 500  # $ total
MAX_BUDGET_FIXED = 5000  # $ total

# Telegram config - NO FALLBACKS for security
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
TELEGRAM_USER_ID = os.getenv("TELEGRAM_USER_ID")

# Validate required environment variables
def validate_environment():
    """Validate that all required environment variables are set."""
    required = ['TELEGRAM_BOT_TOKEN', 'TELEGRAM_USER_ID']
    missing = [var for var in required if not os.getenv(var)]
    if missing:
        raise RuntimeError(f"Missing required environment variables: {', '.join(missing)}")

# Scoring weights
WEIGHTS = {
    "keyword_match": 3,
    "skill_match": 2,
    "budget": 2,
    "client_history": 1,
    "recency": 1
}


async def send_telegram_alert(message: str, parse_mode: str = "Markdown") -> bool:
    """Send job alert to Telegram."""
    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
    
    async with aiohttp.ClientSession() as session:
        try:
            async with session.post(url, json={
                "chat_id": TELEGRAM_USER_ID,
                "text": message,
                "parse_mode": parse_mode,
                "disable_web_page_preview": False
            }) as resp:
                if resp.status == 200:
                    print(f"[{datetime.now()}] Alert sent successfully")
                    return True
                else:
                    print(f"[{datetime.now()}] Failed: HTTP {resp.status}")
                    return False
        except Exception as e:
            print(f"[{datetime.now()}] Error: {e}")
            return False


def calculate_job_score(job: Dict) -> int:
    """Calculate relevance score for job (0-100)."""
    score = 0
    title = job.get("title", "").lower()
    description = job.get("description", "").lower()
    skills = [s.lower() for s in job.get("skills", [])]
    text = f"{title} {description}"
    
    # Keyword match (0-30 points)
    keyword_matches = sum(1 for kw in ALL_KEYWORDS if kw.lower() in text)
    score += min(keyword_matches * WEIGHTS["keyword_match"], 30)
    
    # Skill match (0-20 points)
    skill_matches = sum(1 for skill in REQUIRED_SKILLS if skill.lower() in skills)
    score += min(skill_matches * WEIGHTS["skill_match"], 20)
    
    # Budget fit (0-20 points)
    budget = job.get("budget", {})
    if isinstance(budget, dict):
        if budget.get("type") == "fixed":
            amount = budget.get("amount", 0)
            if MIN_BUDGET_FIXED <= amount <= MAX_BUDGET_FIXED:
                score += 20
            elif amount > MAX_BUDGET_FIXED:
                score += 15  # High budget, might be complex
        elif budget.get("type") == "hourly":
            rate = budget.get("amount", 0)
            if rate >= MIN_BUDGET_HOURLY:
                score += 20
    
    # Client history (0-10 points)
    client = job.get("client", {})
    if client.get("payment_verified"):
        score += 5
    if client.get("history", 0) > 10:
        score += 5
    
    # Recency (0-10 points)
    posted_at = job.get("posted_at", "")
    if posted_at:
        try:
            posted_time = datetime.fromisoformat(posted_at.replace('Z', '+00:00'))
            hours_ago = (datetime.now() - posted_time).total_seconds() / 3600
            if hours_ago < 24:
                score += 10
            elif hours_ago < 72:
                score += 5
        except:
            pass
    
    return min(score, 100)


def format_job_alert(job: Dict, score: int) -> str:
    """Format job posting for Telegram."""
    title = job.get("title", "No title")
    url = job.get("url", "https://www.upwork.com")
    
    # Budget formatting
    budget = job.get("budget", {})
    budget_str = "Not specified"
    if isinstance(budget, dict):
        if budget.get("type") == "fixed":
            budget_str = f"${budget.get('amount', 0):,} fixed"
        elif budget.get("type") == "hourly":
            budget_str = f"${budget.get('amount', 0)}/hr"
    
    # Skills
    skills = job.get("skills", [])[:5]
    skills_str = ", ".join(skills) if skills else "Not specified"
    
    # Client info
    client = job.get("client", {})
    verified = "✅" if client.get("payment_verified") else "⚠️"
    
    # Posted time
    posted = job.get("posted_at", "")
    if posted:
        try:
            posted_time = datetime.fromisoformat(posted.replace('Z', '+00:00'))
            hours_ago = int((datetime.now() - posted_time).total_seconds() / 3600)
            posted_str = f"{hours_ago}h ago"
        except:
            posted_str = "Recently"
    else:
        posted_str = "Unknown"
    
    # Match indicator
    if score >= 80:
        match_emoji = "🎯"
        match_text = "EXCELLENT MATCH"
    elif score >= 60:
        match_emoji = "⭐"
        match_text = "GOOD MATCH"
    elif score >= 40:
        match_emoji = "🔍"
        match_text = "DECENT MATCH"
    else:
        match_emoji = "📌"
        match_text = "LOW MATCH"
    
    return f"""{match_emoji} **{match_text}** ({score}/100)

**{title}**

💰 **Budget:** {budget_str}
🛠 **Skills:** {skills_str}
📅 **Posted:** {posted_str}
{verified} **Payment:** {"Verified" if client.get("payment_verified") else "Not verified"}

🔗 [View Job on Upwork]({url})

💡 **Quick Apply:**
Reply with `APPLY` and I'll help draft a proposal using your templates.

---
⚡ _Scan more jobs with /upwork_"""


async def fetch_upwork_jobs() -> List[Dict]:
    """
    Fetch jobs from Upwork.
    
    Note: This is a placeholder. Real implementation would use:
    1. Upwork API (official)
    2. RSS feeds
    3. Web scraping (with proper headers/rotation)
    
    For now, returns empty list - user needs to implement actual fetching.
    """
    # TODO: Implement actual Upwork API integration
    # API endpoint: https://www.upwork.com/api/profiles/v2/search/jobs
    # Or use RSS feeds: https://www.upwork.com/ab/feed/jobs/rss?q=python+automation
    
    return []


async def scan_and_alert():
    """Main scanning function."""
    print(f"[{datetime.now()}] Starting Upwork job scan...")
    
    try:
        jobs = await fetch_upwork_jobs()
    except Exception as e:
        print(f"Error fetching jobs: {e}")
        jobs = []
    
    print(f"Found {len(jobs)} jobs")
    
    if not jobs:
        # No jobs found - could be due to:
        # - Upwork Cloudflare protection
        # - API not configured
        # - Network issues
        print("No jobs found. Scanner needs real API implementation.")
        print("Options:")
        print("1. Implement Upwork API (requires approval)")
        print("2. Use browser automation")
        print("3. Manual job sharing")
    else:
        good_matches = []
        for job in jobs:
            score = calculate_job_score(job)
            if score >= 60:  # Only alert on good+ matches
                good_matches.append((job, score))
        
        # Sort by score
        good_matches.sort(key=lambda x: x[1], reverse=True)
        
        # Send top 5 matches
        for job, score in good_matches[:5]:
            alert = format_job_alert(job, score)
            await send_telegram_alert(alert)
            await asyncio.sleep(1)  # Rate limiting
        
        print(f"[{datetime.now()}] Sent {len(good_matches[:5])} job alerts")


async def main():
    """Entry point."""
    # Validate environment before doing anything
    validate_environment()
    
    await scan_and_alert()


if __name__ == "__main__":
    asyncio.run(main())
