"""Teaching Vacancies (DfE) – the free national job board for state schools in England.

Uses the public JSON API (Open Government Licence). It returns every live vacancy in England,
so jobs near any English postcode are covered, not just your configured areas.
"""
from __future__ import annotations

import time

from classify import strip_html

API = "https://teaching-vacancies.service.gov.uk/api/v1/jobs.json"


def fetch(session, max_pages: int = 200) -> list[dict]:
    raw: list[dict] = []
    url = API
    page = 0
    while url and page < max_pages:
        page += 1
        r = session.get(url, timeout=60)
        r.raise_for_status()
        body = r.json()
        raw.extend(body.get("data", []))
        links = body.get("links") or {}
        nxt = links.get("next")
        if not nxt or nxt == url:
            break
        url = nxt if nxt.startswith("http") else "https://teaching-vacancies.service.gov.uk" + nxt
        time.sleep(0.5)  # be polite
    print(f"  Teaching Vacancies: {len(raw)} vacancies from {page} pages")
    return raw


def normalise(item: dict) -> dict:
    org = item.get("hiringOrganization") or {}
    loc = item.get("jobLocation") or {}
    if isinstance(loc, list):
        loc = loc[0] if loc else {}
    addr = loc.get("address") or {}
    sal = ((item.get("baseSalary") or {}).get("value") or {})
    sal_text = sal.get("value") if isinstance(sal, dict) else None
    emp = item.get("employmentType") or []
    if isinstance(emp, str):
        emp = [emp]
    desc = strip_html(item.get("description"))
    return {
        "source": "Teaching Vacancies",
        "title": (item.get("title") or "").strip(),
        "org": (org.get("name") or "").strip(),
        "urn": str(org.get("identifier") or "") or None,
        "url": item.get("url"),
        "postcode": addr.get("postalCode"),
        "town": addr.get("addressLocality"),
        "posted": (item.get("datePosted") or "")[:10] or None,
        "closes": (item.get("validThrough") or "")[:16] or None,
        "salary_text": sal_text,
        "employment_types": emp,
        "text": desc,
    }
