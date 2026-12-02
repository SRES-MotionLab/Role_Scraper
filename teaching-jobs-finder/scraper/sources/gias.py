"""Get Information About Schools (GIAS) – the DfE register of every school in England.

Used to (a) list the schools near your configured areas so their websites can be crawled
and (b) add phase, age range, school type and faith to jobs from other sources.
Published under the Open Government Licence.
"""
from __future__ import annotations

import csv
import datetime as dt
import io

from geo import osgb_to_wgs84


def _col(row, *names):
    for n in names:
        if n in row and row[n] not in (None, ""):
            return row[n].strip()
    return ""


def download(session, url_template: str, days_back: int = 10) -> str | None:
    today = dt.date.today()
    for d in range(days_back):
        day = today - dt.timedelta(days=d)
        url = url_template.format(date=day.strftime("%Y%m%d"))
        try:
            r = session.get(url, timeout=180)
            if r.ok and len(r.content) > 1_000_000:
                print(f"  GIAS: downloaded {url} ({len(r.content)//1_000_000} MB)")
                return r.content.decode("cp1252", errors="replace")
        except Exception as exc:
            print(f"  GIAS: {url} failed: {exc}")
    return None


def parse(csv_text: str, include_closed: bool = False) -> dict[str, dict]:
    schools: dict[str, dict] = {}
    reader = csv.DictReader(io.StringIO(csv_text))
    for row in reader:
        status = _col(row, "EstablishmentStatus (name)")
        if not include_closed and status and not status.lower().startswith("open"):
            continue
        urn = _col(row, "URN")
        if not urn:
            continue
        lat = lon = None
        e, n = _col(row, "Easting"), _col(row, "Northing")
        try:
            if e and n and float(e) > 0 and float(n) > 0:
                lat, lon = osgb_to_wgs84(float(e), float(n))
        except ValueError:
            pass
        website = _col(row, "SchoolWebsite")
        if website and not website.lower().startswith("http"):
            website = "http://" + website
        schools[urn] = {
            "urn": urn,
            "name": _col(row, "EstablishmentName"),
            "type": _col(row, "TypeOfEstablishment (name)"),
            "type_group": _col(row, "EstablishmentTypeGroup (name)"),
            "phase": _col(row, "PhaseOfEducation (name)"),
            "low_age": _col(row, "StatutoryLowAge") or None,
            "high_age": _col(row, "StatutoryHighAge") or None,
            "religion": _col(row, "ReligiousCharacter (name)"),
            "gender": _col(row, "Gender (name)"),
            "postcode": _col(row, "Postcode"),
            "town": _col(row, "Town"),
            "website": website,
            "trust": _col(row, "Trusts (name)"),
            "lat": lat,
            "lon": lon,
        }
    return schools


def friendly_type(school: dict) -> str:
    g = (school.get("type_group") or "").lower()
    t = (school.get("type") or "").lower()
    if "special" in g or "special" in t:
        return "Special school"
    if "pupil referral" in t or "alternative provision" in t:
        return "Alternative provision"
    if "independent" in g:
        return "Independent"
    if "free school" in g or "free school" in t:
        return "Free school"
    if "academ" in g or "academ" in t:
        return "Academy"
    if "local authority" in g:
        return "LA maintained"
    if "college" in g or "college" in t:
        return "College / FE"
    return school.get("type_group") or "Other"


def friendly_faith(school: dict) -> str:
    r = (school.get("religion") or "").strip()
    if not r or r.lower() in ("does not apply", "none", "not applicable"):
        return "None"
    if "church of england" in r.lower() or "anglican" in r.lower():
        return "Church of England"
    if "catholic" in r.lower():
        return "Catholic"
    return "Other faith"
