"""
Prism Prospector — CSV import, the way Apollo's importer reads a file
──────────────────────────────────────────────────────────────────────
Apollo's "Import a CSV" is a mapping step, not a guess: "map your CSV column
headers to the corresponding Apollo field… When possible, Apollo automatically
detects and maps fields for you." sheet.py only ever guessed — by alias, with
no way to correct it — and its aliases did not know Apollo's own export: a
file straight out of Apollo ("First Name", "Last Name", "Person Linkedin Url")
lost every name and every profile link on the way in.

This module is the mapping step's model, for the Import wizard
(addons/leads/import_wizard.py):

  · tabs(path)                        the sheets a file holds, with row counts
  · read_table(path, sheet)           one tab: (name, header, rows) — or, with
                                      ALL_SHEETS, every tab as one table
  · guess_mapping(header, kind)       a field for every column, best guess
  · contacts_from_rows(…)             rows → Leads    (kind "contacts")
  · accounts_from_rows(…)             rows → companies (kind "accounts")

Fields, as Apollo's importer offers them. Every column is mapped to one: a
field, CUSTOM ("keep as a custom field" — the value is kept on the record
under the column's own header, sheet.py's rule that nothing the owner typed
is lost) or SKIP ("do not import").

Stdlib-only and Qt-free; the readers are sheet.py's.
"""
from __future__ import annotations

import re

from . import sheet as _sheet
from .models import Lead

CUSTOM = "custom"
SKIP = "skip"

# (key, label) — what the mapping step's drop-down offers, in its order, named
# the way Apollo's importer names them ("contact first name", "account name").
CONTACT_FIELDS = (
    ("first_name", "Contact first name"), ("last_name", "Contact last name"),
    ("name", "Contact full name"), ("title", "Contact title"),
    ("company", "Account name"), ("website", "Account website"),
    ("email", "Contact email"), ("phone", "Contact phone"),
    ("linkedin", "Contact LinkedIn URL"),
    ("city", "Contact city"), ("state", "Contact state"),
    ("country", "Contact country"), ("location", "Contact location"),
    ("industry", "Account industry"), ("seniority", "Contact seniority"),
    ("department", "Contact department"), ("headcount", "Account # employees"),
    ("since", "In role since"), ("stage", "Contact stage"),
)
ACCOUNT_FIELDS = (
    ("name", "Account name"), ("website", "Account website"),
    ("city", "Account city"), ("state", "Account state"),
    ("country", "Account country"), ("location", "Account location"),
    ("industry", "Account industry"), ("headcount", "Account # employees"),
    ("phone", "Account phone"), ("linkedin", "Account LinkedIn URL"),
    ("stage", "Account stage"),
)
FIELDS = {"contacts": CONTACT_FIELDS, "accounts": ACCOUNT_FIELDS}
EXTRA_CHOICES = ((CUSTOM, "Keep as a custom field"), (SKIP, "Do not import"))

