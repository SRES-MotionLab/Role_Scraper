"""Turn free-text job adverts into filterable fields (role, phase, year groups, QTS, etc.).

Everything here is keyword-based, so it is a best guess. The front end always lets
people search the raw text too.
"""
from __future__ import annotations

import html
import re

# Year groups are stored as strings: "N" (nursery), "R" (reception), "1".."13".
YEAR_ORDER = ["N", "R"] + [str(i) for i in range(1, 14)]
KEY_STAGES = {
    "EYFS": ["N", "R"],
    "KS1": ["1", "2"],
    "KS2": ["3", "4", "5", "6"],
    "KS3": ["7", "8", "9"],
    "KS4": ["10", "11"],
    "KS5": ["12", "13"],
}
_KS_NUM = {"1": "KS1", "2": "KS2", "3": "KS3", "4": "KS4", "5": "KS5"}


def strip_html(text: str | None) -> str:
    if not text:
        return ""
    text = re.sub(r"<(br|/p|/li|/h\d|/div)[^>]*>", " ", text, flags=re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text)
    return re.sub(r"\s+", " ", text).strip()


def snippet(text: str, length: int = 280) -> str:
    text = text.strip()
    if len(text) <= length:
        return text
    cut = text[:length].rsplit(" ", 1)[0]
    return cut + "…"


def _any(patterns, text):
    return any(re.search(p, text, re.I) for p in patterns)


# ---------------------------------------------------------------- role type
ROLE_RULES = [
    ("Leadership", [r"\bhead\s?teacher\b", r"\bprincipal\b", r"\bdeputy head", r"\bassistant head",
                    r"\bvice[- ]principal", r"\bexecutive head", r"\bhead of school\b",
                    r"\bdirector of (education|learning|teaching)", r"\bCEO\b"]),
    ("Middle leadership", [r"\bhead of (?!school\b)", r"\bsubject lead", r"\b(phase|year|key stage|ks\d|curriculum|department|faculty|maths|english|science) lead(er)?\b",
                           r"\bSENC?O\b", r"\bSENDCo\b", r"\bcoordinator\b", r"\bTLR\b", r"\bdesignated safeguarding lead\b"]),
    ("Cover / supply", [r"\bcover supervisor", r"\bcover teacher", r"\bsupply\b", r"\bcover (assistant|support)\b"]),
    ("Teaching assistant / support", [r"\bteaching assistant", r"\bTA\b", r"\bHLTA\b", r"\bhigher level teaching",
                                      r"\blearning support", r"\bLSA\b", r"\bSNA\b", r"\b1[:-]1\b", r"\bone[- ]to[- ]one\b",
                                      r"\bnursery (nurse|practitioner|assistant)", r"\bearly years (practitioner|educator|assistant)",
                                      r"\bclassroom assistant", r"\blearning mentor", r"\bpupil support", r"\bSEN(D)? (support )?assistant",
                                      r"\bteaching and learning assistant", r"\bbehaviour (mentor|support)", r"\bapprentice teaching"]),
    ("Teacher", [r"\bteacher\b", r"\bteachers\b", r"\blecturer\b", r"\bECTs?\b", r"\bNQTs?\b", r"\binstructor\b",
                 r"\bteacher of\b", r"\bclass teacher", r"\btutor\b"]),
]


def role_type(title: str) -> str:
    for name, pats in ROLE_RULES:
        if _any(pats, title):
            return name
    return "Non-teaching / other"


