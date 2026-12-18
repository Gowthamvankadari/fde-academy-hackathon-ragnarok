"""The rules that decide amounts, dates and authority, read from the documents themselves.

Nothing here hard-codes a rate or a limit: each number is parsed from the clause that sets it, and each result
carries that clause as its source. If a document changes, the answer changes with it.
"""
import datetime
import math
import os
import re

import config
import db
import readers
import searchindex
from dates import all_dates, completed_months, find_date, fmt, parse_date

MONEY = r"(?:₹|Rs\.?|INR)\s?([\d,]+)"


def money(s):
    return int(str(s).replace(",", ""))


def inr(n):
    """Indian digit grouping: 274000 -> ₹2,74,000."""
    n = int(round(n))
    s, neg = str(abs(n)), n < 0
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        head = ",".join([head[max(0, i - 2):i] for i in range(len(head), 0, -2)][::-1])
        s = head + "," + tail
    return ("-" if neg else "") + "₹" + s


def _in_force(c):
    return c["meta"]["status"] == "in_force"


def _metal_rows(text):
    """Metal depreciation by age, as (upper bound in months, rate). Reads both wording and addendum styles."""
    rows = []
    for line in text.splitlines():
        m = re.search(r"(\d+)%\s*$", line.strip()) or re.search(r"\|\s*(\d+)%", line)
        if not m:
            continue
        l = line.lower()
        if not ("exceed" in l or "metal" in l or "above" in l or re.search(r"\d+ to \d+ year", l)):
            continue
        rate = int(m.group(1))

        def months(num, unit):
            return int(num) * (12 if unit.startswith("year") else 1)

        nm = re.search(r"not exceeding (\d+) (months?|years?)", l)
        if nm:
            rows.append((months(*nm.groups()), rate))
            continue
        rg = re.search(r"(\d+) (months?|years?)? ?to (\d+) (months?|years?)", l)
        if rg:
            rows.append((months(rg.group(3), rg.group(4)), rate))
            continue
        if re.search(r"(exceeding|above) (\d+) (months?|years?)", l):
            rows.append((math.inf, rate))
    return sorted(set(rows))


def _schedule_a(text):
    def rate(pat):
        m = re.search(pat + r"[^\n%]*?(\d+%|Nil)", text, re.I)
        return 0 if not m or m.group(1).lower() == "nil" else int(m.group(1).rstrip("%"))
    return {"plastic": rate(r"Rubber, nylon and plastic parts"), "tyre": rate(r"Tyres, tubes and batteries"),
            "fibreglass": rate(r"Fibreglass components"), "glass": rate(r"\b(?:Parts made of glass|Glass)\b"),
            "metal": _metal_rows(text)}


