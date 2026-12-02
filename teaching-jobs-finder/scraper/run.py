"""Collect teaching jobs from every source and write docs/data/jobs.json for the web app.

Run locally with:   python scraper/run.py
GitHub Actions runs it on a schedule (see .github/workflows/update-jobs.yml).
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import re
import sys
import time
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).parent / "sources"))

import classify as C  # noqa: E402
import gias  # noqa: E402
import job_apis  # noqa: E402
import school_sites  # noqa: E402
import teaching_vacancies  # noqa: E402
from geo import Geocoder, haversine_miles, normalise_postcode  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "docs" / "data"
SOURCE_PRIORITY = {"Teaching Vacancies": 0, "School website": 1, "Reed": 2, "Adzuna": 3}
EDU_WORDS = re.compile(r"school|academy|college|teach|pupil|SEN|education|nursery|tutor|classroom|learning|trust", re.I)


def load_config() -> dict:
    with open(ROOT / "config.json", encoding="utf-8") as f:
        return json.load(f)


def make_session(cfg) -> requests.Session:
    s = requests.Session()
    repo = os.getenv("GITHUB_REPOSITORY", "")
    contact = f"https://github.com/{repo}" if repo else cfg.get("contact_url", "")
    s.headers.update({
        "User-Agent": f"TeachingJobsFinder/1.0 (+{contact}; personal job search, crawls once a day)",
        "Referer": contact or "https://github.com",
        "Accept-Language": "en-GB,en;q=0.9",
    })
    return s


def norm_name(s: str) -> str:
    s = (s or "").lower()
    s = re.sub(r"\b(the|school|academy|primary|secondary|c of e|cofe|ce|rc|church of england|catholic|"
               r"infant|junior|community|federation|trust|and|&)\b", " ", s)
    return re.sub(r"[^a-z0-9]+", "", s)


def job_id(*parts) -> str:
    return hashlib.sha1("|".join(str(p or "") for p in parts).encode()).hexdigest()[:12]


def previous_jobs() -> list[dict]:
    try:
        return json.loads((OUT_DIR / "jobs.json").read_text(encoding="utf-8")).get("jobs", [])
    except Exception:
        return []


def main():
    cfg = load_config()
    session = make_session(cfg)
    geocoder = Geocoder(session)
    today = dt.date.today().isoformat()
    status: dict[str, str] = {}
    raw_jobs: list[dict] = []
    failed_sources: set[str] = set()

    # ---- areas to cover for website crawling / keyed APIs
    areas = []
    for a in cfg.get("areas", []):
        loc = geocoder.postcode(a["postcode"])
        if not loc:
            print(f"! Could not find postcode {a['postcode']} – check config.json")
            continue
        areas.append({**a, "lat": loc[0], "lon": loc[1]})
    print(f"Areas: {[(a['name'], a['postcode'], a['radius_miles']) for a in areas]}")

    # ---- GIAS schools register
    schools: dict[str, dict] = {}
    if cfg["sources"].get("gias", True):
        text = gias.download(session, cfg["gias_url_template"])
        if text:
            schools = gias.parse(text)
            status["Schools register (GIAS)"] = f"{len(schools)} open schools"
        else:
            status["Schools register (GIAS)"] = "unavailable this run"
    names_index: dict[str, list[dict]] = {}
    for s in schools.values():
        names_index.setdefault(norm_name(s["name"]), []).append(s)

    # ---- Teaching Vacancies
    if cfg["sources"].get("teaching_vacancies", True):
        try:
            tv = [teaching_vacancies.normalise(x) for x in teaching_vacancies.fetch(session)]
            raw_jobs.extend(tv)
            status["Teaching Vacancies"] = f"{len(tv)} jobs (all of England)"
        except Exception as exc:
            print(f"! Teaching Vacancies failed: {exc}")
            failed_sources.add("Teaching Vacancies")
            status["Teaching Vacancies"] = "failed this run – showing previous data"

    # ---- School websites near the configured areas
    sw_cfg = cfg["sources"].get("school_websites", {})
    if sw_cfg.get("enabled", True) and schools and areas:
        exclude = [t.lower() for t in sw_cfg.get("exclude_types", [])]
        nearby = []
        for s in schools.values():
            if not (s["website"] and s["lat"]):
                continue
            if any(x in (s["type"] + " " + s["type_group"]).lower() for x in exclude):
                continue
            d = min(haversine_miles(a["lat"], a["lon"], s["lat"], s["lon"]) - a["radius_miles"] for a in areas)
            if d <= 0:
                nearby.append((d, s))
        nearby.sort(key=lambda x: x[0])
        targets = [s for _, s in nearby][: sw_cfg.get("max_schools", 600)]
        print(f"School websites: crawling {len(targets)} schools")
        try:
            found = school_sites.crawl(targets, session, session.headers["User-Agent"],
                                       workers=sw_cfg.get("workers", 12),
                                       time_budget_s=int(sw_cfg.get("time_budget_minutes", 150)) * 60)
            raw_jobs.extend(found)
            status["School websites"] = f"{len(found)} possible jobs from {len(targets)} school sites"
        except Exception as exc:
            print(f"! School website crawl failed: {exc}")
            failed_sources.add("School website")
            status["School websites"] = "failed this run – showing previous data"

    # ---- Optional keyed APIs (only for configured areas)
    if cfg["sources"].get("adzuna", True) and areas:
        try:
            raw_jobs.extend(job_apis.adzuna(session, areas))
        except Exception as exc:
            print(f"! Adzuna failed: {exc}")
            failed_sources.add("Adzuna")
    if cfg["sources"].get("reed", True) and areas:
        try:
            reed = [j for j in job_apis.reed(session, areas, geocoder)
                    if EDU_WORDS.search(j["title"]) or EDU_WORDS.search(j["org"])]
            raw_jobs.extend(reed)
        except Exception as exc:
            print(f"! Reed failed: {exc}")
            failed_sources.add("Reed")

    # ---- Geocode anything still missing coordinates
    need = [j["postcode"] for j in raw_jobs if not j.get("lat") and j.get("postcode")
            and not (j.get("urn") in schools and schools[j["urn"]]["lat"])]
    geocoder.bulk(need)

    # ---- Enrich + classify
    jobs = []
    for j in raw_jobs:
        school = schools.get(j.get("urn") or "")
        if not school and j.get("org"):
            cands = names_index.get(norm_name(j["org"]), [])
            if j.get("lat"):
                cands = [c for c in cands if c["lat"] and haversine_miles(j["lat"], j["lon"], c["lat"], c["lon"]) < 8]
            if len(cands) == 1:
                school = cands[0]
        lat, lon = j.get("lat"), j.get("lon")
        if not lat and school and school["lat"]:
            lat, lon = school["lat"], school["lon"]
        if not lat and j.get("postcode"):
            loc = geocoder.cache.get(normalise_postcode(j["postcode"]) or "")
            if loc:
                lat, lon = loc
        if not lat:
            continue  # can't place it on the map, so can't filter by distance
        text = j.get("text") or ""
        cls = C.classify(j["title"], text + " " + (j.get("salary_text") or ""),
                         employment_types=j.get("employment_types"), school=school)
        if j.get("closes") and j["closes"][:10] < today:
            continue
        rec = {
            "id": job_id(j["source"], j.get("url"), j["title"], j.get("org")),
            "source": j["source"],
            "title": j["title"],
            "org": j.get("org") or (school or {}).get("name", ""),
            "urn": (school or {}).get("urn") or j.get("urn"),
            "url": j.get("url"),
            "lat": round(lat, 5), "lon": round(lon, 5),
            "town": j.get("town") or (school or {}).get("town"),
            "postcode": normalise_postcode(j.get("postcode")) or (school or {}).get("postcode"),
            "posted": j.get("posted") or today,
            "closes": j.get("closes"),
            "closes_text": j.get("closing_text"),
            "salary_text": j.get("salary_text"),
            "snippet": C.snippet(text),
            "school_type": gias.friendly_type(school) if school else None,
            "faith": gias.friendly_faith(school) if school else None,
            "gender": (school or {}).get("gender") or None,
            "age_range": f"{school['low_age']}–{school['high_age']}" if school and school.get("low_age") else None,
            **cls,
        }
        jobs.append(rec)

    # ---- Keep previous results for any source that failed this run
    if failed_sources:
        for old in previous_jobs():
            if old["source"] in failed_sources and (not old.get("closes") or old["closes"][:10] >= today):
                jobs.append(old)

    # ---- De-duplicate (same school + same title), preferring the most reliable source
    jobs.sort(key=lambda r: SOURCE_PRIORITY.get(r["source"], 9))
    seen, seen_ids, unique = set(), set(), []
    for r in jobs:
        org_key = r.get("urn") or norm_name(r["org"])
        title_key = re.sub(r"[^a-z0-9]+", "", r["title"].lower())[:40]
        k = (org_key, title_key)
        if k in seen or r["id"] in seen_ids:
            continue
        seen.add(k)
        seen_ids.add(r["id"])
        unique.append(r)

    # Carry over "first seen" dates for adverts that have no posted date of their own
    prev_dates = {p["id"]: p.get("posted") for p in previous_jobs()}
    for r in unique:
        if r["source"] == "School website" and r["id"] in prev_dates:
            r["posted"] = prev_dates[r["id"]]

    counts: dict[str, int] = {}
    for r in unique:
        counts[r["source"]] = counts.get(r["source"], 0) + 1

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    generated = dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes")
    (OUT_DIR / "jobs.json").write_text(json.dumps({"generated": generated, "jobs": unique},
                                                  ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    meta = {"generated": generated, "counts": counts, "status": status,
            "areas": [{"name": a["name"], "postcode": a["postcode"], "radius_miles": a["radius_miles"]} for a in areas]}
    (OUT_DIR / "meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print(f"Wrote {len(unique)} jobs: {counts}")


if __name__ == "__main__":
    t0 = time.time()
    main()
    print(f"Done in {time.time() - t0:.0f}s")
