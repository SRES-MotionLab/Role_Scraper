"""Crawl individual school websites for a "Vacancies / Jobs / Work for us" page and pull job titles from it.

School sites are all built differently, so this is deliberately heuristic:
  1. fetch the home page (respecting robots.txt)
  2. follow up to a few links whose text/URL looks like a vacancies page
  3. on those pages, collect headings/links/list items that look like job titles
Results are labelled "School website" in the app so people know to check the details.
"""
from __future__ import annotations

import re
import time
import urllib.robotparser
from concurrent.futures import ThreadPoolExecutor, as_completed
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup

VACANCY_LINK = re.compile(
    r"vacanc|\bjobs?\b|careers?|recruit|work(ing)?[ -_]?(for|with|at)[ -_]?us|join[ -_]?(our|the)[ -_]?team|"
    r"employment|job[ -_]?opportunit|staff[ -_]?opportunit|current[ -_]?opportunit",
    re.I,
)
BAD_LINK = re.compile(r"facebook|twitter|x\.com|instagram|linkedin|youtube|mailto:|tel:|\.(jpg|png|gif|zip)$|"
                      r"pupil|parent|admission|calendar|newsletter|login|sign[ -]?in", re.I)
JOB_TITLE = re.compile(
    r"\b(teacher|teaching assistant|\bTA\b|HLTA|SENC?O|SENDCo|head\s?teacher|deputy head|assistant head|head of|"
    r"principal|lecturer|cover supervisor|learning support|LSA|tutor|practitioner|nursery (nurse|assistant)|"
    r"lunchtime|midday|supervisor|caretaker|site (manager|staff|assistant)|cleaner|administrator|admin(istrative)? assistant|"
    r"office manager|business manager|bursar|finance|technician|invigilator|librarian|mentor|ECT|learning assistant|"
    r"classroom assistant|teaching and learning|safeguarding|attendance officer|pastoral|cook|catering|kitchen|"
    r"receptionist|IT support|apprentice)\b",
    re.I,
)
NOT_A_JOB = re.compile(
    r"no (current )?vacanc|there are (currently )?no|not currently recruiting|safer recruitment|recruitment policy|"
    r"privacy|application form|equal opportunit|cookie|our staff|meet the|staff list|governor|term dates|"
    r"click here|read more|download|policy|statement|ofsted|why work|benefits of|teacher training|"
    r"supply agenc|register your interest|job description|person specification",
    re.I,
)
CLOSING = re.compile(r"closing date[:\s]*([0-3]?\d(?:st|nd|rd|th)?\s+\w+\s*(?:20\d\d)?|\d{1,2}[/.]\d{1,2}[/.]\d{2,4})", re.I)
FALLBACK_PATHS = ["/vacancies", "/jobs", "/careers", "/work-for-us", "/recruitment"]
SKIP_HOSTS = ("teaching-vacancies.service.gov.uk",)  # already covered by the API source