# ---------------------------------------------------------------- year groups
def explicit_years(text: str) -> list[str]:
    """Year groups explicitly mentioned in the text (e.g. 'Year 6', 'Y3/4', 'KS2', 'Reception')."""
    years: set[str] = set()
    for m in re.finditer(r"\b(?:years?|yrs?|y)\s?(\d{1,2})(?:\s?(?:[-/&]|and|to)\s?(?:y(?:ear)?\s?)?(\d{1,2}))?\b", text, re.I):
        a = int(m.group(1))
        b = int(m.group(2)) if m.group(2) else a
        if 1 <= a <= 13 and 1 <= b <= 13 and b >= a and b - a <= 6:
            years.update(str(i) for i in range(a, b + 1))
    for m in re.finditer(r"\b(?:KS|key stage)\s?([1-5])\b", text, re.I):
        years.update(KEY_STAGES[_KS_NUM[m.group(1)]])
    if re.search(r"\bEYFS\b|\bearly years\b|\bfoundation stage\b", text, re.I):
        years.update(KEY_STAGES["EYFS"])
    if re.search(r"\breception\b(?! (desk|staff|duties|team|area|office))|\bFS2\b", text, re.I):
        years.add("R")
    if re.search(r"\bnursery\b|\bFS1\b|\bpre-?school\b", text, re.I):
        years.add("N")
    if re.search(r"\bsixth form\b|\bpost[- ]16\b|\bA[- ]levels?\b|\bKS5\b", text, re.I):
        years.update(KEY_STAGES["KS5"])
    if re.search(r"\bGCSEs?\b", text, re.I):
        years.update(KEY_STAGES["KS4"])
    return [y for y in YEAR_ORDER if y in years]


def years_from_ages(low, high) -> list[str]:
    """Year groups a school covers, from its statutory age range (e.g. 4-11 -> R..6)."""
    try:
        low, high = int(low), int(high)
    except (TypeError, ValueError):
        return []
    out = []
    for idx, label in enumerate(YEAR_ORDER):
        i = idx - 1  # N=-1, R=0, Y1=1 ...
        if low <= i + 4 and i + 5 <= high:
            out.append(label)
    return out


# ---------------------------------------------------------------- phase
def phases(text: str, gias_phase: str | None = None, school_type: str | None = None, ages=None) -> list[str]:
    out: set[str] = set()
    gp = (gias_phase or "").lower()
    if "nursery" in gp:
        out.add("Nursery")
    if "primary" in gp:
        out.add("Primary")
    if "secondary" in gp:
        out.add("Secondary")
    if "all-through" in gp or "all through" in gp:
        out.update({"Primary", "Secondary", "All-through"})
    if "16 plus" in gp:
        out.add("Sixth form / FE")
    st = (school_type or "").lower()
    if "special" in st or "pupil referral" in st or "alternative provision" in st:
        out.add("Special / AP")
    if "college" in st or "further education" in st:
        out.add("Sixth form / FE")
    if ages and not out:
        yrs = years_from_ages(*ages)
        if any(y in yrs for y in ["N", "R", "1", "2", "3", "4", "5", "6"]):
            out.add("Primary")
        if any(y in yrs for y in ["7", "8", "9", "10", "11"]):
            out.add("Secondary")
    t = text
    if re.search(r"\bprimary\b|\binfant\b|\bjunior\b|\bfirst school\b", t, re.I):
        out.add("Primary")
    if re.search(r"\bsecondary\b|\bhigh school\b|\bupper school\b|\bGCSE", t, re.I):
        out.add("Secondary")
    if re.search(r"\bsixth form\b|\bpost[- ]16\b|\bA[- ]level|\bfurther education\b|\bcollege\b", t, re.I):
        out.add("Sixth form / FE")
    if re.search(r"\bnursery\b|\bEYFS\b|\bearly years\b|\bpre-?school\b", t, re.I):
        out.add("Nursery")
    if re.search(r"\bspecial school\b|\bpupil referral\b|\balternative provision\b|\bPRU\b", t, re.I):
        out.add("Special / AP")
    order = ["Nursery", "Primary", "Secondary", "All-through", "Sixth form / FE", "Special / AP"]
    return [p for p in order if p in out]


