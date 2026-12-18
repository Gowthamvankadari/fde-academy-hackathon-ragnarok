"""Date helpers: the data room writes dates as '14 December 2026', '2026-12-14', '11/12/2026' and '17/12/26'."""
import datetime
import re

MONTHS = {m: i for i, m in enumerate(["january", "february", "march", "april", "may", "june", "july", "august",
                                      "september", "october", "november", "december"], 1)}
MONTHS.update({k[:3]: v for k, v in list(MONTHS.items())})
_MON = r"(January|February|March|April|May|June|July|August|September|October|November|December|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sept|Sep|Oct|Nov|Dec)"
DATE_RE = re.compile(r"(\d{1,2})(?:st|nd|rd|th)?\s+" + _MON + r"\.?,?\s+(\d{4})"
                     r"|(\d{4})-(\d{2})-(\d{2})|(\d{1,2})/(\d{1,2})/(\d{2,4})"
                     r"|" + _MON + r"\s+(\d{1,2}),?\s+(\d{4})", re.I)


def _mk(y, m, d):
    try:
        return datetime.date(int(y), int(m), int(d))
    except ValueError:
        return None


def _from_match(m):
    g = m.groups()
    if g[0]:
        return _mk(g[2], MONTHS[g[1].lower()[:3]], g[0])
    if g[3]:
        return _mk(g[3], g[4], g[5])
    if g[6]:
        y = int(g[8])
        return _mk(y + 2000 if y < 100 else y, g[7], g[6])  # day first, as in India
    return _mk(g[11], MONTHS[g[9].lower()[:3]], g[10])


def parse_date(s):
    if isinstance(s, datetime.date):
        return s
    m = DATE_RE.search(str(s or ""))
    return _from_match(m) if m else None


find_date = parse_date


def all_dates(s):
    return [d for d in (_from_match(m) for m in DATE_RE.finditer(s or "")) if d]


def fmt(d):
    return f"{d.day} {d:%B %Y}" if d else ""


def completed_months(start, end):
    months = (end.year - start.year) * 12 + end.month - start.month
    return months - (1 if end.day < start.day else 0)