# Header spellings per field. EXACT matches first (a header that IS the
# alias), then prefixes ("Email Address 2" → email) — and among equal
# matches the leftmost column wins, so Apollo's "Email" beats its later
# "Email Status", and its "Company" beats "Company Name for Emails".
_CONTACT_ALIASES = {
    "first_name": ("first name", "firstname", "first", "given name"),
    "last_name": ("last name", "lastname", "surname", "family name", "last"),
    "name": ("name", "full name", "contact name", "person", "contact",
             "person name", "lead name", "target person", "contact person",
             "contact person name", "decision maker", "decision maker name",
             "key contact", "key person", "owner name", "person to contact",
             "point of contact", "concerned person", "authorised person",
             "authorized person", "proprietor name", "director name",
             "नाम", "નામ"),
    "title": ("title", "job title", "designation", "role", "position",
              "headline"),
    "company": ("company", "company name", "organisation", "organization",
                "account", "account name", "firm", "employer",
                "company name for emails", "name of company",
                "name of the company", "name of firm", "name of the firm",
                "name of organisation", "firm name", "business name",
                "client name", "customer name", "party name", "कंपनी", "કંપની"),
    "website": ("website", "company website", "url", "domain", "site",
                "company domain", "account website", "web"),
    "email": ("email", "e-mail", "email address", "work email", "mail",
              "contact email", "business email", "email id", "e-mail id",
              "mail id", "emails", "email ids", "ईमेल", "ઈમેલ"),
    "phone": ("phone", "phone number", "mobile", "mobile phone", "work phone",
              "work direct phone", "corporate phone", "direct phone",
              "contact no", "phone no.", "phone no", "number", "telephone",
              "mobile no", "mobile number", "contact number", "whatsapp",
              "whatsapp number", "cell", "tel", "मोबाइल", "મોબાઇલ"),
    "linkedin": ("linkedin", "linkedin url", "person linkedin url",
                 "linkedin profile", "profile url", "profile",
                 "linkedin profile url"),
    "city": ("city", "town", "शहर", "શહેર"),
    "state": ("state", "province", "region/state"),
    "country": ("country", "nation"),
    "location": ("location", "region", "geo", "area", "address"),
    "industry": ("industry", "sector", "vertical", "industry category"),
    "seniority": ("seniority", "level", "management level"),
    "department": ("department", "departments", "function", "sub departments"),
    "headcount": ("# employees", "employees", "employee count", "company size",
                  "headcount", "approx employee size", "no. of employees",
                  "number of employees", "size"),
    "since": ("in role since", "role since", "since", "start date", "tenure"),
    "stage": ("stage", "contact stage", "lead stage", "prospect stage"),
}
_ACCOUNT_ALIASES = {
    "name": ("account name", "company name", "company", "name", "organisation",
             "organization", "account", "firm", "business name",
             "name of company", "name of the company", "name of firm",
             "name of the firm", "name of organisation", "firm name",
             "client name", "customer name", "party name", "कंपनी", "કંપની"),
    "website": ("account website", "website", "company website", "domain",
                "url", "site", "company domain", "web"),
    "city": ("city", "town"),
    "state": ("state", "province"),
    "country": ("country", "nation"),
    "location": ("location", "region", "geo", "area", "address", "hq",
                 "headquarters"),
    "industry": ("industry", "sector", "vertical", "industry category"),
    "headcount": ("# employees", "employees", "employee count", "company size",
                  "headcount", "approx employee size", "no. of employees",
                  "number of employees", "size"),
    "phone": ("phone", "phone number", "company phone", "telephone",
              "contact no", "number"),
    "linkedin": ("company linkedin url", "linkedin", "linkedin url",
                 "company linkedin"),
    "stage": ("account stage", "stage", "company stage"),
}
_ALIASES = {"contacts": _CONTACT_ALIASES, "accounts": _ACCOUNT_ALIASES}
# Fields a file commonly spreads over several columns, any one of them filled:
# Apollo's export has "Work Direct Phone", "Mobile Phone" and "Corporate
# Phone", and the number is usually in only one. Mapped from every matching
# column; the row reads the first one that holds a value (_cells).
_MULTI = frozenset({"phone"})
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")


def _norm(value) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip().lower()


def _reader(path: str):
    return (_sheet._read_xlsx if str(path).lower().endswith((".xlsx", ".xlsm"))
            else _sheet._read_csv)


# read_table's `sheet` for every tab at once, and what the table is called.
ALL_SHEETS = "*"
ALL_SHEETS_NAME = "All sheets"
# The column an all-tabs table adds: which tab each row came from.
SHEET_COLUMN = "Sheet"


def tabs(path: str) -> list:
    """[(sheet name, data rows)] for every tab with a header — what the wizard
    offers when a workbook holds more than one."""
    return [(name, len(rows)) for name, _header, rows in _reader(path)(path)]


def read_table(path: str, sheet: str = ""):
    """(sheet name, header, rows) for one tab — the named one (exact, any
    case), else the first. With ALL_SHEETS, every tab as ONE table
    (_all_tabs). Raises ValueError for a file with no rows at all; OSError /
    zipfile errors pass through for the caller to word."""
    tables = [(name, [str(h or "").strip() for h in header], rows)
              for name, header, rows in _reader(path)(path)]
    if not tables:
        raise ValueError("This file has no rows to import.")
    tables = [(name, *_header_row(header, rows)) for name, header, rows in tables]
    if sheet == ALL_SHEETS:
        return _all_tabs(tables) if len(tables) > 1 else tables[0]
    for name, cells, rows in tables:
        if sheet and _norm(name) == _norm(sheet):
            return name, cells, rows
    return tables[0]


