#!/usr/bin/env python3
"""
Upwork Job Scanner - Browser-based
Uses Selenium/Playwright to bypass bot detection
"""

import asyncio
import json
import re
from datetime import datetime
from typing import List, Dict
from dataclasses import dataclass, asdict

@dataclass
class UpworkJob:
    title: str
    budget: str
    description: str
    skills: List[str]
    client_country: str
    client_rating: float
    proposals: str
    url: str
    posted_time: str
    relevance_score: float = 0.0

class UpworkScanner:
    def __init__(self):
        self.jobs: List[UpworkJob] = []
        
    async def scan_with_playwright(self, search_terms: List[str]) -> List[UpworkJob]:
        """Scan Upwork using Playwright browser automation"""
        try:
            from playwright.async_api import async_playwright
        except ImportError:
            print("⚠️  Playwright not installed. Installing...")
            import subprocess
            subprocess.run(["pip", "install", "playwright"], check=True)
            subprocess.run(["playwright", "install", "chromium"], check=True)
            from playwright.async_api import async_playwright
        
        jobs = []
        
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            context = await browser.new_context(
                user_agent='Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36'
            )
            
            for term in search_terms:
                print(f"🔍 Searching: {term}")
                page = await context.new_page()
                
                # Navigate to Upwork search
                search_url = f"https://www.upwork.com/nx/jobs/search/?q={term.replace(' ', '%20')}"
                await page.goto(search_url, wait_until='networkidle')
                
                # Wait for job listings to load
                await page.wait_for_selector('[data-test="job-tile-list"] article', timeout=10000)
                
                # Extract job data
                job_elements = await page.query_selector_all('article[data-test="job-tile"]')
                
                for element in job_elements[:10]:  # Top 10 results
                    try:
                        job = await self._parse_job_element(element)
                        if job:
                            job.relevance_score = self._calculate_relevance(job, term)
                            jobs.append(job)
                    except Exception as e:
                        print(f"   ⚠️  Error parsing job: {e}")
                
                await page.close()
            
            await browser.close()
        
        return sorted(jobs, key=lambda x: x.relevance_score, reverse=True)
    
    async def _parse_job_element(self, element) -> Optional[UpworkJob]:
        """Parse a job element from the page"""
        try:
            # Extract title
            title_elem = await element.query_selector('h2 a')
            title = await title_elem.inner_text() if title_elem else "Unknown"
            url = await title_elem.get_attribute('href') if title_elem else ""
            
            # Extract budget
            budget_elem = await element.query_selector('[data-test="job-type-label"]')
            budget = await budget_elem.inner_text() if budget_elem else "Not specified"
            
            # Extract description
            desc_elem = await element.query_selector('[data-test="job-description-text"]')
            description = await desc_elem.inner_text() if desc_elem else ""
            description = description[:200] + "..." if len(description) > 200 else description
            
            # Extract skills
            skill_elems = await element.query_selector_all('.air3-token span')
            skills = [await s.inner_text() for s in skill_elems[:5]]
            
            # Extract client info
            client_elem = await element.query_selector('[data-test="client-country"]')
            client_country = await client_elem.inner_text() if client_elem else "Unknown"
            
            # Extract proposals count
            proposals_elem = await element.query_selector('[data-test="proposals"]')
            proposals = await proposals_elem.inner_text() if proposals_elem else "Unknown"
            
            # Extract posted time
            time_elem = await element.query_selector('[data-test="job-pubilshed-date"]')
            posted_time = await time_elem.inner_text() if time_elem else "Unknown"
            
            return UpworkJob(
                title=title.strip(),
                budget=budget.strip(),
                description=description.strip(),
                skills=skills,
                client_country=client_country.strip(),
                client_rating=0.0,  # Would need to click into job for this
                proposals=proposals.strip(),
                url=f"https://www.upwork.com{url}" if url else "",
                posted_time=posted_time.strip()
            )
        except Exception as e:
            print(f"Parse error: {e}")
            return None
    
    def _calculate_relevance(self, job: UpworkJob, search_term: str) -> float:
        """Calculate relevance score 0-100"""
        score = 0.0
        
        # Budget score (higher is better)
        if 'Fixed' in job.budget and '$' in job.budget:
            try:
                amount = float(re.findall(r'\$(\d+)', job.budget)[0])
                if amount >= 1000:
                    score += 30
                elif amount >= 500:
                    score += 20
                elif amount >= 200:
                    score += 10
            except:
                pass
        elif 'Hourly' in job.budget:
            try:
                rate = float(re.findall(r'\$(\d+)', job.budget)[0])
                if rate >= 40:
                    score += 25
                elif rate >= 25:
                    score += 15
            except:
                pass
        
        # Skills match
        target_skills = ['python', 'excel', 'automation', 'vba', 'data', 'script']
        matched = sum(1 for s in job.skills if any(t in s.lower() for t in target_skills))
        score += matched * 5
        
        # Description relevance
        desc_lower = job.description.lower()
        if any(term in desc_lower for term in ['automation', 'script', 'python', 'excel', 'dashboard']):
            score += 15
        
        # Recent posting (prefer newer)
        if 'hour' in job.posted_time.lower() or 'minute' in job.posted_time.lower():
            score += 10
        elif 'day' in job.posted_time.lower():
            try:
                days = int(re.findall(r'(\d+)', job.posted_time)[0])
                if days <= 1:
                    score += 10
                elif days <= 3:
                    score += 5
            except:
                pass
        
        return min(score, 100)
    
    def format_telegram(self, jobs: List[UpworkJob]) -> str:
        """Format jobs for Telegram message"""
        if not jobs:
            return "📋 No matching jobs found today."
        
        messages = ["🎯 Upwork Job Alerts\n" + "="*40]
        
        for i, job in enumerate(jobs[:5], 1):  # Top 5
            msg = f"""
{i}. {job.title}
   💰 {job.budget}
   🌍 {job.client_country} | {job.posted_time}
   💯 Relevance: {job.relevance_score:.0f}%
   🏷️ {', '.join(job.skills[:3])}
   🔗 {job.url}
"""
            messages.append(msg)
        
        return '\n'.join(messages)

async def main():
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('--search', nargs='+', default=['python automation', 'excel vba', 'data dashboard'])
    parser.add_argument('--output', help='Save results to JSON file')
    parser.add_argument('--telegram', action='store_true', help='Send to Telegram')
    args = parser.parse_args()
    
    print("🚀 Upwork Job Scanner (Browser Mode)")
    print(f"   Search terms: {', '.join(args.search)}")
    print("   This may take 30-60 seconds...")
    print()
    
    scanner = UpworkScanner()
    jobs = await scanner.scan_with_playwright(args.search)
    
    print(f"\n✅ Found {len(jobs)} matching jobs")
    
    # Print summary
    if jobs:
        for job in jobs[:5]:
            print(f"\n{job.title}")
            print(f"   Budget: {job.budget}")
            print(f"   Score: {job.relevance_score:.0f}%")
            print(f"   URL: {job.url}")
    
    # Save to file
    if args.output:
        with open(args.output, 'w') as f:
            json.dump([asdict(j) for j in jobs], f, indent=2)
        print(f"\n💾 Saved to: {args.output}")
    
    # Send to Telegram
    if args.telegram:
        try:
            from telegram_notifier import send_message
            message = scanner.format_telegram(jobs)
            send_message(message)
            print("📤 Sent to Telegram")
        except Exception as e:
            print(f"⚠️  Could not send to Telegram: {e}")

if __name__ == "__main__":
    asyncio.run(main())