class Crawler:
    def __init__(self, session, user_agent: str, timeout: int = 15, max_pages: int = 4):
        self.s = session
        self.ua = user_agent
        self.timeout = timeout
        self.max_pages = max_pages
        self._robots: dict[str, urllib.robotparser.RobotFileParser | None] = {}

    # -- politeness -------------------------------------------------------
    def allowed(self, url: str) -> bool:
        p = urlparse(url)
        base = f"{p.scheme}://{p.netloc}"
        if base not in self._robots:
            rp = urllib.robotparser.RobotFileParser()
            try:
                r = self.s.get(base + "/robots.txt", timeout=self.timeout)
                if r.status_code >= 400:
                    rp = None  # no robots.txt => allowed
                else:
                    rp.parse(r.text.splitlines())
            except Exception:
                rp = None
            self._robots[base] = rp
        rp = self._robots[base]
        return True if rp is None else rp.can_fetch(self.ua, url)

    def get(self, url: str):
        if not self.allowed(url):
            return None
        try:
            r = self.s.get(url, timeout=self.timeout, allow_redirects=True)
        except Exception:
            return None
        if not r.ok or "html" not in r.headers.get("content-type", "html"):
            return None
        return r

    # -- crawling ---------------------------------------------------------
    def find_vacancy_pages(self, home_url: str, soup: BeautifulSoup) -> list[str]:
        scored = []
        home_host = urlparse(home_url).netloc.replace("www.", "")
        for a in soup.find_all("a", href=True):
            href = a["href"].strip()
            text = " ".join(a.get_text(" ").split())
            if BAD_LINK.search(href) or BAD_LINK.search(text):
                continue
            hay = f"{text} {href}"
            if not VACANCY_LINK.search(hay):
                continue
            url = urljoin(home_url, href).split("#")[0]
            host = urlparse(url).netloc.replace("www.", "")
            if any(h in host for h in SKIP_HOSTS):
                continue
            score = 0
            score += 5 if re.search(r"vacanc", hay, re.I) else 0
            score += 3 if re.search(r"\bjobs?\b|careers?|recruit", hay, re.I) else 0
            score += 2 if host == home_host else 0  # prefer same-site pages
            score -= 2 if len(text) > 40 else 0
            scored.append((score, url))
        seen, out = set(), []
        for _, url in sorted(scored, key=lambda x: -x[0]):
            if url not in seen and url.rstrip("/") != home_url.rstrip("/"):
                seen.add(url)
                out.append(url)
        return out[: self.max_pages]

    def extract_jobs(self, page_url: str, soup: BeautifulSoup) -> list[dict]:
        for tag in soup(["script", "style", "noscript", "nav", "header", "footer", "form"]):
            tag.decompose()
        main = soup.find("main") or soup.find(id=re.compile("content|main", re.I)) or soup.body or soup
        jobs, seen = [], set()
        for el in main.find_all(["h1", "h2", "h3", "h4", "h5", "a", "li", "strong", "td", "p"]):
            text = " ".join(el.get_text(" ").split())
            if not (6 <= len(text) <= 110):
                continue
            if not JOB_TITLE.search(text) or NOT_A_JOB.search(text):
                continue
            if el.name == "p" and len(text.split()) > 14:
                continue
            key = text.lower()
            if key in seen:
                continue
            seen.add(key)
            link = el if el.name == "a" else (el.find("a", href=True) or el.find_parent("a", href=True))
            url = urljoin(page_url, link["href"]) if link and link.get("href") else page_url
            if any(h in url for h in SKIP_HOSTS):
                continue
            context_el = el.find_parent(["article", "li", "div", "section"]) or el
            context = " ".join(context_el.get_text(" ").split())[:600]
            closing = CLOSING.search(context)
            jobs.append({"title": text, "url": url, "text": context, "closing_text": closing.group(1) if closing else None})
        # Nested tags (<li><a><strong>…) give near-duplicates: keep the shortest version of each title.
        jobs.sort(key=lambda j: len(j["title"]))
        kept: list[dict] = []
        for j in jobs:
            if not any(k["title"].lower() in j["title"].lower() for k in kept):
                kept.append(j)
        return kept[:25]

    def crawl_school(self, school: dict) -> list[dict]:
        home = school.get("website")
        if not home:
            return []
        r = self.get(home)
        if r is None:
            return []
        home_url = r.url
        soup = BeautifulSoup(r.text, "html.parser")
        pages = self.find_vacancy_pages(home_url, soup)
        if not pages:
            root = f"{urlparse(home_url).scheme}://{urlparse(home_url).netloc}"
            pages = [root + p for p in FALLBACK_PATHS[:2]]
        found = []
        for url in pages:
            pr = self.get(url)
            if pr is None:
                continue
            psoup = BeautifulSoup(pr.text, "html.parser")
            page_text = psoup.get_text(" ")
            if re.search(r"(no|not any) (current )?vacancies|not currently (recruiting|advertising)|there are currently no", page_text, re.I) \
                    and not re.search(r"closing date", page_text, re.I):
                continue
            found.extend(self.extract_jobs(pr.url, psoup))
            if found:
                break
            time.sleep(0.3)
        for j in found:
            j.update({"source": "School website", "org": school["name"], "urn": school["urn"],
                      "postcode": school.get("postcode"), "town": school.get("town"),
                      "lat": school.get("lat"), "lon": school.get("lon"), "vacancy_page": home_url})
        return found


def crawl(schools: list[dict], session, user_agent: str, workers: int = 12, time_budget_s: int = 3 * 3600) -> list[dict]:
    crawler = Crawler(session, user_agent)
    results: list[dict] = []
    start = time.time()
    done = 0
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(crawler.crawl_school, s): s for s in schools}
        for fut in as_completed(futures):
            done += 1
            try:
                results.extend(fut.result())
            except Exception as exc:
                print(f"  ! {futures[fut]['name']}: {exc}")
            if done % 50 == 0:
                print(f"  School websites: {done}/{len(schools)} crawled, {len(results)} possible jobs")
            if time.time() - start > time_budget_s:
                print("  School websites: time budget reached, stopping early")
                for f in futures:
                    f.cancel()
                break
    print(f"  School websites: {len(results)} possible jobs from {done} schools")
    return results
