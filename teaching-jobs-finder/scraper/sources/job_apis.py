"""Optional commercial job-board APIs. Both are free but need a key, stored as GitHub secrets.

Adzuna aggregates adverts from many UK job sites (agencies, trusts, councils, other boards).
Reed is a large UK board with lots of school, supply and trust adverts.
"""
from __future__ import annotations

import os
import time

from classify import strip_html

TEACHING_QUERIES = ["teacher", "teaching assistant", "school"]


def adzuna(session, areas: list[dict], pages_per_query: int = 3) -> list[dict]:
    app_id, app_key = os.getenv("ADZUNA_APP_ID"), os.getenv("ADZUNA_APP_KEY")
    if not (app_id and app_key):
        print("  Adzuna: skipped (no ADZUNA_APP_ID / ADZUNA_APP_KEY secret)")
        return []
    out = []
    for area in areas:
        for what in TEACHING_QUERIES:
            for page in range(1, pages_per_query + 1):
                params = {"app_id": app_id, "app_key": app_key, "results_per_page": 50, "what": what,
                          "where": area["postcode"], "distance": round(area["radius_miles"] * 1.609),
                          "category": "teaching-jobs", "content-type": "application/json"}
                r = session.get(f"https://api.adzuna.com/v1/api/jobs/gb/search/{page}", params=params, timeout=30)
                if not r.ok:
                    print(f"  Adzuna: HTTP {r.status_code} for {area['postcode']} / {what}")
                    break
                results = r.json().get("results", [])
                for j in results:
                    sal = ""
                    if j.get("salary_min"):
                        sal = f"£{int(j['salary_min']):,}" + (f" - £{int(j['salary_max']):,}" if j.get("salary_max") and j["salary_max"] != j["salary_min"] else "")
                    out.append({
                        "source": "Adzuna",
                        "title": strip_html(j.get("title")),
                        "org": (j.get("company") or {}).get("display_name", ""),
                        "url": j.get("redirect_url"),
                        "lat": j.get("latitude"), "lon": j.get("longitude"),
                        "town": (j.get("location") or {}).get("display_name"),
                        "posted": (j.get("created") or "")[:10] or None,
                        "salary_text": sal or None,
                        "employment_types": [x for x in (j.get("contract_time"), j.get("contract_type")) if x],
                        "text": strip_html(j.get("description")),
                    })
                if len(results) < 50:
                    break
                time.sleep(1)
    print(f"  Adzuna: {len(out)} adverts")
    return out


def reed(session, areas: list[dict], geocoder, max_results: int = 500) -> list[dict]:
    key = os.getenv("REED_API_KEY")
    if not key:
        print("  Reed: skipped (no REED_API_KEY secret)")
        return []
    out = []
    for area in areas:
        for what in TEACHING_QUERIES:
            skip = 0
            while skip < max_results:
                params = {"keywords": what, "locationName": area["postcode"],
                          "distanceFromLocation": int(area["radius_miles"]), "resultsToTake": 100, "resultsToSkip": skip}
                r = session.get("https://www.reed.co.uk/api/1.0/search", params=params, auth=(key, ""), timeout=30)
                if not r.ok:
                    print(f"  Reed: HTTP {r.status_code} for {area['postcode']} / {what}")
                    break
                results = r.json().get("results", [])
                for j in results:
                    sal = ""
                    if j.get("minimumSalary"):
                        sal = f"£{int(j['minimumSalary']):,}" + (f" - £{int(j['maximumSalary']):,}" if j.get("maximumSalary") and j["maximumSalary"] != j["minimumSalary"] else "")
                    loc = geocoder.place(j.get("locationName") or "")
                    out.append({
                        "source": "Reed",
                        "title": j.get("jobTitle", ""),
                        "org": j.get("employerName", ""),
                        "url": j.get("jobUrl"),
                        "lat": loc[0] if loc else None, "lon": loc[1] if loc else None,
                        "town": j.get("locationName"),
                        "posted": _uk_date(j.get("date")),
                        "closes": _uk_date(j.get("expirationDate")),
                        "salary_text": sal or None,
                        "text": strip_html(j.get("jobDescription")),
                    })
                if len(results) < 100:
                    break
                skip += 100
                time.sleep(1)
    print(f"  Reed: {len(out)} adverts")
    return out


def _uk_date(s):
    # Reed returns dd/mm/yyyy
    if not s or "/" not in s:
        return None
    try:
        d, m, y = s.split("/")
        return f"{y}-{int(m):02d}-{int(d):02d}"
    except ValueError:
        return None