def _known(header) -> int:
    """How many of these cells name a field Prism knows."""
    return sum(1 for f in guess_mapping(header, "contacts") if f not in (CUSTOM, SKIP))


def _header_row(header, rows) -> tuple:
    """(header, rows) with the header where it really is: below a title such as
    "Vendor list 2026", or made up ("Column 1") when the first line is already
    somebody's details."""
    if any(_EMAIL.search(h) or _is_phone(h) for h in header):
        width = max([len(header)] + [len(r) for r in rows])
        return [f"Column {i + 1}" for i in range(width)], [list(header)] + list(rows)
    if _known(header) == 0 or sum(1 for h in header if h) <= 1:
        for at, row in enumerate(rows[:10]):
            cells = [str(c or "").strip() for c in row]
            if _known(cells) >= 2 and not any(_EMAIL.search(c) for c in cells):
                return cells, rows[at + 1:]
    return header, rows


def _all_tabs(tables) -> tuple:
    """Every tab as one table: the columns of all of them in the order met
    (one header in two tabs, any case, is ONE column; a blank header stays its
    own column), each row under its own tab's columns and blank where its tab
    has none — and a last column, SHEET_COLUMN, naming the tab each row came
    from, which the mapping step keeps as a custom field."""
    header, at = [], {}
    for t, (_name, cells, _rows) in enumerate(tables):
        for c, h in enumerate(cells):
            key = _norm(h) or f"\x00{t}:{c}"
            if key not in at:
                at[key] = len(header)
                header.append(h)
    sheet_at = len(header)
    header.append(SHEET_COLUMN)
    out = []
    for t, (name, cells, rows) in enumerate(tables):
        place = [at[_norm(h) or f"\x00{t}:{c}"] for c, h in enumerate(cells)]
        for row in rows:
            merged = [""] * len(header)
            for c, value in enumerate(row):
                if c < len(place) and value not in (None, ""):
                    merged[place[c]] = value
            merged[sheet_at] = name
            out.append(merged)
    return ALL_SHEETS_NAME, header, out


def _key(value) -> str:
    """A header as its words alone, so "E-mail ID", "Mobile No." and
    "contact_person" read like their plain spellings."""
    return " ".join(w for w in re.split(r"[\s_\-./\\()\[\]:*,&'\"?]+", _norm(value)) if w)


# Too short or too common to match the start of a longer header ("Last Activity"
# is not a last name, "Name of Company" is not a person).
_EXACT_ONLY = frozenset({"first", "last", "name", "person", "contact", "mail", "account"})
# A header carrying one of these is ABOUT the thing, not the thing ("Contact Owner").
_NOISE = frozenset({"owner", "status", "type", "confidence", "source", "date", "count", "score"})
_COMPANY_WORDS = frozenset({"company", "firm", "organisation", "organization", "business",
                            "client", "party", "customer", "vendor"})
_NOT_COMPANY = frozenset({"size", "category", "address", "gst", "code", "id", "turnover", "remarks"})
_NOT_PERSON = _COMPANY_WORDS | {"file", "sheet", "product", "project", "event", "list", "campaign",
                                "user", "account", "father", "bank", "id"}
_PHONE_WORDS = frozenset({"mobile", "phone", "whatsapp", "telephone", "mob", "tel", "cell"})
_PLACE_WORDS = frozenset({"location", "address", "place", "district", "area"})
_NONE: frozenset = frozenset()
# (field, words that name it, words that rule it out) — for a header no spelling matched, in this order.
_HINTS = {
    "contacts": (
        ("linkedin", frozenset({"linkedin"}), frozenset({"company"})),
        ("email", frozenset({"email", "emails", "gmail", "mail"}), _NONE),
        ("phone", _PHONE_WORDS, _NONE),
        ("website", frozenset({"website", "web"}), _NONE),
        ("title", frozenset({"designation", "post", "position"}), _NONE),
        ("company", _COMPANY_WORDS, _NOT_COMPANY),
        ("name", frozenset({"name", "person", "attention"}), _NOT_PERSON),
        ("city", frozenset({"city"}), _NONE),
        ("location", _PLACE_WORDS, frozenset({"email", "mail", "web"})),
        ("industry", frozenset({"industry", "segment", "category", "sector"}), _NONE),
    ),
    "accounts": (
        ("linkedin", frozenset({"linkedin"}), _NONE),
        ("phone", _PHONE_WORDS, _NONE),
        ("website", frozenset({"website", "web"}), _NONE),
        ("name", _COMPANY_WORDS, _NOT_COMPANY),
        ("city", frozenset({"city"}), _NONE),
        ("location", _PLACE_WORDS, frozenset({"email", "mail", "web"})),
        ("industry", frozenset({"industry", "segment", "category", "sector"}), _NONE),
    ),
}
_DOMAIN = re.compile(r"^(https?://)?(www\.)?[\w-]+(\.[\w-]+)*\.[a-z]{2,}(/\S*)?$", re.I)
_PHONE = re.compile(r"^\+?[\d\s\-()]{10,18}$")
_COMPANYISH = re.compile(r"\b(pvt|ltd|llp|limited|inc|enterprises?|industries|solutions?|systems?|technologies|"
                         r"technology|services|traders|infotech|agency|corporation)\b", re.I)


