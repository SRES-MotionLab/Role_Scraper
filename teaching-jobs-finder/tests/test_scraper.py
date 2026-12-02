"""Run with:  python -m pytest tests   (or just: python tests/test_scraper.py)"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scraper"))
sys.path.insert(0, str(ROOT / "scraper" / "sources"))

from bs4 import BeautifulSoup  # noqa: E402

import classify as C  # noqa: E402
from geo import haversine_miles, osgb_to_osgb36_latlon, osgb_to_wgs84  # noqa: E402
from school_sites import Crawler  # noqa: E402
from teaching_vacancies import normalise  # noqa: E402


def test_osgb_inverse_matches_ordnance_survey_example():
    lat, lon = osgb_to_osgb36_latlon(651409.903, 313177.270)  # OS worked example
    assert abs(lat - 52.657570306) < 1e-6 and abs(lon - 1.717921583) < 1e-6


def test_osgb_to_wgs84_big_ben():
    lat, lon = osgb_to_wgs84(530268, 179640)  # Big Ben, approx
    assert haversine_miles(lat, lon, 51.5007, -0.1246) < 0.1


def test_roles():
    assert C.role_type("Assistant Headteacher") == "Leadership"
    assert C.role_type("Head of Maths") == "Middle leadership"
    assert C.role_type("Teaching Assistant (Level 3)") == "Teaching assistant / support"
    assert C.role_type("Teacher of Science") == "Teacher"
    assert C.role_type("Cover Supervisor") == "Cover / supply"
    assert C.role_type("Exam Invigilator") == "Non-teaching / other"


def test_years():
    assert C.explicit_years("Year 5/6 Class Teacher") == ["5", "6"]
    assert C.explicit_years("KS1 teacher") == ["1", "2"]
    assert C.explicit_years("Reception class teacher") == ["R"]
    assert "R" not in C.explicit_years("Office manager, reception duties")
    assert C.explicit_years("Teacher, 3 years experience") == []
    assert C.years_from_ages(4, 11) == ["R", "1", "2", "3", "4", "5", "6"]
    assert C.years_from_ages(11, 18)[0] == "7" and C.years_from_ages(11, 18)[-1] == "13"


def test_qts():
    t = C.qts_info("Unqualified Teacher", "", "Teacher")
    assert t["qts"] == "not_required"
    t = C.qts_info("Class Teacher", "Applications from ECTs welcome. Must hold QTS.", "Teacher")
    assert t["qts"] == "required" and t["ect"] and not t["qts_inferred"]
    t = C.qts_info("Class Teacher", "", "Teacher")
    assert t["qts"] == "required" and t["qts_inferred"]


def test_salary_and_pattern():
    s = C.salary("MPS/UPS £32,916 - £51,047 plus TLR 2b")
    assert s["salary_min"] == 32916 and s["salary_max"] == 51047 and "TLR" in s["pay_scales"]
    assert C.salary("£12.26 Hourly")["salary_min"] is None
    assert C.working_pattern("part time, term time only", ["PART_TIME"]) == ["Part time", "Term time only"]


def test_tv_normalise():
    item = {"title": "Y3 Class Teacher", "datePosted": "2026-11-20", "description": "<p>We welcome <b>ECTs</b></p>",
            "employmentType": ["FULL_TIME"], "url": "https://teaching-vacancies.service.gov.uk/jobs/x",
            "jobLocation": {"address": {"postalCode": "S14 1SL", "addressLocality": "Sheffield"}},
            "baseSalary": {"value": {"value": "MPS"}},
            "hiringOrganization": {"name": "Woodlands Primary School", "identifier": "123456"},
            "validThrough": "2026-12-15T09:00:00+00:00"}
    j = normalise(item)
    assert j["urn"] == "123456" and j["postcode"] == "S14 1SL" and j["text"] == "We welcome ECTs"
    cls = C.classify(j["title"], j["text"], employment_types=j["employment_types"],
                     school={"phase": "Primary", "low_age": "3", "high_age": "11", "type": "Academy converter"})
    assert cls["years"] == ["3"] and cls["ect"] and "Primary" in cls["phases"] and cls["school_years"][0] == "N"


VACANCY_HOME = """<html><body><nav><a href="/parents">Parents</a><a href="/about/vacancies">Vacancies</a>
<a href="https://facebook.com/x">Facebook</a></nav><main>Welcome</main></body></html>"""
VACANCY_PAGE = """<html><body><main><h1>Vacancies</h1>
<p>We follow safer recruitment policy.</p>
<div class="job"><h3><a href="/files/ks2-teacher.pdf">KS2 Class Teacher (Maternity Cover)</a></h3>
<p>Closing date: 12th December 2026. MPS. Full time.</p></div>
<div class="job"><h3>Teaching Assistant - Level 2</h3><p>Part time, term time only. Closing date: 5 January 2027</p></div>
<ul><li><a href="https://teaching-vacancies.service.gov.uk/jobs/abc">Midday Supervisor</a></li></ul>
<p>Download our application form</p></main></body></html>"""


def test_school_site_extraction():
    c = Crawler(session=None, user_agent="test")
    pages = c.find_vacancy_pages("https://school.example/", BeautifulSoup(VACANCY_HOME, "html.parser"))
    assert pages == ["https://school.example/about/vacancies"]
    jobs = c.extract_jobs("https://school.example/about/vacancies", BeautifulSoup(VACANCY_PAGE, "html.parser"))
    titles = [j["title"] for j in jobs]
    assert "KS2 Class Teacher (Maternity Cover)" in titles
    assert "Teaching Assistant - Level 2" in titles
    assert not any("Midday" in t for t in titles)  # links to Teaching Vacancies are skipped (already covered)
    assert not any("application form" in t.lower() for t in titles)
    ks2 = next(j for j in jobs if j["title"].startswith("KS2"))
    assert ks2["url"].endswith("ks2-teacher.pdf") and ks2["closing_text"].startswith("12th December")


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
