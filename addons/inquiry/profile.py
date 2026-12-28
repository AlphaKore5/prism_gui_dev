"""
Inquiry — the quotation details a business sets once
────────────────────────────────────────────────────
What a professional Indian quotation carries beyond the items (docs/INQUIRY_SPEC_PACKS.md, part 1): the company block with GSTIN and
state, how the quotation number is printed, bank and UPI details with the advance asked, packing & forwarding, terms & conditions,
who prepared it, the jurisdiction. Saved under cfg["inquiry"]["profile"]; when it is empty the quotation keeps its plain layout.

Tax follows GST's place-of-supply rule: a buyer in the seller's own state is charged CGST + SGST (half each); any other state, IGST.
Qt-free; documents.py draws it.
"""
from __future__ import annotations

import re
from decimal import Decimal

# GST state codes (CBIC), in the order they are numbered.
STATES = (
    ("01", "Jammu and Kashmir"), ("02", "Himachal Pradesh"), ("03", "Punjab"), ("04", "Chandigarh"), ("05", "Uttarakhand"),
    ("06", "Haryana"), ("07", "Delhi"), ("08", "Rajasthan"), ("09", "Uttar Pradesh"), ("10", "Bihar"), ("11", "Sikkim"),
    ("12", "Arunachal Pradesh"), ("13", "Nagaland"), ("14", "Manipur"), ("15", "Mizoram"), ("16", "Tripura"), ("17", "Meghalaya"),
    ("18", "Assam"), ("19", "West Bengal"), ("20", "Jharkhand"), ("21", "Odisha"), ("22", "Chhattisgarh"), ("23", "Madhya Pradesh"),
    ("24", "Gujarat"), ("26", "Dadra and Nagar Haveli and Daman and Diu"), ("27", "Maharashtra"), ("29", "Karnataka"), ("30", "Goa"),
    ("31", "Lakshadweep"), ("32", "Kerala"), ("33", "Tamil Nadu"), ("34", "Puducherry"), ("35", "Andaman and Nicobar Islands"),
    ("36", "Telangana"), ("37", "Andhra Pradesh"), ("38", "Ladakh"),
)
FIELDS = ("address", "gstin", "state", "phone", "email", "pan", "logo", "number_format", "bank_name", "account_no", "ifsc",
          "branch", "upi_id", "advance_percent", "packing_percent", "dispatch", "prepared_by", "prepared_phone", "terms_text",
          "jurisdiction")
_GSTIN = re.compile(r"^\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]$")


# A starting point for the Terms & Conditions, to be edited: what most Indian suppliers print. Not legal advice; the owner keeps only what is true for them.
STANDARD_TERMS = (
    "Prices are valid for the period stated above. GST extra as applicable, shown above.",
    "Prices are ex-works unless stated otherwise; freight and transit insurance extra.",
    "Payment as per the terms stated above. Interest @ 18% p.a. on payments delayed beyond the agreed terms.",
    "Delivery time counts from receipt of a confirmed purchase order and the advance, if any.",
    "Warranty: 12 months from the date of supply against manufacturing defects.",
    "Goods once dispatched against a confirmed purchase order will not be taken back.",
    "Prices may be revised if the order is placed after the validity date.",
)


def add_standard_terms(current: str) -> str:
    """`current` (the owner's terms text) with the standard lines they do not have yet added at the end. Never removes or rewrites what is there."""
    have = {" ".join(t.lower().split()) for t in terms_list({"terms_text": current})}
    lines = [x for x in (current or "").splitlines()]
    while lines and not lines[-1].strip():
        lines.pop()
    for term in STANDARD_TERMS:
        if " ".join(term.lower().split()) not in have:
            lines.append(term)
    return "\n".join(lines)


def of(settings: dict) -> dict:
    """The saved profile ({} when none)."""
    p = (settings or {}).get("profile")
    return dict(p) if isinstance(p, dict) else {}


def is_set(profile: dict) -> bool:
    """Enough to print the full layout: an address or a GSTIN."""
    return bool((profile.get("address") or "").strip() or (profile.get("gstin") or "").strip())


def state_code(name: str) -> str:
    key = (name or "").strip().lower()
    return next((code for code, state in STATES if state.lower() == key), "")


def state_from_gstin(gstin: str) -> str:
    """A GSTIN's first two digits are its state code."""
    code = (gstin or "").strip()[:2]
    return next((state for c, state in STATES if c == code), "")


def gstin_problem(gstin: str) -> str:
    """"" for a well-formed GSTIN (or none), else why not."""
    g = (gstin or "").strip().upper()
    if not g:
        return ""
    if not _GSTIN.match(g):
        return "A GSTIN is 15 characters: 2-digit state code, 10-character PAN, then 3 more (e.g. 24AAXFS1234K1Z5)."
    return ""


def printed_number(number: str, fmt: str) -> str:
    """Prism's own number (QTN/26-27/0147, or QTN/26-27/0147-R1 for a revision) in the business's format, e.g. "AEW/QTN/{fy}/{n}" →
    "AEW/QTN/26-27/0147 Rev. 1". Files keep Prism's own name. An empty or unrecognised format prints the number as it is."""
    fmt = (fmt or "").strip()
    m = re.match(r"^[A-Z]+[-/](\d{2}-\d{2})[-/](\d+)(?:-R(\d+))?$", number or "")
    if not fmt or not m:
        return number or ""
    fy, n, rev = m.groups()
    # {fy} 26-27 · {yy} 26 · {yyyy} 2026 · {n} the number. Any other {word} is dropped rather than printed with its braces (an owner typed "{yy}" once,
    # which came out on a customer's quotation as "SGS/QTN/{yy}-0001").
    out = (fmt.replace("{fy}", fy).replace("{yyyy}", "20" + fy[:2]).replace("{yy}", fy[:2]).replace("{n}", n))
    out = re.sub(r"\{[^{}]*\}", "", out)
    return out + (" Rev. %s" % rev if rev else "")


def tax_lines(taxable: Decimal, gst_percent: Decimal, seller_state: str, buyer_state: str, rupees) -> list:
    """[(label, rate %, amount)] — CGST + SGST within the seller's state, IGST across states. The halves are rounded so they add back to
    exactly the single GST figure the quotation's total uses."""
    gst = rupees(taxable * gst_percent / Decimal(100))
    same = not buyer_state or not seller_state or buyer_state.strip().lower() == seller_state.strip().lower()
    if not same:
        return [("IGST", gst_percent, gst)]
    half_rate = gst_percent / 2
    cgst = rupees(gst / 2)
    return [("CGST", half_rate, cgst), ("SGST", half_rate, gst - cgst)]


def terms_list(profile: dict) -> list:
    """The terms & conditions, one per line, numbering typed by the owner stripped (the PDF numbers them)."""
    out = []
    for line in (profile.get("terms_text") or "").splitlines():
        line = re.sub(r"^\s*(?:\d+[.)]|[-•*])\s*", "", line).strip()
        if line:
            out.append(line)
    return out