# ---------------------------------------------------------------- subjects (title only, to avoid noise)
SUBJECTS = {
    "Maths": r"\bmaths?\b|\bmathematics\b|\bnumeracy\b",
    "English": r"\benglish\b(?! as an additional)|\bliteracy\b",
    "Science": r"(?<!computer )\bsciences?\b",
    "Biology": r"\bbiology\b",
    "Chemistry": r"\bchemistry\b",
    "Physics": r"\bphysics\b",
    "Computing / ICT": r"\bcomputing\b|\bcomputer science\b|\bICT\b",
    "History": r"\bhistory\b",
    "Geography": r"\bgeography\b",
    "Humanities": r"\bhumanities\b",
    "RE / RS": r"\breligious (education|studies)\b|\bRE\b|\bRS\b|\bphilosophy\b",
    "MFL": r"\bMFL\b|\bmodern (foreign )?languages?\b|\bfrench\b|\bspanish\b|\bgerman\b|\bmandarin\b|\bitalian\b",
    "Art & Design": r"\bart\b|\bart (and|&) design\b|\bphotography\b",
    "Design & Technology": r"\bdesign (and|&) technology\b|\bD\s?&\s?T\b|\bDT\b|\bfood (tech|technology|preparation)|\btextiles\b|\bengineering\b",
    "Music": r"\bmusic\b",
    "Drama": r"\bdrama\b|\bperforming arts\b|\bdance\b",
    "PE": r"\bPE\b|\bphysical education\b|\bsports?\b",
    "Business / Economics": r"\bbusiness\b(?! manager)|\beconomics\b|\baccounting\b",
    "Psychology / Sociology": r"\bpsychology\b|\bsociology\b|\bcriminology\b",
    "Media / Film": r"\bmedia\b|\bfilm studies\b",
    "PSHE / Citizenship": r"\bPSHE\b|\bcitizenship\b|\bRSHE\b",
    "Health & Social Care": r"\bhealth (and|&) social care\b|\bchild development\b",
    "EAL": r"\bEAL\b|\benglish as an additional language\b",
}


def subjects(title: str) -> list[str]:
    return [name for name, pat in SUBJECTS.items() if re.search(pat, title, re.I)]


# ---------------------------------------------------------------- QTS / ECT / trainee
def qts_info(title: str, text: str, role: str) -> dict:
    both = f"{title} {text}"
    trainee = _any([r"\btrainee teacher", r"\bschool direct\b", r"\bsalaried trainee", r"\bteacher apprentice",
                    r"\bapprentice teacher", r"\bPGTA\b", r"\bpostgraduate teaching apprenticeship",
                    r"\bworking towards QTS", r"\bassessment only route", r"\bITT\b"], both)
    not_required = _any([r"\bunqualified teacher", r"\bQTS (is )?not (required|essential|necessary)",
                         r"\bwithout QTS\b", r"\bno QTS\b", r"\binstructor\b", r"\bQTS (is )?desirable",
                         r"\bQTS or (working|equivalent)", r"\bdo not need (to have )?QTS\b"], both)
    required = _any([r"\bqualified teacher status\b", r"\bQTS\b", r"\bQTLS\b", r"\bqualified teacher\b",
                     r"\bPGCE\b"], both)
    ect = _any([r"\bECTs?\b", r"\bNQTs?\b", r"\bearly career teachers?\b", r"\bnewly qualified\b",
                r"\bearly career framework\b"], both)
    inferred = False
    if not_required or trainee:
        qts = "not_required"
    elif required:
        qts = "required"
    elif role in ("Teacher", "Leadership", "Middle leadership"):
        qts, inferred = "required", True
    elif role in ("Teaching assistant / support", "Non-teaching / other", "Cover / supply"):
        qts, inferred = "not_required", True
    else:
        qts = "unknown"
    return {"qts": qts, "qts_inferred": inferred, "ect": ect and role in ("Teacher", "Middle leadership"), "trainee": trainee}


# ---------------------------------------------------------------- working pattern & contract
def working_pattern(text: str, employment_types=None) -> list[str]:
    out: set[str] = set()
    for t in employment_types or []:
        t = str(t).upper()
        if "FULL" in t:
            out.add("Full time")
        if "PART" in t:
            out.add("Part time")
        if "SHARE" in t:
            out.add("Job share")
        if "TEMP" in t or "CONTRACT" in t:
            out.add("Fixed term / temporary")
    if re.search(r"\bfull[- ]time\b", text, re.I):
        out.add("Full time")
    if re.search(r"\bpart[- ]time\b|\b0\.\d+\s?FTE\b|\b\d+ days? (a|per) week\b", text, re.I):
        out.add("Part time")
    if re.search(r"\bjob[- ]share\b", text, re.I):
        out.add("Job share")
    if re.search(r"\bterm[- ]time only\b|\bterm[- ]time\b", text, re.I):
        out.add("Term time only")
    order = ["Full time", "Part time", "Job share", "Term time only", "Fixed term / temporary"]
    return [p for p in order if p in out]


