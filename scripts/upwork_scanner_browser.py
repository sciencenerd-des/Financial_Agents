#!/usr/bin/env python3
"""
Upwork Job Scanner - Optimized for Speed
Fixes: HTTP-first check, 30s timeouts, domcontentloaded, cookie caching
"""

import asyncio
import json
import re
import os
import time
import random
from datetime import datetime
from typing import List, Dict, Optional
from dataclasses import dataclass, asdict
from pathlib import Path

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
    COOKIE_CACHE_FILE = Path.home() / ".cache" / "upwork_cookies.json"
    USER_AGENTS = [
        'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
        'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
        'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.1 Safari/605.1.15',
        'Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:121.0) Gecko/20100101 Firefox/121.0',
    ]
    
    def __init__(self):
        self.jobs: List[UpworkJob] = []
        self.start_time = time.time()
        self.COOKIE_CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
    
    def _elapsed(self) -> float:
        return time.time() - self.start_time
    
    def _log(self, msg: str):
        print(f"[{self._elapsed():.1f}s] {msg}")
    
    async def quick_http_check(self, search_term: str) -> bool:
        """Quick 5-second HTTP check to see if jobs exist before launching browser"""
        try:
            import aiohttp
        except ImportError:
            self._log("aiohttp not installed, skipping HTTP check")
            return True  # Fallback to browser
        
        try:
            search_url = f"https://www.upwork.com/nx/jobs/search/?q={search_term.replace(' ', '%20')}"
            headers = {
                'User-Agent': random.choice(self.USER_AGENTS),
                'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
                'Accept-Language': 'en-US,en;q=0.5',
                'Accept-Encoding': 'gzip, deflate',  # No brotli to avoid decoding issues
                'DNT': '1',
                'Connection': 'keep-alive',
            }
            
            timeout = aiohttp.ClientTimeout(total=5)
            async with aiohttp.ClientSession(timeout=timeout) as session:
                async with session.get(search_url, headers=headers, allow_redirects=True) as resp:
                    if resp.status == 200:
                        try:
                            text = await resp.text()
                        except Exception:
                            # Fallback if text decoding fails
                            raw = await resp.read()
                            text = raw.decode('utf-8', errors='ignore')
                        # Check if job listings exist in the HTML
                        has_jobs = 'job-tile' in text or 'data-test="job-tile"' in text or 'article' in text
                        self._log(f"HTTP check: {'jobs found' if has_jobs else 'no jobs detected'}")
                        return has_jobs
        except asyncio.TimeoutError:
            self._log("HTTP check timed out (5s)")
            return True  # Assume jobs might exist, try browser
        except Exception as e:
            self._log(f"HTTP check failed: {e}")
            return True  # Fallback to browser
        
        return False
    
    def _load_cached_cookies(self) -> Optional[List[Dict]]:
        """Load cached cookies if they exist and aren't too old"""
        try:
            if self.COOKIE_CACHE_FILE.exists():
                data = json.loads(self.COOKIE_CACHE_FILE.read_text())
                cached_time = data.get('timestamp', 0)
                # Use cookies if less than 24 hours old
                if time.time() - cached_time < 86400:
                    self._log("Using cached session cookies")
                    return data.get('cookies', [])
        except Exception:
            pass
        return None
    
    def _save_cookies(self, cookies: List[Dict]):
        """Save cookies to cache"""
        try:
            data = {
                'timestamp': time.time(),
                'cookies': cookies
            }
            self.COOKIE_CACHE_FILE.write_text(json.dumps(data))
        except Exception as e:
            self._log(f"Failed to save cookies: {e}")
    
    async def scan_with_http_fallback(self, search_terms: List[str]) -> List[UpworkJob]:
        """Try HTTP API first, fallback to browser if needed"""
        all_jobs = []
        
        for term in search_terms:
            if self._elapsed() > 50:  # Hard stop at 50s total
                self._log("⏰ Approaching timeout, stopping search")
                break
            
            self._log(f"🔍 Checking: {term}")
            
            # Step 1: Quick HTTP check (<5s)
            has_jobs = await self.quick_http_check(term)
            
            if not has_jobs:
                self._log(f"   No jobs detected via HTTP, skipping browser")
                continue
            
            # Step 2: Fast browser scrape (<30s)
            jobs = await self._fast_browser_scrape(term)
            all_jobs.extend(jobs)
            
            # Early exit if we have enough good jobs
            high_relevance = [j for j in all_jobs if j.relevance_score >= 50]
            if len(high_relevance) >= 5:
                self._log(f"✅ Found {len(high_relevance)} high-relevance jobs, stopping early")
                break
        
        return sorted(all_jobs, key=lambda x: x.relevance_score, reverse=True)
    
    async def _fast_browser_scrape(self, search_term: str, max_time: int = 25) -> List[UpworkJob]:
        """Fast browser scrape with strict 25s timeout per search term"""
        jobs = []
        browser = None
        
        try:
            from playwright.async_api import async_playwright, TimeoutError as PlaywrightTimeout
        except ImportError:
            self._log("Playwright not installed, attempting HTTP-only fallback")
            return await self._http_only_scrape(search_term)
        
        try:
            async with async_playwright() as p:
                # Launch with minimal resources
                browser = await p.chromium.launch(
                    headless=True,
                    args=[
                        '--disable-gpu',
                        '--disable-dev-shm-usage',
                        '--disable-setuid-sandbox',
                        '--no-sandbox',
                        '--disable-extensions',
                        '--disable-images',  # Don't load images
                        '--disable-javascript',  # We'll enable if needed, but try without first
                    ]
                )
                
                # Create context with random user agent
                context = await browser.new_context(
                    user_agent=random.choice(self.USER_AGENTS),
                    viewport={'width': 1280, 'height': 800},
                )
                
                # Load cached cookies if available
                cached_cookies = self._load_cached_cookies()
                if cached_cookies:
                    await context.add_cookies(cached_cookies)
                
                page = await context.new_page()
                
                # Set a hard timeout for all operations
                search_url = f"https://www.upwork.com/nx/jobs/search/?q={search_term.replace(' ', '%20')}"
                
                try:
                    # Use domcontentloaded instead of networkidle - MUCH faster
                    await page.goto(search_url, wait_until='domcontentloaded', timeout=15000)
                except PlaywrightTimeout:
                    self._log("   Page load timeout, continuing with what we have")
                
                # Quick check for job elements
                try:
                    # Short timeout for selector - if jobs aren't there quickly, move on
                    await page.wait_for_selector('article', timeout=8000)
                except PlaywrightTimeout:
                    self._log("   No job elements found quickly, skipping")
                    await browser.close()
                    return jobs
                
                # Extract jobs with a time limit
                extract_start = time.time()
                job_elements = await page.query_selector_all('article')
                
                for element in job_elements[:5]:  # Only top 5, don't waste time
                    if time.time() - extract_start > 10:  # Max 10s for extraction
                        break
                    
                    try:
                        job = await self._parse_job_element_fast(element)
                        if job:
                            job.relevance_score = self._calculate_relevance(job, search_term)
                            jobs.append(job)
                    except Exception as e:
                        pass  # Skip failed parses, keep moving
                
                # Save cookies for next run
                cookies = await context.cookies()
                self._save_cookies(cookies)
                
                await browser.close()
                browser = None
                
        except Exception as e:
            self._log(f"   Browser error: {e}")
            if browser:
                try:
                    await browser.close()
                except:
                    pass
        
        self._log(f"   Found {len(jobs)} jobs via browser")
        return jobs
    
    async def _http_only_scrape(self, search_term: str) -> List[UpworkJob]:
        """Fallback HTTP-only scraping when browser fails"""
        jobs = []
        try:
            import aiohttp
            from bs4 import BeautifulSoup
        except ImportError:
            self._log("HTTP-only fallback requires aiohttp and beautifulsoup4")
            return jobs
        
        try:
            search_url = f"https://www.upwork.com/nx/jobs/search/?q={search_term.replace(' ', '%20')}"
            headers = {'User-Agent': random.choice(self.USER_AGENTS)}
            
            timeout = aiohttp.ClientTimeout(total=10)
            async with aiohttp.ClientSession(timeout=timeout) as session:
                async with session.get(search_url, headers=headers) as resp:
                    if resp.status == 200:
                        html = await resp.text()
                        soup = BeautifulSoup(html, 'html.parser')
                        
                        # Try to extract job data from HTML
                        articles = soup.find_all('article', limit=5)
                        for article in articles:
                            try:
                                job = self._parse_article_html(article)
                                if job:
                                    job.relevance_score = self._calculate_relevance(job, search_term)
                                    jobs.append(job)
                            except:
                                pass
        except Exception as e:
            self._log(f"HTTP scrape failed: {e}")
        
        return jobs
    
    def _parse_article_html(self, article) -> Optional[UpworkJob]:
        """Parse job from BeautifulSoup article element"""
        try:
            # Extract title
            title_elem = article.find('h2')
            title = title_elem.get_text(strip=True) if title_elem else "Unknown"
            
            # Try to find link
            link_elem = article.find('a', href=True)
            url = link_elem['href'] if link_elem else ""
            if url and not url.startswith('http'):
                url = f"https://www.upwork.com{url}"
            
            # Budget
            budget = "Not specified"
            budget_elem = article.find(text=re.compile(r'\$|Fixed|Hourly'))
            if budget_elem:
                budget = str(budget_elem).strip()[:50]
            
            # Description
            desc_elem = article.find('p') or article.find(class_=re.compile('description', re.I))
            description = desc_elem.get_text(strip=True)[:200] if desc_elem else ""
            
            return UpworkJob(
                title=title,
                budget=budget,
                description=description,
                skills=[],
                client_country="Unknown",
                client_rating=0.0,
                proposals="Unknown",
                url=url,
                posted_time="Unknown"
            )
        except:
            return None
    
    async def _parse_job_element_fast(self, element) -> Optional[UpworkJob]:
        """Fast job parsing with minimal async calls"""
        try:
            # Get all text content in parallel where possible
            title_elem = await element.query_selector('h2 a, h3 a, a[data-test="job-title-link"]')
            title = await title_elem.inner_text() if title_elem else "Unknown"
            title = title.strip()[:100]  # Limit length
            
            url = await title_elem.get_attribute('href') if title_elem else ""
            
            # Budget - try multiple selectors
            budget = "Not specified"
            for selector in ['[data-test="job-type-label"]', '.air3-badge', '[data-test="budget"]']:
                budget_elem = await element.query_selector(selector)
                if budget_elem:
                    budget = await budget_elem.inner_text()
                    budget = budget.strip()[:50]
                    break
            
            # Description - truncated
            desc_elem = await element.query_selector('[data-test="job-description-text"], .job-description, p')
            description = await desc_elem.inner_text() if desc_elem else ""
            description = description[:150] + "..." if len(description) > 150 else description
            
            # Skills - limited
            skill_elems = await element.query_selector_all('.air3-token span, [data-test="skill-tag"]')
            skills = []
            for s in skill_elems[:3]:  # Only top 3
                try:
                    skills.append(await s.inner_text())
                except:
                    pass
            
            # Posted time
            time_elem = await element.query_selector('[data-test="job-pubilshed-date"], [data-test="published-date"], time')
            posted_time = await time_elem.inner_text() if time_elem else "Unknown"
            
            return UpworkJob(
                title=title,
                budget=budget,
                description=description.strip(),
                skills=skills,
                client_country="Unknown",  # Skip for speed
                client_rating=0.0,
                proposals="Unknown",  # Skip for speed
                url=f"https://www.upwork.com{url}" if url and not url.startswith('http') else url,
                posted_time=posted_time.strip()[:30]
            )
        except Exception:
            return None
    
    def _calculate_relevance(self, job: UpworkJob, search_term: str) -> float:
        """Calculate relevance score 0-100 (optimized)"""
        score = 0.0
        
        # Budget score
        budget_text = job.budget.lower()
        if 'fixed' in budget_text:
            amounts = re.findall(r'\$(\d[\d,]*)', job.budget)
            if amounts:
                try:
                    amount = int(amounts[0].replace(',', ''))
                    if amount >= 1000: score += 30
                    elif amount >= 500: score += 20
                    elif amount >= 200: score += 10
                except:
                    pass
        elif 'hourly' in budget_text:
            rates = re.findall(r'\$(\d+)', job.budget)
            if rates:
                try:
                    rate = int(rates[0])
                    if rate >= 50: score += 25
                    elif rate >= 30: score += 15
                except:
                    pass
        
        # Search term match in title/description
        term_lower = search_term.lower()
        title_lower = job.title.lower()
        desc_lower = job.description.lower()
        
        if term_lower in title_lower:
            score += 20
        if term_lower in desc_lower:
            score += 10
        
        # Keywords
        keywords = ['python', 'automation', 'excel', 'script', 'data', 'api', 'scraping']
        matches = sum(1 for kw in keywords if kw in title_lower or kw in desc_lower)
        score += matches * 5
        
        # Recency
        time_lower = job.posted_time.lower()
        if any(x in time_lower for x in ['minute', 'hour', 'just now']):
            score += 15
        elif '1 day' in time_lower or '2 day' in time_lower:
            score += 8
        
        return min(score, 100)
    
    def format_telegram(self, jobs: List[UpworkJob]) -> str:
        """Format jobs for Telegram message"""
        if not jobs:
            return "📋 No matching Upwork jobs found today."
        
        messages = ["🎯 Upwork Job Alerts", "=" * 40]
        
        for i, job in enumerate(jobs[:5], 1):
            msg = f"""
{i}. {job.title}
   💰 {job.budget}
   🌍 {job.posted_time}
   💯 Relevance: {job.relevance_score:.0f}%
   🔗 {job.url}
"""
            messages.append(msg)
        
        messages.append(f"\n⏱️ Scanned in {self._elapsed():.1f}s")
        return '\n'.join(messages)