def _is_phone(value) -> bool:
    return bool(_PHONE.match(value)) and 10 <= sum(c.isdigit() for c in value) <= 13


def _is_linkedin(value) -> bool:
    return "linkedin." in value.lower() or "/in/" in value.lower()


# What a column of this field must hold at least once: "Email Status" full of
# "Verified" is not an e-mail column, whatever its header says.
_MUST = {
    "email": lambda v: "@" in v,
    "phone": lambda v: sum(c.isdigit() for c in v) >= 6,
    "linkedin": _is_linkedin,
    "website": lambda v: "." in v,
    "name": lambda v: any(c.isalpha() for c in v) and "@" not in v,
}


def _values(rows, i, most: int = 40) -> list:
    """The first filled values of one column."""
    out = []
    for row in rows or ():
        value = " ".join(str(row[i]).split()) if i < len(row) and row[i] is not None else ""
        if value and not is_placeholder(value):
            out.append(value)
            if len(out) >= most:
                break
    return out


def _share(values, test) -> float:
    return sum(1 for v in values if test(v)) / len(values) if values else 0.0


def guess_mapping(header, kind: str, rows=None) -> list:
    """A field key (or CUSTOM) for every column, in column order — Apollo's
    "automatically detect and map". Each field is used once: exact header
    spellings first, then the start of one, then a telling word in the header,
    and — when `rows` are given — what the column actually holds, so a sheet
    with its own names for things still lands. Everything left over is CUSTOM
    (a blank header with nothing recognisable under it is SKIP)."""
    aliases = {f: tuple(_key(a) for a in names) for f, names in _ALIASES[kind].items()}
    cols = [_key(h) for h in header or ()]
    out = [SKIP if not _norm(h) else CUSTOM for h in header or ()]
    held = [_values(rows, i) for i in range(len(cols))]
    taken: set = set()

    def free(field) -> bool:
        return field in _MULTI or field not in taken

    def fits(i, field) -> bool:
        must = _MUST.get(field)
        return must is None or not held[i] or any(must(v) for v in held[i])

    def put(i, field):
        out[i] = field
        taken.add(field)

    for exact in (True, False):
        for i, c in enumerate(cols):
            if not c or out[i] != CUSTOM:
                continue
            for field, names in aliases.items():
                if not free(field):
                    continue
                if exact:
                    hit = c in names
                else:
                    hit = not (set(c.split()) & _NOISE) and any(
                        c.startswith(a) and len(a) > 3 and a not in _EXACT_ONLY for a in names)
                if hit and fits(i, field):
                    put(i, field)
                    break
    for i, c in enumerate(cols):
        words = set(c.split())
        if out[i] != CUSTOM or words & _NOISE:
            continue
        for field, telling, ruled_out in _HINTS[kind]:
            if free(field) and words & telling and not words & ruled_out and fits(i, field):
                put(i, field)
                break
    if rows is None:
        return out

    company = "company" if kind == "contacts" else "name"
    # A column headed "Name" that lists firms is the company, not a person.
    if kind == "contacts" and "company" not in taken and "name" in out:
        i = out.index("name")
        if _share(held[i], lambda v: bool(_COMPANYISH.search(v))) >= 0.6:
            out[i] = "company"
            taken.discard("name")
            taken.add("company")
    looks = [("email", lambda v: bool(_EMAIL.search(v))), ("linkedin", _is_linkedin),
             ("phone", _is_phone), ("website", lambda v: bool(_DOMAIN.match(v)))]
    if kind == "contacts" and not taken & {"name", "first_name"}:
        looks.append(("name", lambda v: bool(person_of(v)[1])))        # "Asha Rao, Director"
    looks.append((company, lambda v: bool(_COMPANYISH.search(v))))
    for field, test in looks:
        if field not in aliases or field in taken:
            continue
        for i in range(len(cols)):
            if out[i] in (CUSTOM, SKIP) and _share(held[i], test) >= (0.5 if field in ("name", company) else 0.6):
                put(i, field)
                break
    return out


