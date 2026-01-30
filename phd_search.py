#!/usr/bin/env python3
"""
PhD Opportunity Finder - Direct Site Scraping Version
Searches PhD sites directly, stores in database, emails new finds.
"""

import sqlite3
import hashlib
import smtplib
import logging
import re
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from datetime import datetime, timedelta
from typing import List, Dict, Optional
import requests
from bs4 import BeautifulSoup
import time
import random
import urllib.parse
from dateutil import parser as date_parser

from config import (
    SEARCH_KEYWORDS,
    EMAIL_CONFIG,
    DATABASE_PATH,
)

# Setup logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('phd_search.log'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)


class PhDDatabase:
    """SQLite database for storing PhD opportunities."""
    
    def __init__(self, db_path: str):
        self.db_path = db_path
        self._init_db()
    
    def _init_db(self):
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS opportunities (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                url_hash TEXT UNIQUE,
                title TEXT,
                url TEXT,
                snippet TEXT,
                source TEXT,
                keyword TEXT,
                deadline TEXT,
                found_date TEXT,
                emailed INTEGER DEFAULT 0
            )
        ''')
        conn.commit()
        conn.close()
    
    def add_opportunity(self, title: str, url: str, snippet: str, source: str, keyword: str, deadline: Optional[str] = None) -> bool:
        url_hash = hashlib.md5(url.encode()).hexdigest()
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        try:
            cursor.execute('''
                INSERT INTO opportunities (url_hash, title, url, snippet, source, keyword, deadline, found_date)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ''', (url_hash, title, url, snippet, source, keyword, deadline, datetime.now().isoformat()))
            conn.commit()
            return True
        except sqlite3.IntegrityError:
            return False
        finally:
            conn.close()
    
    def get_unsent_opportunities(self) -> List[Dict]:
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute('SELECT id, title, url, snippet, source, keyword, deadline, found_date FROM opportunities WHERE emailed = 0')
        rows = cursor.fetchall()
        conn.close()
        return [
            {'id': r[0], 'title': r[1], 'url': r[2], 'snippet': r[3], 'source': r[4], 'keyword': r[5], 'deadline': r[6], 'found_date': r[7]}
            for r in rows
        ]
    
    def mark_as_emailed(self, ids: List[int]):
        if not ids:
            return
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.executemany('UPDATE opportunities SET emailed = 1 WHERE id = ?', [(i,) for i in ids])
        conn.commit()
        conn.close()


class PhDSiteScraper:
    """Scrape PhD opportunities directly from sites."""
    
    HEADERS = {
        'User-Agent': 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
        'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
        'Accept-Language': 'en-US,en;q=0.5',
    }
    
    # Common deadline patterns
    DEADLINE_PATTERNS = [
        r'deadline[:\s]+(\d{1,2}[\s/\-\.]\w+[\s/\-\.]\d{2,4})',
        r'closing[:\s]+(\d{1,2}[\s/\-\.]\w+[\s/\-\.]\d{2,4})',
        r'apply by[:\s]+(\d{1,2}[\s/\-\.]\w+[\s/\-\.]\d{2,4})',
        r'closes?[:\s]+(\d{1,2}[\s/\-\.]\w+[\s/\-\.]\d{2,4})',
        r'due[:\s]+(\d{1,2}[\s/\-\.]\w+[\s/\-\.]\d{2,4})',
        r'(\d{1,2}[\s/\-\.]\w+[\s/\-\.]\d{2,4})\s*deadline',
        r'(\d{4}[\-/]\d{2}[\-/]\d{2})',  # ISO format
    ]
    
    def extract_deadline(self, text: str) -> Optional[str]:
        """Extract deadline from text and return ISO format if valid and not expired."""
        if not text:
            return None
        
        text_lower = text.lower()
        
        for pattern in self.DEADLINE_PATTERNS:
            match = re.search(pattern, text_lower, re.IGNORECASE)
            if match:
                try:
                    date_str = match.group(1)
                    parsed_date = date_parser.parse(date_str, fuzzy=True, dayfirst=True)
                    return parsed_date.strftime('%Y-%m-%d')
                except:
                    continue
        
        return None
    
    def is_expired(self, deadline: Optional[str]) -> bool:
        """Check if deadline has passed. Returns False if no deadline (assume still open)."""
        if not deadline:
            return False  # No deadline = assume still open
        
        try:
            deadline_date = datetime.strptime(deadline, '%Y-%m-%d')
            return deadline_date < datetime.now()
        except:
            return False
    
    def search_findaphd(self, keyword: str) -> List[Dict]:
        """Search FindAPhD.com"""
        results = []
        try:
            encoded = urllib.parse.quote(keyword)
            url = f"https://www.findaphd.com/phds/?Keywords={encoded}"
            
            response = requests.get(url, headers=self.HEADERS, timeout=20)
            response.raise_for_status()
            
            soup = BeautifulSoup(response.text, 'html.parser')
            
            for item in soup.select('.phd-result')[:10]:
                title_elem = item.select_one('.phd-result__title a')
                desc_elem = item.select_one('.phd-result__description')
                deadline_elem = item.select_one('.phd-result__deadline, .phd-result__key-info')
                
                if title_elem:
                    title = title_elem.get_text(strip=True)
                    link = title_elem.get('href', '')
                    if link and not link.startswith('http'):
                        link = 'https://www.findaphd.com' + link
                    snippet = desc_elem.get_text(strip=True)[:200] if desc_elem else ''
                    
                    # Extract deadline
                    deadline_text = deadline_elem.get_text() if deadline_elem else ''
                    deadline_text += ' ' + snippet  # Also check snippet
                    deadline = self.extract_deadline(deadline_text)
                    
                    # Skip if expired
                    if self.is_expired(deadline):
                        logger.debug(f"Skipping expired: {title} (deadline: {deadline})")
                        continue
                    
                    results.append({
                        'title': title,
                        'url': link,
                        'snippet': snippet,
                        'source': 'findaphd.com',
                        'keyword': keyword,
                        'deadline': deadline
                    })
            
            logger.info(f"FindAPhD: Found {len(results)} for '{keyword}'")
            
        except Exception as e:
            logger.error(f"FindAPhD error for '{keyword}': {e}")
        
        return results
    
    def search_scholarshipdb(self, keyword: str) -> List[Dict]:
        """Search ScholarshipDB.net"""
        results = []
        try:
            encoded = urllib.parse.quote(keyword)
            url = f"https://scholarshipdb.net/scholarships?q={encoded}&type=PhD"
            
            response = requests.get(url, headers=self.HEADERS, timeout=20)
            response.raise_for_status()
            
            soup = BeautifulSoup(response.text, 'html.parser')
            
            for item in soup.select('.scholarship-item, .card, article')[:10]:
                title_elem = item.select_one('h2 a, h3 a, .title a, a.scholarship-link')
                desc_elem = item.select_one('.description, .summary, p')
                deadline_elem = item.select_one('.deadline, .date, time')
                
                if title_elem:
                    title = title_elem.get_text(strip=True)
                    link = title_elem.get('href', '')
                    if link and not link.startswith('http'):
                        link = 'https://scholarshipdb.net' + link
                    snippet = desc_elem.get_text(strip=True)[:200] if desc_elem else ''
                    
                    # Extract deadline
                    deadline_text = deadline_elem.get_text() if deadline_elem else ''
                    deadline_text += ' ' + item.get_text()[:500]
                    deadline = self.extract_deadline(deadline_text)
                    
                    # Skip if expired
                    if self.is_expired(deadline):
                        logger.debug(f"Skipping expired: {title} (deadline: {deadline})")
                        continue
                    
                    if title and link:
                        results.append({
                            'title': title,
                            'url': link,
                            'snippet': snippet,
                            'source': 'scholarshipdb.net',
                            'keyword': keyword,
                            'deadline': deadline
                        })
            
            logger.info(f"ScholarshipDB: Found {len(results)} for '{keyword}'")
            
        except Exception as e:
            logger.error(f"ScholarshipDB error for '{keyword}': {e}")
        
        return results
    
    def search_academics_positions(self, keyword: str) -> List[Dict]:
        """Search academics.com"""
        results = []
        try:
            encoded = urllib.parse.quote(keyword)
            url = f"https://academicpositions.com/find-jobs?query={encoded}&jobType=phd"
            
            response = requests.get(url, headers=self.HEADERS, timeout=20)
            response.raise_for_status()
            
            soup = BeautifulSoup(response.text, 'html.parser')
            
            for item in soup.select('.job-card, .job-listing, article, .result-item')[:10]:
                title_elem = item.select_one('h2 a, h3 a, .job-title a, a')
                desc_elem = item.select_one('.description, .summary, p')
                
                if title_elem:
                    title = title_elem.get_text(strip=True)
                    link = title_elem.get('href', '')
                    if link and not link.startswith('http'):
                        link = 'https://academicpositions.com' + link
                    snippet = desc_elem.get_text(strip=True)[:200] if desc_elem else ''
                    
                    # Extract deadline from item text
                    deadline = self.extract_deadline(item.get_text()[:500])
                    
                    # Skip if expired
                    if self.is_expired(deadline):
                        logger.debug(f"Skipping expired: {title} (deadline: {deadline})")
                        continue
                    
                    if title and link and ('phd' in title.lower() or 'doctor' in title.lower()):
                        results.append({
                            'title': title,
                            'url': link,
                            'snippet': snippet,
                            'source': 'academicpositions.com',
                            'keyword': keyword,
                            'deadline': deadline
                        })
            
            logger.info(f"AcademicPositions: Found {len(results)} for '{keyword}'")
            
        except Exception as e:
            logger.error(f"AcademicPositions error for '{keyword}': {e}")
        
        return results

    def search_opportunities_africa(self, keyword: str) -> List[Dict]:
        """Search opportunitiesforafricans.com"""
        results = []
        try:
            encoded = urllib.parse.quote(keyword + " PhD")
            url = f"https://www.opportunitiesforafricans.com/?s={encoded}"
            
            response = requests.get(url, headers=self.HEADERS, timeout=20)
            response.raise_for_status()
            
            soup = BeautifulSoup(response.text, 'html.parser')
            
            for item in soup.select('article, .post, .entry')[:10]:
                title_elem = item.select_one('h2 a, h3 a, .entry-title a')
                desc_elem = item.select_one('.entry-summary, .excerpt, p')
                
                if title_elem:
                    title = title_elem.get_text(strip=True)
                    link = title_elem.get('href', '')
                    snippet = desc_elem.get_text(strip=True)[:200] if desc_elem else ''
                    
                    # Extract deadline
                    deadline = self.extract_deadline(title + ' ' + snippet)
                    
                    # Skip if expired
                    if self.is_expired(deadline):
                        logger.debug(f"Skipping expired: {title} (deadline: {deadline})")
                        continue
                    
                    if title and link:
                        results.append({
                            'title': title,
                            'url': link,
                            'snippet': snippet,
                            'source': 'opportunitiesforafricans.com',
                            'keyword': keyword,
                            'deadline': deadline
                        })
            
            logger.info(f"OpportunitiesForAfricans: Found {len(results)} for '{keyword}'")
            
        except Exception as e:
            logger.error(f"OpportunitiesForAfricans error for '{keyword}': {e}")
        
        return results

    def search_euraxess(self, keyword: str) -> List[Dict]:
        """Search EURAXESS (European researcher jobs)"""
        results = []
        try:
            encoded = urllib.parse.quote(keyword)
            url = f"https://euraxess.ec.europa.eu/jobs/search?keywords={encoded}&research_profile%5B%5D=4"  # 4 = First stage researcher (R1)
            
            response = requests.get(url, headers=self.HEADERS, timeout=20)
            response.raise_for_status()
            
            soup = BeautifulSoup(response.text, 'html.parser')
            
            for item in soup.select('.views-row, .job-item, article')[:10]:
                title_elem = item.select_one('h2 a, h3 a, .title a')
                desc_elem = item.select_one('.field--name-body, .description, p')
                deadline_elem = item.select_one('.date, .deadline, time')
                
                if title_elem:
                    title = title_elem.get_text(strip=True)
                    link = title_elem.get('href', '')
                    if link and not link.startswith('http'):
                        link = 'https://euraxess.ec.europa.eu' + link
                    snippet = desc_elem.get_text(strip=True)[:200] if desc_elem else ''
                    
                    deadline_text = deadline_elem.get_text() if deadline_elem else ''
                    deadline_text += ' ' + item.get_text()[:300]
                    deadline = self.extract_deadline(deadline_text)
                    
                    if self.is_expired(deadline):
                        continue
                    
                    if title and link:
                        results.append({
                            'title': title,
                            'url': link,
                            'snippet': snippet,
                            'source': 'euraxess.ec.europa.eu',
                            'keyword': keyword,
                            'deadline': deadline
                        })
            
            logger.info(f"Euraxess: Found {len(results)} for '{keyword}'")
            
        except Exception as e:
            logger.error(f"Euraxess error for '{keyword}': {e}")
        
        return results

    def search_jobs_ac_uk(self, keyword: str) -> List[Dict]:
        """Search jobs.ac.uk (UK academic jobs)"""
        results = []
        try:
            encoded = urllib.parse.quote(keyword)
            url = f"https://www.jobs.ac.uk/search/?keywords={encoded}&jobType=phds"
            
            response = requests.get(url, headers=self.HEADERS, timeout=20)
            response.raise_for_status()
            
            soup = BeautifulSoup(response.text, 'html.parser')
            
            for item in soup.select('.job-result, .phd-result, article, .result')[:10]:
                title_elem = item.select_one('h2 a, h3 a, .job-title a, a.job-link')
                desc_elem = item.select_one('.job-description, .description, p')
                deadline_elem = item.select_one('.closing-date, .deadline, time')
                
                if title_elem:
                    title = title_elem.get_text(strip=True)
                    link = title_elem.get('href', '')
                    if link and not link.startswith('http'):
                        link = 'https://www.jobs.ac.uk' + link
                    snippet = desc_elem.get_text(strip=True)[:200] if desc_elem else ''
                    
                    deadline_text = deadline_elem.get_text() if deadline_elem else ''
                    deadline_text += ' ' + item.get_text()[:300]
                    deadline = self.extract_deadline(deadline_text)
                    
                    if self.is_expired(deadline):
                        continue
                    
                    if title and link:
                        results.append({
                            'title': title,
                            'url': link,
                            'snippet': snippet,
                            'source': 'jobs.ac.uk',
                            'keyword': keyword,
                            'deadline': deadline
                        })
            
            logger.info(f"Jobs.ac.uk: Found {len(results)} for '{keyword}'")
            
        except Exception as e:
            logger.error(f"Jobs.ac.uk error for '{keyword}': {e}")
        
        return results

    def search_scholarship_positions(self, keyword: str) -> List[Dict]:
        """Search scholarship-positions.com"""
        results = []
        try:
            encoded = urllib.parse.quote(keyword + " PhD")
            url = f"https://scholarship-positions.com/?s={encoded}"
            
            response = requests.get(url, headers=self.HEADERS, timeout=20)
            response.raise_for_status()
            
            soup = BeautifulSoup(response.text, 'html.parser')
            
            for item in soup.select('article, .post, .entry')[:10]:
                title_elem = item.select_one('h2 a, h3 a, .entry-title a')
                desc_elem = item.select_one('.entry-summary, .entry-content, p')
                
                if title_elem:
                    title = title_elem.get_text(strip=True)
                    link = title_elem.get('href', '')
                    snippet = desc_elem.get_text(strip=True)[:200] if desc_elem else ''
                    
                    deadline = self.extract_deadline(title + ' ' + snippet)
                    
                    if self.is_expired(deadline):
                        continue
                    
                    if title and link:
                        results.append({
                            'title': title,
                            'url': link,
                            'snippet': snippet,
                            'source': 'scholarship-positions.com',
                            'keyword': keyword,
                            'deadline': deadline
                        })
            
            logger.info(f"ScholarshipPositions: Found {len(results)} for '{keyword}'")
            
        except Exception as e:
            logger.error(f"ScholarshipPositions error for '{keyword}': {e}")
        
        return results

    def search_daad(self, keyword: str) -> List[Dict]:
        """Search DAAD (German Academic Exchange Service)"""
        results = []
        try:
            encoded = urllib.parse.quote(keyword)
            url = f"https://www2.daad.de/deutschland/studienangebote/international-programmes/en/result/?q={encoded}&degree%5B%5D=3"  # 3 = PhD
            
            response = requests.get(url, headers=self.HEADERS, timeout=20)
            response.raise_for_status()
            
            soup = BeautifulSoup(response.text, 'html.parser')
            
            for item in soup.select('.result-row, .programme-item, article, .listing-item')[:10]:
                title_elem = item.select_one('h2 a, h3 a, .title a, a')
                desc_elem = item.select_one('.description, .summary, p')
                deadline_elem = item.select_one('.deadline, .date, time')
                
                if title_elem:
                    title = title_elem.get_text(strip=True)
                    link = title_elem.get('href', '')
                    if link and not link.startswith('http'):
                        link = 'https://www2.daad.de' + link
                    snippet = desc_elem.get_text(strip=True)[:200] if desc_elem else ''
                    
                    deadline_text = deadline_elem.get_text() if deadline_elem else ''
                    deadline_text += ' ' + item.get_text()[:300]
                    deadline = self.extract_deadline(deadline_text)
                    
                    if self.is_expired(deadline):
                        continue
                    
                    if title and link:
                        results.append({
                            'title': title,
                            'url': link,
                            'snippet': snippet,
                            'source': 'daad.de',
                            'keyword': keyword,
                            'deadline': deadline
                        })
            
            logger.info(f"DAAD: Found {len(results)} for '{keyword}'")
            
        except Exception as e:
            logger.error(f"DAAD error for '{keyword}': {e}")
        
        return results

    def search_phdportal(self, keyword: str) -> List[Dict]:
        """Search phdportal.com"""
        results = []
        try:
            encoded = urllib.parse.quote(keyword)
            url = f"https://www.phdportal.com/search/#q={encoded}&start=0&type=PhD"
            
            response = requests.get(url, headers=self.HEADERS, timeout=20)
            response.raise_for_status()
            
            soup = BeautifulSoup(response.text, 'html.parser')
            
            for item in soup.select('.StudySearchResult, .result-item, article')[:10]:
                title_elem = item.select_one('h2 a, h3 a, .title a, a')
                desc_elem = item.select_one('.description, .summary, p')
                
                if title_elem:
                    title = title_elem.get_text(strip=True)
                    link = title_elem.get('href', '')
                    if link and not link.startswith('http'):
                        link = 'https://www.phdportal.com' + link
                    snippet = desc_elem.get_text(strip=True)[:200] if desc_elem else ''
                    
                    deadline = self.extract_deadline(item.get_text()[:300])
                    
                    if self.is_expired(deadline):
                        continue
                    
                    if title and link:
                        results.append({
                            'title': title,
                            'url': link,
                            'snippet': snippet,
                            'source': 'phdportal.com',
                            'keyword': keyword,
                            'deadline': deadline
                        })
            
            logger.info(f"PhDPortal: Found {len(results)} for '{keyword}'")
            
        except Exception as e:
            logger.error(f"PhDPortal error for '{keyword}': {e}")
        
        return results
    
    def search_all(self, keywords: List[str]) -> List[Dict]:
        """Search all sites for all keywords."""
        all_results = []
        
        for keyword in keywords:
            logger.info(f"Searching for: {keyword}")
            
            # FindAPhD (Tier 1)
            all_results.extend(self.search_findaphd(keyword))
            time.sleep(random.uniform(2, 4))
            
            # Euraxess (Tier 1 - EU)
            all_results.extend(self.search_euraxess(keyword))
            time.sleep(random.uniform(2, 4))
            
            # Jobs.ac.uk (Tier 1 - UK)
            all_results.extend(self.search_jobs_ac_uk(keyword))
            time.sleep(random.uniform(2, 4))
            
            # PhD Portal (Tier 1)
            all_results.extend(self.search_phdportal(keyword))
            time.sleep(random.uniform(2, 4))
            
            # ScholarshipDB (Tier 2)
            all_results.extend(self.search_scholarshipdb(keyword))
            time.sleep(random.uniform(2, 4))
            
            # Academic Positions (Tier 2)
            all_results.extend(self.search_academics_positions(keyword))
            time.sleep(random.uniform(2, 4))
            
            # Scholarship Positions (Tier 2)
            all_results.extend(self.search_scholarship_positions(keyword))
            time.sleep(random.uniform(2, 4))
            
            # DAAD (Africa-relevant)
            all_results.extend(self.search_daad(keyword))
            time.sleep(random.uniform(2, 4))
            
            # Opportunities for Africans (Africa-relevant)
            all_results.extend(self.search_opportunities_africa(keyword))
            time.sleep(random.uniform(2, 4))
        
        return all_results


class EmailSender:
    """Send email notifications via Gmail SMTP."""
    
    def __init__(self, config: Dict):
        self.config = config
    
    def send_opportunities(self, opportunities: List[Dict]) -> bool:
        if not opportunities:
            logger.info("No new opportunities to email.")
            return True
        
        html_content = self._build_html(opportunities)
        
        msg = MIMEMultipart('alternative')
        msg['Subject'] = f"🎓 {len(opportunities)} New PhD Opportunities - {datetime.now().strftime('%Y-%m-%d')}"
        msg['From'] = self.config['sender_email']
        msg['To'] = self.config['recipient_email']
        
        msg.attach(MIMEText(html_content, 'html'))
        
        try:
            with smtplib.SMTP(self.config['smtp_server'], self.config['smtp_port']) as server:
                server.starttls()
                server.login(self.config['sender_email'], self.config['sender_password'])
                server.send_message(msg)
            
            logger.info(f"Email sent with {len(opportunities)} opportunities.")
            return True
            
        except Exception as e:
            logger.error(f"Email error: {e}")
            return False
    
    def _build_html(self, opportunities: List[Dict]) -> str:
        html = f"""
        <html>
        <head>
            <style>
                body {{ font-family: Arial, sans-serif; line-height: 1.6; color: #333; }}
                .opportunity {{ border-left: 4px solid #0066cc; padding: 15px; margin: 20px 0; background: #f9f9f9; }}
                .title {{ font-size: 18px; font-weight: bold; color: #0066cc; }}
                .meta {{ font-size: 12px; color: #666; margin: 5px 0; }}
                .snippet {{ margin: 10px 0; }}
                a {{ color: #0066cc; }}
            </style>
        </head>
        <body>
            <h2>🎓 New PhD Opportunities</h2>
            <p>Found {len(opportunities)} new opportunities matching your interests.</p>
        """
        
        for opp in opportunities:
            deadline_display = f"⏰ {opp['deadline']}" if opp.get('deadline') else "⏰ Open/Unknown"
            html += f"""
            <div class="opportunity">
                <div class="title"><a href="{opp['url']}">{opp['title']}</a></div>
                <div class="meta">🔍 {opp['keyword']} | 🌐 {opp['source']} | {deadline_display} | 📅 Found: {opp['found_date'][:10]}</div>
                <div class="snippet">{opp['snippet']}</div>
            </div>
            """
        
        html += """
            <hr>
            <p style="font-size: 12px; color: #666;">Automated email from PhD Opportunity Finder.</p>
        </body>
        </html>
        """
        return html


def main():
    logger.info("=" * 50)
    logger.info("Starting PhD Opportunity Search")
    logger.info("=" * 50)
    
    db = PhDDatabase(DATABASE_PATH)
    scraper = PhDSiteScraper()
    emailer = EmailSender(EMAIL_CONFIG)
    
    # Search all sites
    results = scraper.search_all(SEARCH_KEYWORDS)
    logger.info(f"Total results found: {len(results)}")
    
    # Store new opportunities
    new_count = 0
    for r in results:
        if db.add_opportunity(r['title'], r['url'], r['snippet'], r['source'], r['keyword'], r.get('deadline')):
            new_count += 1
    
    logger.info(f"New opportunities added: {new_count}")
    
    # Email unsent
    unsent = db.get_unsent_opportunities()
    if unsent:
        if emailer.send_opportunities(unsent):
            db.mark_as_emailed([o['id'] for o in unsent])
    else:
        logger.info("No new opportunities to send.")
    
    logger.info("Search complete.")


if __name__ == '__main__':
    main()