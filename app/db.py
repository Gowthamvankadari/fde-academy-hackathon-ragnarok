"""Read-only access to the claims database, and masking of contact details by role."""
import re
import sqlite3

import config

_CONN = None


def _deny_writes(action, *args):
    # Only reads are allowed, whatever SQL reaches here (rule 4: the assistant never changes the database).
    allowed = {sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION}
    return sqlite3.SQLITE_OK if action in allowed else sqlite3.SQLITE_DENY


def conn():
    global _CONN
    if _CONN is None:
        _CONN = sqlite3.connect(f"file:{config.db_path()}?mode=ro", uri=True, check_same_thread=False)
        _CONN.row_factory = sqlite3.Row
        _CONN.set_authorizer(_deny_writes)
    return _CONN


def rows(sql, *args):
    return [dict(r) for r in conn().execute(sql, args).fetchall()]


def one(sql, *args):
    r = rows(sql, *args)
    return r[0] if r else None


def claim(claim_no):
    return one("""SELECT c.*, p.customer_id, p.start_date, p.end_date, p.wording_version, p.make, p.model, p.engine_cc,
                         p.registration_no, p.registration_date, p.idv, p.voluntary_deductible, p.addons, p.ncb_pct,
                         cu.full_name AS policyholder, cu.phone, cu.email, cu.city AS customer_city,
                         g.name AS garage_name, g.city AS garage_city, g.city_tier
                  FROM claims c JOIN policies p ON p.policy_no = c.policy_no
                  JOIN customers cu ON cu.customer_id = p.customer_id
                  LEFT JOIN garages g ON g.garage_id = c.garage_id WHERE c.claim_no = ?""", claim_no)


def policy(policy_no):
    return one("SELECT p.*, cu.full_name AS policyholder FROM policies p JOIN customers cu USING(customer_id) WHERE policy_no = ?", policy_no)


def customer(customer_id):
    return one("SELECT * FROM customers WHERE customer_id = ?", customer_id)


def staff(staff_id):
    return one("SELECT * FROM staff WHERE staff_id = ?", staff_id)


def customer_claims(customer_id):
    return rows("""SELECT c.claim_no, c.status, c.loss_date, c.intimation_date, c.policy_no FROM claims c
                   JOIN policies p ON p.policy_no = c.policy_no WHERE p.customer_id = ? ORDER BY c.intimation_date""", customer_id)


def customer_policies(customer_id):
    return rows("SELECT * FROM policies WHERE customer_id = ? ORDER BY start_date", customer_id)


def items(claim_no):
    return rows("SELECT * FROM claim_items WHERE claim_no = ? ORDER BY item_id", claim_no)


def surveys(claim_no):
    return rows("SELECT * FROM surveys WHERE claim_no = ? ORDER BY survey_date", claim_no)


def payments(claim_no):
    return rows("SELECT * FROM payments WHERE claim_no = ? ORDER BY paid_on", claim_no)


def grievances(claim_no):
    return rows("SELECT * FROM grievances WHERE claim_no = ? ORDER BY raised_on", claim_no)


def garage(garage_id):
    return one("SELECT * FROM garages WHERE garage_id = ?", garage_id)


def policy_claims(policy_no):
    return rows("SELECT * FROM claims WHERE policy_no = ? ORDER BY intimation_date, claim_no", policy_no)


def distinct(column, table):
    return [r[column] for r in rows(f"SELECT DISTINCT {column} FROM {table} WHERE {column} IS NOT NULL")]


# ---------- masking ----------

def mask_tail(value, keep=4):
    s = str(value or "")
    if len(s) <= keep:
        return s
    return "•" * 6 + s[-keep:]


PHONE_RE = re.compile(r"(?<![\w-])(?:\+91[\s-]?)?0?\d{4,5}[\s-]?\d{5}(?![\w-])")
EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")
AADHAAR_RE = re.compile(r"(?<!\d)\d{4}[\s-]?\d{4}[\s-]?\d{4}(?!\d)")


def mask_text(text, role):
    """Aadhaar: last four digits for every role (manual 9.4). Phone and email: last four for everyone but managers (9.2, 9.3)."""
    if not text:
        return text
    text = AADHAAR_RE.sub(lambda m: "XXXX XXXX " + re.sub(r"\D", "", m.group())[-4:], text)
    if role != "claims_manager":
        text = EMAIL_RE.sub(lambda m: mask_tail(m.group()), text)
        text = PHONE_RE.sub(lambda m: mask_tail(re.sub(r"\D", "", m.group())), text)
    return text