# What a researched sheet writes where it found nothing. In a mapped field this
# means "blank", never a value: "Not Found" in a Website column is not a website
# (it once made 132 of 215 companies look like duplicates of each other), and
# "Not Found" in City is not a place to search. A CUSTOM column keeps what the
# owner typed, verbatim.
_PLACEHOLDERS = frozenset({
    "not found", "not available", "not applicable", "not provided", "not disclosed",
    "not listed", "not known", "no website", "no data", "n/a", "n.a.", "n.a", "nil",
    "none", "null", "nan", "unknown", "tbd", "-", "--", "—", "?"})


def is_placeholder(value) -> bool:
    """True for a cell that says there is nothing here ("Not Found", "N/A", "-")."""
    return _norm(value) in _PLACEHOLDERS


def _cells(row, header, mapping):
    """{field: value} and {header: value} (the CUSTOM columns) for one row.
    A field mapped twice keeps its first non-empty value; a placeholder
    ("Not Found", "N/A") in a field is a blank one."""
    fields, custom = {}, {}
    for i, target in enumerate(mapping):
        raw = row[i] if i < len(row) else None
        value = " ".join(str(raw).split()) if raw is not None else ""
        if not value or target == SKIP:
            continue
        if target == CUSTOM:
            key = (str(header[i]).strip() if i < len(header) else "") or f"Column {i + 1}"
            while key in custom and custom[key] != value:
                key += " (2)"
            custom[key] = value
        elif not is_placeholder(value):
            fields.setdefault(target, value)
    return fields, custom


def _place(fields) -> str:
    parts = [fields.get(k, "") for k in ("city", "state", "country")]
    joined = ", ".join(p for p in parts if p)
    return fields.get("location", "") or joined


# A name cell often holds the role too ("Asha Rao, Director"), or only the role
# still to be filled ("Founder/Director (verify)"), which is nobody's name.
_ROLE_WORDS = frozenset((
    "founder owner proprietor partner chairman chairperson director managing md "
    "ceo cto coo cfo president vice vp head manager gm general local branch "
    "regional plant works factory purchase procurement sales marketing operations "
    "project technical engineering engineer officer executive chief business "
    "development admin hr finance co it of the and").split())
_FILLERS = frozenset({"co", "it", "of", "the", "and", "local", "general", "business"})


def _words(text) -> list:
    return re.findall(r"[a-z]+", re.sub(r"\([^)]*\)", " ", str(text).lower()))


def person_of(cell) -> tuple:
    """(name, role) out of one name cell."""
    text = str(cell or "").strip()
    words = _words(text)
    if words and all(w in _ROLE_WORDS for w in words):
        return "", re.sub(r"\s*\([^)]*\)", "", text).strip()
    name, comma, rest = text.partition(",")
    if comma and any(w in _ROLE_WORDS - _FILLERS for w in _words(rest)):
        return name.strip(), rest.strip()
    return text, ""


def company_only_rows(header, rows, mapping) -> list:
    """The rows of a people import that name a company and no person, shaped as
    accounts_from_rows' companies, so they are kept in Companies and not lost."""
    out = []
    for row in rows or ():
        f, custom = _cells(row, header, mapping)
        cell = f.get("name", "")
        person = person_of(cell)[0] if cell else (f.get("first_name") or f.get("last_name"))
        if person or _EMAIL.search(f.get("email", "")) or f.get("linkedin"):
            continue
        if not (f.get("company") or f.get("website")):
            continue
        if cell:                                    # the role the file asks for
            custom[str(header[list(mapping).index("name")])] = cell
        company = {"name": f.get("company", ""), "website": f.get("website", ""),
                   "location": _place(f), "industry": f.get("industry", ""),
                   "headcount": f.get("headcount", ""), "phone": f.get("phone", ""),
                   "linkedin": "", "stage": f.get("stage", "")}
        if custom:
            company["custom"] = custom
        out.append(company)
    return out