async def main():
    import argparse
    parser = argparse.ArgumentParser(description='Fast Upwork Job Scanner')
    parser.add_argument('--search', nargs='+', default=['python automation', 'excel vba', 'data scraping'])
    parser.add_argument('--output', help='Save results to JSON file')
    parser.add_argument('--telegram', action='store_true', help='Send to Telegram')
    parser.add_argument('--max-time', type=int, default=60, help='Max execution time in seconds')
    args = parser.parse_args()
    
    start = time.time()
    print(f"🚀 Upwork Job Scanner (Optimized)")
    print(f"   Search terms: {', '.join(args.search)}")
    print(f"   Max time: {args.max_time}s")
    print()
    
    scanner = UpworkScanner()
    
    try:
        # Run with overall timeout
        jobs = await asyncio.wait_for(
            scanner.scan_with_http_fallback(args.search),
            timeout=args.max_time
        )
    except asyncio.TimeoutError:
        print(f"\n⏰ Overall timeout ({args.max_time}s) reached")
        jobs = scanner.jobs
    
    elapsed = time.time() - start
    print(f"\n✅ Completed in {elapsed:.1f}s | Found {len(jobs)} jobs")
    
    # Print summary
    if jobs:
        for job in jobs[:5]:
            print(f"\n• {job.title[:60]}...")
            print(f"  Budget: {job.budget} | Score: {job.relevance_score:.0f}%")
    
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
            print(f"⚠️  Telegram error: {e}")
    
    # Exit with timing info
    print(f"\n⏱️ Total execution: {elapsed:.1f}s")
    
    if elapsed > 90:
        print("⚠️  WARNING: Execution exceeded 90s target")
        return 1
    return 0


if __name__ == "__main__":
    exit_code = asyncio.run(main())
    exit(exit_code if exit_code else 0)