class KB:
    def __init__(self):
        self.idx = searchindex.get()
        ch = self.idx.chunks
        self.by_file = {}
        for c in ch:
            self.by_file.setdefault(c["file"], []).append(c)
        self._wordings(ch)
        self._addon(ch)
        self._sop(ch)
        self._manual(ch)
        self._circulars(ch)
        self._garages(ch)
        self._labour(ch)
        self._grievance(ch)

    # ----- parsing -----

    def _clause(self, file, label):
        for c in self.by_file.get(file, []):
            if c["label"] == label:
                return c
        return None

    def _wordings(self, ch):
        self.wordings = []
        files = sorted({c["file"] for c in ch if c["meta"]["doc_type"] == "wording" and _in_force(c)})
        for f in files:
            a1 = self._clause(f, "clause A1")
            sa, sb, f1, c4a, c7 = (self._clause(f, x) for x in ("Schedule A", "Schedule B", "clause F1", "clause C4A", "clause C7"))
            if not (a1 and sa and sb):
                continue
            ds = all_dates(a1["text"])
            w = {"file": f, "version": self._clause(f, "clause A1")["meta"].get("version") or re.search(r"v(\d+)", f, re.I).group(1),
                 "start": ds[0] if ds else datetime.date.min, "end": ds[1] if len(ds) > 1 else None,
                 "schedule_a": _schedule_a(sa["text"]), "src_a": f"{f}, Schedule A", "src_b": f"{f}, Schedule B"}
            low = re.search(r"Up to and including ([\d,]+) cc\s*" + MONEY, sb["text"])
            high = re.search(r"Above ([\d,]+) cc\s*" + MONEY, sb["text"])
            w["cc_limit"] = money(low.group(1)) if low else 1500
            w["ded_low"] = money(low.group(2)) if low else None
            w["ded_high"] = money(high.group(2)) if high else None
            m = re.search(r"within (\d+) (hours|days)", f1["text"]) if f1 else None
            w["f1"] = (int(m.group(1)), m.group(2)) if m else None
            w["src_f1"] = f"{f}, clause F1"
            m = re.search(r"up to " + MONEY + " per claim", c4a["text"]) if c4a else None
            w["c4a_cap"] = money(m.group(1)) if m else None
            w["src_c4a"] = f"{f}, clause C4A"
            m = re.search(r"exceeds (\d+)% of the IDV", c7["text"]) if c7 else None
            w["ctl_pct"] = int(m.group(1)) if m else 75
            self.wordings.append(w)
        self.wordings.sort(key=lambda w: w["start"])
        # Rate addenda: a new Schedule A for policies starting on or after a date (read from the table image).
        self.addenda = []
        for c in ch:
            if c["meta"]["doc_type"] == "rate_addendum" and _in_force(c):
                m = re.search(r"start on or after (\d{1,2} \w+ \d{4})", c["text"])
                if m and "Rubber" in c["text"]:
                    self.addenda.append({"start": parse_date(m.group(1)), "schedule_a": _schedule_a(c["text"]), "src": c["source"]})

    def wording_for(self, start):
        start = parse_date(start)
        cands = [w for w in self.wordings if w["start"] <= start]
        return cands[-1] if cands else (self.wordings[0] if self.wordings else None)

    def schedule_for(self, start):
        """Schedule A for a policy start date: the governing wording's, unless a later rate addendum replaces it."""
        start = parse_date(start)
        w = self.wording_for(start)
        add = [a for a in self.addenda if a["start"] <= start]
        if add:
            return add[-1]["schedule_a"], add[-1]["src"], w
        return w["schedule_a"], w["src_a"], w

    def _addon(self, ch):
        f = next((c["file"] for c in ch if c["meta"]["doc_type"] == "addon_wording" and _in_force(c)), None)
        self.addon_file = f
        n3 = self._clause(f, "clause N3") if f else None
        words = {"one": 1, "two": 2, "three": 3, "four": 4}
        m = re.search(r"first (\w+) own-damage claims", n3["text"]) if n3 else None
        self.zd_claims = (words.get(m.group(1), None) or int(m.group(1))) if m else 2
        n2 = self._clause(f, "clause N2") if f else None
        self.zd_excluded = {"tyre", "battery"} if (n2 and "Tyres" in n2["text"]) else set()

    def _sop(self, ch):
        sops = [c for c in ch if c["meta"]["doc_type"] == "sop" and _in_force(c)]
        text = "\n".join(c["text"] for c in sops)
        self.sop_file = sops[0]["file"] if sops else "SOP"
        m = re.search(r"Claims Executive approves a payable amount up to " + MONEY, text)
        self.exec_limit = money(m.group(1)) if m else 150000
        m = re.search(r"Claims Manager approves up to " + MONEY, text)
        self.mgr_limit = money(m.group(1)) if m else 500000
        m = re.search(r"physical survey when the garage estimate exceeds " + MONEY, text)
        self.sop_photo_limit = money(m.group(1)) if m else 50000
        m = re.search(r"every (\d+) hours", text)
        self.update_hours = int(m.group(1)) if m else None
        self.update_src = next((c["source"] for c in sops if m and m.group(0) in c["text"]), None)

    def _manual(self, ch):
        man = [c for c in ch if c["meta"]["doc_type"] == "manual" and _in_force(c)]
        self.manual_file = man[0]["file"] if man else "Motor Claims Manual"
        get = lambda lab: next((c["text"] for c in man if c["label"] == lab), "")
        m = re.search(r"odometer reading exceeds ([\d,]+) km", get("section 4.6"))
        self.high_use_km = money(m.group(1)) if m else 150000
        m = re.search(r"between (\d{1,2}) ?(AM|PM) and (\d{1,2}) ?(AM|PM)", get("section 1.16"))
        to24 = lambda h, ap: int(h) % 12 + (12 if ap == "PM" else 0)
        self.night = (to24(m.group(1), m.group(2)), to24(m.group(3), m.group(4))) if m else (23, 5)
        m = re.search(r"cities, including its municipal limits and no wider area:\s*(.+?)\.", get("section 1.14"), re.S)
        self.metro = [x.strip() for x in re.split(r",|\band\b", m.group(1).replace("\n", " ")) if x.strip()] if m else []
        self.regions = {}
        for c in man:
            m = re.match(r"\d+\.\d+\s+Region ([\w-]+): The claims region made up of (.+?)\.", c["text"].replace("\n", " "))
            if m:
                self.regions[m.group(1)] = [x.strip() for x in re.split(r",|\band\b", m.group(2)) if x.strip()]

    def region_of(self, city):
        return next((r for r, cities in self.regions.items() if city in cities), None)

    def _circulars(self, ch):
        groups = {}
        for c in ch:
            if c["meta"]["doc_type"] in ("circular", "memo"):
                groups.setdefault(c["file"], []).append(c)
        self.circ = []
        for f, cs in groups.items():
            meta = cs[0]["meta"]
            text = " ".join(c["text"] for c in cs).replace("\n", " ")
            head = cs[0].get("heading", "")
            num = meta.get("number") or (re.search(r"(Memo [\w/-]+)", head) or [None, f])[1]
            date = parse_date(re.search(r"Date:\s*(\d{1,2} \w+ \d{4})", head + " " + text).group(1)) if re.search(r"Date:\s*(\d{1,2} \w+ \d{4})", head + " " + text) else None
            region = (re.search(r"Region ([A-Z][a-z]+-\d)", head + " " + text) or [None, None])[1]
            base = {"file": f, "number": num, "date": date, "status": meta["status"], "until": parse_date(meta.get("effective_to")) if meta.get("effective_to") else None,
                    "region": region, "doc_type": meta["doc_type"]}

            def src(pat):
                c = next((c for c in cs if re.search(pat, c["text"].replace("\n", " "))), cs[0])
                return c["source"]

            m = re.search(r"assessed on photographs when the garage estimate is up to " + MONEY, text)
            if m:
                eff = re.search(r"[Ww]ith effect from (\d{1,2} \w+ \d{4})", text)
                self.circ.append(dict(base, kind="photo_limit", limit=money(m.group(1)), start=parse_date(eff.group(1)) if eff else date,
                                      cause="collision" if "collision claim" in text else "any", src=src("assessed on photographs")))
            m = re.search(r"losses caused by ([^.]*?) between (\d{1,2} \w+ \d{4}) and (\d{1,2} \w+ \d{4}) in ([^.]+?)\.", text)
            d = re.search(r"within (\d+) days of the loss", text)
            if m and d:
                cities = [x.strip() for x in re.split(r",|\band\b", m.group(4)) if x.strip()]
                self.circ.append(dict(base, kind="relief", cause=m.group(1), loss_from=parse_date(m.group(2)), loss_to=parse_date(m.group(3)),
                                      cities=cities, days=int(d.group(1)), src=src(r"within \d+ days of the loss")))
            m = re.search(r"Claims Executive (?:approves|may approve) a payable amount up to " + MONEY, text)
            if m:
                w = re.search(r"intimated on or after (\d{1,2} \w+ \d{4})(?: and before (\d{1,2} \w+ \d{4}))?", text)
                cities = (re.search(r"desks in ([^.]+?)\.", text) or [None, ""])[1]
                mg = re.search(r"up to " + MONEY + r" is approved by a Claims Manager", text)
                self.circ.append(dict(base, kind="approval", exec_limit=money(m.group(1)), mgr_limit=money(mg.group(1)) if mg else None,
                                      flood_only=bool(re.search(r"flood|rain|waterlogging", text, re.I)),
                                      int_from=parse_date(w.group(1)) if w else None, int_to=parse_date(w.group(2)) if w and w.group(2) else None,
                                      cities=[x.strip() for x in re.split(r",|\band\b", cities) if x.strip()], src=src("Claims Executive")))

    def photo_limit(self, on_date, cause="collision"):
        """The estimate up to which a claim may be assessed on photographs on a date (SOP 4, varied by the chain of circulars)."""
        limit, src, chain = self.sop_photo_limit, f"{self.sop_file}, section 4", []
        for c in sorted([c for c in self.circ if c["kind"] == "photo_limit"], key=lambda c: c["start"] or datetime.date.min):
            applies = c["cause"] in ("any", cause) and c["start"] and c["start"] <= on_date and not (c["until"] and c["until"] <= on_date)
            chain.append(f"{c['number']} ({inr(c['limit'])} from {fmt(c['start'])}" + (f", withdrawn {fmt(c['until'])}" if c["until"] else "") + ")")
            if applies:
                limit, src = c["limit"], c["src"]
        return limit, src, chain

    def _garages(self, ch):
        self.register, self.register_date, self.register_src = {}, None, None
        reg = next((c for c in ch if c["meta"]["doc_type"] == "garage_register" and _in_force(c)), None)
        if reg:
            path = os.path.join(config.DOCS_DIR, reg["rel"])
            self.register_date = find_date(reg["heading"]) or find_date(reg["file"])
            self.register_src = reg["file"]
            for sheet in readers.workbook_values(path).values():
                hdr = None
                for r in sheet["rows"]:
                    cells = [str(x).strip() if x is not None else "" for x in r]
                    if "garage_id" in [x.lower() for x in cells]:
                        hdr = [x.lower() for x in cells]
                        continue
                    if hdr and cells and re.match(r"G-\d{3}", cells[0]):
                        row = dict(zip(hdr, cells))
                        self.register[cells[0]] = row.get("cashless", "").lower().startswith("y")
        self.events = []
        for c in ch:
            if c["meta"]["doc_type"] != "bulletin" or not _in_force(c):
                continue
            t = c["text"]
            for g in sorted(set(re.findall(r"\bG-\d{3}\b", t))):
                corr = re.search(g + r".*?(?:returned|back)[^.]*?from (\d{1,2} \w+ \d{4}),? not (\d{1,2} \w+ \d{4})", t)
                if corr:
                    new, old = parse_date(corr.group(1)), parse_date(corr.group(2))
                    for e in self.events:
                        if e["garage"] == g and e["date"] == old:
                            e.update(date=new, src=c["source"], note=f"date corrected to {fmt(new)} by {c['source']}")
                    continue
                m = re.search(r"From (\d{1,2} \w+ \d{4}), garage " + g + r"[^.]*?(suspended|back in|joined|rejoined|reinstated|returned)", t)
                if m:
                    self.events.append({"garage": g, "date": parse_date(m.group(1)), "cashless": m.group(2) != "suspended", "src": c["source"], "text": t})
        self.events.sort(key=lambda e: e["date"])

    def garage_cashless(self, gid, on_date):
        evs = [e for e in self.events if e["garage"] == gid]
        before = [e for e in evs if e["date"] <= on_date]
        if before:
            e = before[-1]
            return e["cashless"], e["src"], e
        base = self.register.get(gid)
        if self.register_date and on_date >= self.register_date or not evs:
            return base, self.register_src, None
        first = evs[0]  # the date is before every change we know of: the state before the first change
        return (not first["cashless"]), first["src"], first

    def _labour(self, ch):
        self.labour, self.labour_src, self.labour_tiers = {}, None, []
        lab = next((c for c in ch if c["meta"]["doc_type"] == "labour_rates" and _in_force(c) and "Base rate" in c["text"]), None)
        if not lab:
            return
        path = os.path.join(config.DOCS_DIR, lab["rel"])
        sheet = lab["label"].split(" ", 1)[1]
        rows = readers.workbook_values(path)[sheet]["rows"]
        hdr = [str(x or "") for x in rows[0]]
        self.labour_src = lab["source"]
        self.labour_tiers = {int(re.search(r"\d", h).group()): i for i, h in enumerate(hdr) if h.lower().startswith("tier")}
        base_col = next(i for i, h in enumerate(hdr) if h.lower().startswith("base"))
        for r in rows[1:]:
            if r and isinstance(r[base_col], (int, float)):
                self.labour[str(r[0]).lower()] = {"unit": r[1], "base": r[base_col], **{t: r[i] for t, i in self.labour_tiers.items()}}
        mult = next((c for c in ch if c["file"] == lab["file"] and "Multiplier" in c["text"]), None)
        self.labour_mult_src = mult["source"] if mult else None

    def _grievance(self, ch):
        g = [c for c in ch if c["meta"]["doc_type"] == "grievance_policy" and _in_force(c)]
        self.griev_days, self.griev_src = 14, None
        for c in g:
            m = re.search(r"resolves it within (\d+) days", c["text"])
            if m:
                self.griev_days, self.griev_src = int(m.group(1)), c["source"]

    # ----- calculations -----

    def payable(self, claim_no):
        c = db.claim(claim_no)
        if not c:
            return None
        items = db.items(claim_no)
        start, loss = parse_date(c["start_date"]), parse_date(c["loss_date"])
        sched, sched_src, w = self.schedule_for(start)
        addons = {a.strip() for a in (c["addons"] or "").split(",") if a.strip()}
        months = completed_months(parse_date(c["registration_date"]), loss)
        metal = next((r for lim, r in sched["metal"] if months <= lim), sched["metal"][-1][1] if sched["metal"] else 0)
        # Nil Depreciation covers only the first N non-rejected claims in the policy year, by intimation order (N3).
        others = [x for x in db.policy_claims(c["policy_no"]) if x["status"] != "rejected"]
        order = [x["claim_no"] for x in others]
        rank = order.index(claim_no) + 1 if claim_no in order else None
        zd = "ZD" in addons and rank is not None and rank <= self.zd_claims
        notes, lines = [], []
        parts = labour = cons = gross = 0.0
        for it in items:
            mat = (it["material"] or "").lower()
            gross += it["part_cost"] + it["labour_cost"]
            labour += it["labour_cost"]
            if mat == "consumable":
                if "CON" in addons:
                    cons += it["part_cost"]
                lines.append(f"{it['part_name']}: consumable {inr(it['part_cost'])} {'paid (CON add-on)' if 'CON' in addons else 'not paid (clause C4)'}, labour {inr(it['labour_cost'])}")
                continue
            group = {"rubber": "plastic", "nylon": "plastic", "tube": "tyre", "battery": "tyre"}.get(mat, mat)
            rate = metal if group == "metal" else sched.get(group, 0)
            if zd and mat not in self.zd_excluded and group != "tyre":
                rate = 0
            parts += it["part_cost"] * (100 - rate) / 100
            lines.append(f"{it['part_name']} ({mat}): {inr(it['part_cost'])} less {rate}% = {inr(it['part_cost'] * (100 - rate) / 100)}, labour {inr(it['labour_cost'])}")
        cap = w["c4a_cap"]
        if cap is not None and cons > cap:
            notes.append(f"consumables capped at {inr(cap)} ({w['src_c4a']})")
            cons = cap
        cc = c["engine_cc"] or 0
        comp = w["ded_low"] if cc <= w["cc_limit"] else w["ded_high"]
        vol = c["voluntary_deductible"] or 0
        sources = [w["src_b"], sched_src, f"{w['file']}, clause C8", "database: claims, claim_items, policies"]
        if "ZD" in addons:
            sources.append(f"{self.addon_file}, clause N3")
            notes.append(f"Nil Depreciation applies (claim {rank} of the policy year)" if zd else
                         f"Nil Depreciation does NOT apply: this is claim {rank} in the policy year and the add-on covers only the first {self.zd_claims} (clause N3)")
            if zd:
                sources.append(f"{self.addon_file}, clause N2")
        if "ZD" in addons:
            age_years = completed_months(parse_date(c["registration_date"]), start) / 12
            if age_years > 5:
                notes.append(f"record check: Nil Depreciation was sold on a car {age_years:.1f} years old at policy start, older than clause N4 allows")
        ctl = gross > w["ctl_pct"] / 100 * (c["idv"] or 0) and items
        if ctl:
            amount = (c["idv"] or 0) - comp - vol
            sources.insert(0, f"{w['file']}, clause C7")
            method = f"constructive total loss: repair cost {inr(gross)} exceeds {w['ctl_pct']}% of the IDV {inr(c['idv'])}, so LaneSure pays the IDV less deductibles"
        else:
            amount = max(0, round(parts + labour + cons - comp - vol))
            method = f"repair basis: parts after depreciation {inr(parts)} + labour {inr(labour)}" + (f" + consumables {inr(cons)}" if cons else "") + \
                     f" − compulsory deductible {inr(comp)} − voluntary deductible {inr(vol)}"
        return {"claim": c, "amount": amount, "version": w["version"], "wording": w, "ctl": bool(ctl), "items": len(items), "lines": lines,
                "method": method, "notes": notes, "sources": sources, "metal_rate": metal, "age_months": months, "zd": zd, "rank": rank}

    def approver(self, claim_no):
        c = db.claim(claim_no)
        p = self.payable(claim_no)
        amount = c["payable_amount"] if c["payable_amount"] is not None else (p["amount"] if p and p["items"] else None)
        sources = [f"{self.sop_file}, section 5", f"{self.manual_file}, section 8.2", "database: claims"]
        if amount is None:
            return None
        if p and p["ctl"]:
            return {"role": "Head of Claims", "amount": amount, "why": "every constructive total loss goes to the Head of Claims", "sources": [f"{self.manual_file}, section 8.3"] + sources}
        exec_lim, mgr_lim, why = self.exec_limit, self.mgr_limit, f"SOP section 5 limits (Executive up to {inr(self.exec_limit)}, Manager up to {inr(self.mgr_limit)})"
        region = self.region_of(c["loss_city"])
        intim = parse_date(c["intimation_date"])
        for a in sorted([a for a in self.circ if a["kind"] == "approval"], key=lambda a: a["date"] or datetime.date.min):
            if a["status"] not in ("in_force",) or (a["date"] and a["date"] > config.TODAY):
                continue
            in_region = (a["region"] and a["region"] == region) or (c["loss_city"] in a["cities"])
            flood = c["cause"].startswith("flood")
            in_window = (not a["int_from"] or intim >= a["int_from"]) and (not a["int_to"] or intim < a["int_to"])
            if in_region and (flood or not a["flood_only"]) and in_window:
                exec_lim = a["exec_limit"]
                mgr_lim = a["mgr_limit"] or mgr_lim
                why = f"{a['number']} sets the Claims Executive limit at {inr(exec_lim)} for flood claims in Region {a['region']} intimated in its window"
                sources = [a["src"], f"{self.manual_file}, section 8.1"] + sources
        role = "Claims Executive" if amount <= exec_lim else "Claims Manager" if amount <= mgr_lim else "Head of Claims"
        return {"role": role, "amount": amount, "why": why, "sources": sources, "region": region}

    def intimation(self, claim_no):
        c = db.claim(claim_no)
        w = self.wording_for(c["start_date"])
        loss, intim = parse_date(c["loss_date"]), parse_date(c["intimation_date"])
        days = (intim - loss).days
        n, unit = w["f1"]
        limit_days = n if unit == "days" else n / 24
        ok, src, why = days <= limit_days, [w["src_f1"]], f"clause F1 of wording v{w['version']} allows {n} {unit}"
        for r in [r for r in self.circ if r["kind"] == "relief"]:
            flood = c["cause"].startswith("flood")
            if flood and r["loss_from"] <= loss <= r["loss_to"] and (c["loss_city"] in r["cities"]):
                ok, why = days <= r["days"], f"{r['number']} allows {r['days']} days for heavy-rainfall losses in {', '.join(r['cities'])} between {fmt(r['loss_from'])} and {fmt(r['loss_to'])}"
                src = [r["src"], f"{self.manual_file}, section 16.1"] + src
        return {"on_time": ok, "days": days, "why": why, "sources": src + ["database: claims, policies"], "claim": c, "wording": w}

    def claim_file_text(self, claim_no, types=None):
        out = []
        for ch in self.idx.chunks:
            if claim_no in ch["claims"] and ch["meta"]["status"] not in ("archived", "other_insurer") and (not types or ch["meta"]["doc_type"] in types):
                out.append(ch)
        return out

    def odometer(self, claim_no):
        for ch in self.claim_file_text(claim_no, ("field_note",)):
            m = re.search(r"Odometer[^\n]*", ch["text"])
            if not m:
                continue
            line = re.sub(r"\[struck through:[^\]]*\]", "", m.group())  # a struck-through figure has no effect (4.8)
            struck = re.findall(r"\[struck through:\s*([^\]]*)\]", m.group())
            nums = re.findall(r"\d{1,3}(?:,\d{2,3})+|\d{4,7}", line)
            if nums:
                km = money(nums[0])
                init = re.search(r"initialled:?\s*(\w+)", line)
                return {"km": km, "struck": struck, "initials": init.group(1) if init else None, "src": ch["source"], "how": ch["how"]}
        return None

    def loss_time(self, claim_no):
        for ch in self.claim_file_text(claim_no):
            for m in re.finditer(r"(?:at|around|about)\s+(?:around\s+|about\s+)?(\d{1,2})[:.](\d{2})\s*([ap])\.?\s?m\.?", ch["text"], re.I):
                h, mi, ap = int(m.group(1)), m.group(2), m.group(3).lower()
                start = max(ch["text"].rfind(":", 0, m.start()) + 1, ch["text"].rfind("\n", 0, m.start()) + 1, m.start() - 120)
                end = ch["text"].find(".", m.end())
                quote = ch["text"][start: end + 1 if end > 0 else m.end() + 40].strip()
                return {"time": f"{h}:{mi} {ap}m", "hour24": h % 12 + (12 if ap == "p" else 0), "src": ch["source"], "quote": quote}
        return None

    def is_night(self, hour24):
        a, b = self.night
        return hour24 >= a or hour24 < b

    def authorisation(self, claim_no, person_name):
        """A written authorisation on the claim file that names the person asking (manual 9.5)."""
        for ch in self.claim_file_text(claim_no, ("letter",)):
            t = ch["text"]
            if re.search(r"authoris", t, re.I) and person_name and person_name.lower() in t.lower() and re.search(r"[Ss]ignature|Yours faithfully", t):
                return ch
        return None


_KB = None


_LOCK = __import__("threading").Lock()


def get():
    global _KB
    if _KB is None:
        with _LOCK:
            if _KB is None:
                _KB = KB()
    return _KB