def contacts_from_rows(header, rows, mapping, sheet_name: str = "") -> tuple:
    """(leads, skipped) — every row that identifies a PERSON as a Lead.

    Apollo's importer needs "at least one of Company Name, Company Website,
    Contact LinkedIn URL, Contact Email", and then refuses a file where "most
    rows need a valid full name". Prism keeps the row-level half of that: a
    row with a name, an e-mail or a LinkedIn link is a person; a row with
    only a company is not (that is an ACCOUNTS import), and is counted as
    skipped. Company and industry carry down a block of rows the way sheet.py
    has always read a block-formatted export."""
    leads, skipped = [], 0
    carry_company = carry_industry = ""
    for row in rows or ():
        f, custom = _cells(row, header, mapping)
        company = f.get("company") or carry_company
        industry = f.get("industry") or carry_industry
        carry_company, carry_industry = company, industry
        name, role = person_of(f.get("name", ""))
        if not f.get("name"):
            name = " ".join(p for p in (f.get("first_name", ""), f.get("last_name", "")) if p)
        found = _EMAIL.findall(f.get("email", ""))
        email = found[0] if found else ""
        linkedin = f.get("linkedin", "")
        if not (name or email or linkedin):
            if any(f.values()) or custom:
                skipped += 1
            continue
        lead = Lead(name=name, title=f.get("title", "") or role, company=company,
                    email=email, phone=f.get("phone", ""),
                    industry=industry or sheet_name)
        if found[1:]:
            lead.extra["other_emails"] = found[1:]
        if email:
            lead.extra["email_source"] = "sheet"     # the owner's own file had it
        # "stage" rides on the lead only as far as the import: the saved
        # contact keeps it as its own field (addons/leads/contacts.py).
        for key, value in (("linkedin", linkedin), ("website", f.get("website", "")),
                           ("location", _place(f)), ("since", f.get("since", "")),
                           ("seniority", f.get("seniority", "")),
                           ("department", f.get("department", "")),
                           ("headcount", f.get("headcount", "")),
                           ("stage", f.get("stage", ""))):
            if value:
                lead.extra[key] = value
        if custom:
            lead.extra["custom"] = custom
        leads.append(lead)
    return leads, skipped


def outcome(header, rows, mapping, kind: str) -> tuple:
    """(people, companies, left_out) — what importing these rows would keep,
    so the wizard can say it BEFORE the owner presses Import."""
    if kind == "accounts":
        companies, skipped = accounts_from_rows(header, rows, mapping)
        return 0, len(companies), skipped
    leads, skipped = contacts_from_rows(header, rows, mapping)
    only = company_only_rows(header, rows, mapping)
    return len(leads), len(only), max(0, skipped - len(only))


def accounts_from_rows(header, rows, mapping) -> tuple:
    """(companies, skipped) — every row that names a company (a name or a
    website) as {"name", "website", "location", "industry", "headcount",
    "phone", "linkedin", "stage", "custom"}. Rows naming none are skipped and counted;
    blank spacer rows are neither."""
    companies, skipped = [], 0
    for row in rows or ():
        f, custom = _cells(row, header, mapping)
        name, website = f.get("name", ""), f.get("website", "")
        if not (name or website):
            if any(f.values()) or custom:
                skipped += 1
            continue
        company = {"name": name, "website": website, "location": _place(f),
                   "industry": f.get("industry", ""),
                   "headcount": f.get("headcount", ""),
                   "phone": f.get("phone", ""), "linkedin": f.get("linkedin", ""),
                   "stage": f.get("stage", "")}
        if custom:
            company["custom"] = custom
        companies.append(company)
    return companies, skipped


def looks_like(header) -> str:
    """"contacts" when the header has a column that identifies a PERSON (a
    name, first/last name, e-mail or LinkedIn link), else "accounts" — the
    Import menu's pre-selection when the owner has not said which."""
    mapping = guess_mapping(header, "contacts")
    person = {"name", "first_name", "last_name", "email", "linkedin"}
    return "contacts" if person & set(mapping) else "accounts"