def contract(text: str) -> list[str]:
    out = []
    if re.search(r"\bpermanent\b", text, re.I):
        out.append("Permanent")
    if re.search(r"\bfixed[- ]term\b|\btemporary\b|\b\d+ (month|term|year)s? contract\b", text, re.I):
        out.append("Fixed term")
    if re.search(r"\bmaternity (cover|leave)\b|\bparental leave cover\b", text, re.I):
        out.append("Maternity cover")
    return out


# ---------------------------------------------------------------- salary
def salary(text: str) -> dict:
    nums = []
    for m in re.finditer(r"£\s?(\d{1,3}(?:,\d{3})+|\d{4,6})(?:\.\d{2})?\s?(k\b)?", text or "", re.I):
        v = int(m.group(1).replace(",", ""))
        if m.group(2):
            v *= 1000
        if 8000 <= v <= 250000:
            nums.append(v)
    for m in re.finditer(r"£\s?(\d{2,3})k\b", text or "", re.I):
        nums.append(int(m.group(1)) * 1000)
    scales = []
    checks = [("MPS", r"\bMPS\b|\bmain pay (scale|range)\b|\bM[1-6]\s?[-–]\s?M?[1-6]\b"),
              ("UPS", r"\bUPS\b|\bupper pay (scale|range)\b"),
              ("Leadership scale", r"\bleadership (pay )?(scale|spine|range)\b|\bL\d{1,2}\s?[-–]\s?L?\d{1,2}\b"),
              ("Unqualified scale", r"\bunqualified (teacher )?(pay )?(scale|range)\b|\bUQT\b"),
              ("TLR", r"\bTLR\s?\d?[a-c]?\b"),
              ("SEN allowance", r"\bSEN(D)? allowance\b")]
    for label, pat in checks:
        if re.search(pat, text or "", re.I):
            scales.append(label)
    return {"salary_min": min(nums) if nums else None, "salary_max": max(nums) if nums else None, "pay_scales": scales}


def is_send(text: str, school_type: str | None = None) -> bool:
    if school_type and re.search(r"special|pupil referral|alternative provision", school_type, re.I):
        return True
    return bool(re.search(r"\bSEND?\b|\bspecial educational needs\b|\bautis|\bASD\b|\bASC\b|\bSEMH\b|\bPMLD\b|\bSLD\b|\bresource base\b|\bspecialist provision\b", text, re.I))


def start_date(text: str) -> str | None:
    m = re.search(r"\bstart(?:ing)?(?: date)?\s?(?:is|:|from|in|on)?\s?((?:january|february|march|april|may|june|july|august|september|october|november|december)\s?(?:20\d\d)?|asap|as soon as possible|immediately|easter|the summer term|the spring term)", text, re.I)
    if not m:
        return None
    s = m.group(1).strip()
    return "ASAP" if s.lower() in ("asap", "as soon as possible", "immediately") else s.title()


def classify(title: str, text: str, *, employment_types=None, school: dict | None = None) -> dict:
    school = school or {}
    combined = f"{title} {text}"
    role = role_type(title)
    out = {
        "role": role,
        "phases": phases(combined, school.get("phase"), school.get("type"),
                         (school.get("low_age"), school.get("high_age")) if school.get("low_age") else None),
        "years": explicit_years(title + " " + text[:2500]),
        "school_years": years_from_ages(school.get("low_age"), school.get("high_age")),
        "subjects": subjects(title),
        "pattern": working_pattern(combined, employment_types),
        "contract": contract(combined),
        "send": is_send(combined, school.get("type")),
        "start": start_date(text),
    }
    out.update(qts_info(title, text, role))
    out.update(salary(combined))
    out["tlr"] = "TLR" in out["pay_scales"]
    return out
