"""Runs the whole pipeline (scraper/run.py) against fake websites, so no network is needed."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scraper"))
sys.path.insert(0, str(ROOT / "scraper" / "sources"))

import gias  # noqa: E402
import run  # noqa: E402

GIAS_CSV = (
    "URN,EstablishmentName,TypeOfEstablishment (name),EstablishmentTypeGroup (name),EstablishmentStatus (name),"
    "PhaseOfEducation (name),StatutoryLowAge,StatutoryHighAge,ReligiousCharacter (name),Gender (name),Postcode,Town,"
    "SchoolWebsite,Easting,Northing\n"
    "100001,Hilltop Primary School,Academy converter,Academies,Open,Primary,4,11,Church of England,Mixed,M1 1AA,Manchester,"
    "www.hilltop.example,384000,398000\n"
    "100002,Riverside High School,Community school,Local authority maintained schools,Open,Secondary,11,18,Does not apply,Mixed,"
    "M2 2BB,Manchester,http://riverside.example,385000,399000\n"
)

TV_PAGE = {"data": [
    {"title": "Year 2 Class Teacher", "datePosted": "2026-11-28", "description": "<p>ECTs welcome. MPS.</p>",
     "employmentType": ["FULL_TIME"], "url": "https://tv.example/1", "validThrough": "2099-01-01T09:00:00",
     "jobLocation": {"address": {"postalCode": "M1 1AA", "addressLocality": "Manchester"}},
     "hiringOrganization": {"name": "Hilltop Primary School", "identifier": "100001"}},
    {"title": "Teacher of Physics", "datePosted": "2026-11-29", "description": "<p>Must hold QTS. TLR 2a available.</p>",
     "employmentType": ["FULL_TIME"], "url": "https://tv.example/2", "validThrough": "2099-01-01T09:00:00",
     "jobLocation": {"address": {"postalCode": "LS1 1AA", "addressLocality": "Leeds"}},
     "hiringOrganization": {"name": "Some Leeds School", "identifier": "999999"}},
    {"title": "Old job", "datePosted": "2020-01-01", "description": "", "url": "https://tv.example/3",
     "validThrough": "2020-02-01T09:00:00", "jobLocation": {"address": {"postalCode": "M1 1AA"}},
     "hiringOrganization": {"name": "Hilltop Primary School", "identifier": "100001"}},
], "links": {"next": None}}

PAGES = {
    "http://www.hilltop.example": "<a href='/vacancies'>Vacancies</a>",
    "http://www.hilltop.example/vacancies": "<main><h3>Year 2 Class Teacher</h3><h3>Lunchtime Supervisor</h3>"
                                            "<p>Closing date: 9 December 2026</p></main>",
    "http://riverside.example": "<a href='/work-for-us'>Work for us</a>",
    "http://riverside.example/work-for-us": "<main><p>There are currently no vacancies.</p></main>",
}


class FakeResp:
    def __init__(self, url, status=200, text="", js=None):
        self.url, self.status_code, self.text, self._js = url, status, text, js
        self.ok = status < 400
        self.headers = {"content-type": "text/html"}
        self.content = text.encode()

    def json(self):
        return self._js

    def raise_for_status(self):
        if not self.ok:
            raise RuntimeError(self.status_code)


class FakeSession:
    headers: dict = {}

    def get(self, url, params=None, **kw):
        if "teaching-vacancies" in url:
            return FakeResp(url, js=TV_PAGE)
        if url.endswith("/robots.txt"):
            return FakeResp(url, 404)
        key = url.rstrip("/")
        return FakeResp(url, text=PAGES[key]) if key in PAGES else FakeResp(url, 404)

    def post(self, url, json=None, **kw):
        coords = {"M1 1AE": (53.4808, -2.2426), "M1 1AA": (53.47, -2.24), "LS1 1AA": (53.797, -1.548)}
        return FakeResp(url, js={"result": [{"query": p, "result": {"latitude": coords[p][0], "longitude": coords[p][1]}
                                             if p in coords else None} for p in json["postcodes"]]})


def test_pipeline(tmp_path, monkeypatch):
    s = FakeSession()
    s.headers = {"User-Agent": "test"}
    monkeypatch.setattr(run, "make_session", lambda cfg: s)
    monkeypatch.setattr(run, "OUT_DIR", tmp_path)
    monkeypatch.setattr(gias, "download", lambda session, tpl, days_back=10: GIAS_CSV)
    monkeypatch.setattr(run.time, "sleep", lambda *_: None)
    run.main()
    data = json.loads((tmp_path / "jobs.json").read_text())["jobs"]
    titles = sorted((j["source"], j["title"]) for j in data)
    # TV Year 2 job and the duplicate on the school site collapse into one; the expired job is dropped.
    assert titles == [("School website", "Lunchtime Supervisor"),
                      ("Teaching Vacancies", "Teacher of Physics"),
                      ("Teaching Vacancies", "Year 2 Class Teacher")]
    y2 = next(j for j in data if j["title"] == "Year 2 Class Teacher")
    assert y2["faith"] == "Church of England" and y2["school_type"] == "Academy" and y2["years"] == ["2"] and y2["ect"]
    phys = next(j for j in data if j["title"] == "Teacher of Physics")
    assert phys["subjects"] == ["Physics"] and phys["tlr"] and phys["qts"] == "required"
    meta = json.loads((tmp_path / "meta.json").read_text())
    assert meta["counts"]["Teaching Vacancies"] == 2
