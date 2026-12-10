"""Hur varje entitetstyp hämtas, visas i listor och detaljvy, och vad den är relaterad till.

Ren logik utan UI, så att den går att testa separat. Fältnamnen kommer från de
faktiska svaren från Research-tjänsterna (test). Där formen är okänd (Persons och
Organizations kräver inloggning) är koden medvetet tolerant.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Awaitable, Callable

from rich.text import Text

from .client import ResearchClient

PAGE = 50
KINDS = ["publication", "project", "person", "organization"]
KIND_LABEL = {
    "publication": "Publikationer",
    "project": "Projekt",
    "person": "Personer",
    "organization": "Organisationer",
}
COLUMNS = {
    "publication": ["År", "Typ", "Titel", "Författare"],
    "project": ["ID", "Titel", "Start", "Slut"],
    "person": ["Namn", "CID", "ORCID", "Titel/enhet"],
    "organization": ["Namn", "Sökväg", "Typ"],
}

# Kolumnbredder; för publikationer och projekt är de minsta bredder som fit_widths utgår från
# (None = efter innehållet)
WIDTHS = {
    "publication": [5, 16, 42, None],
    "project": [6, 52, 10, 10],
    "person": [26, 10, 20, None],
    "organization": [36, 50, None],
}


def fit_widths(kind: str, total: int) -> list[int | None]:
    """Kolumnbredder för en lista som är `total` tecken bred: titeln (och författarna) får det
    som blir över, men aldrig mindre än i WIDTHS."""
    base = WIDTHS[kind]
    free = total - 2 * len(base) - 2  # 1 tecken utfyllnad per sida och kolumn, plus rullningslist
    if kind == "publication":
        rest = max(free - base[0] - base[1], base[2])
        title = max(rest * 3 // 5, base[2])
        return [base[0], base[1], title, max(rest - title, 10)]
    if kind == "project":
        return [base[0], max(free - base[0] - base[2] - base[3], base[1]), base[2], base[3]]
    return base


# Serversortering för sökning och sidindelade listor (fältnamnen provade mot testtjänsterna)
SORT = {
    "publication": {"sort": "Year", "sortOrder": "desc"},
    "project": {"sort": "EndDate", "sortOrder": "desc"},
}

# (total antal träffar eller None om allt redan är hämtat) hör ihop med listan
Loader = Callable[[int], Awaitable[tuple[list[dict], "int | None"]]]


@dataclass
class Related:
    label: str
    kind: str
    title: str
    loader: Loader


# --------------------------------------------------------------------------- hjälpare

def loc(d: dict | None, lang: str, *bases: str) -> str:
    """Första icke-tomma värdet av <bas>Swe/<bas>Eng i vald språkordning."""
    if not isinstance(d, dict):
        return ""
    order = ("Swe", "Eng") if lang == "sv" else ("Eng", "Swe")
    for base in bases:
        for suffix in order:
            v = d.get(base + suffix)
            if isinstance(v, str) and v.strip():
                return v.strip()
    return ""


def first(d: dict, key: str) -> str:
    v = d.get(key)
    if isinstance(v, list) and v:
        return str(v[0])
    return ""


def date(s: Any) -> str:
    if not isinstance(s, str) or s.startswith("0001"):
        return ""
    return s[:10]


def _list_from(data: Any, *keys: str) -> tuple[list[dict], "int | None"]:
    if isinstance(data, list):
        return data, None
    if isinstance(data, dict):
        for k in keys:
            if isinstance(data.get(k), list):
                return data[k], data.get("TotalCount")
        for v in data.values():  # okänd form: ta första listan
            if isinstance(v, list):
                return v, data.get("TotalCount")
    return [], None


def person_name(p: dict) -> str:
    return (
        p.get("DisplayName")
        or " ".join(x for x in (p.get("FirstName"), p.get("LastName")) if x)
        or "(namnlös)"
    )


def project_title(p: dict, lang: str) -> str:
    t = loc(p, lang, "ProjectTitle")
    if t:
        return t
    for k, v in p.items():  # SimpleProjectMetadata: okänd fältnamn, gissa
        if "title" in k.lower() and isinstance(v, str) and v:
            return v
    return "(utan titel)"


def project_span(p: dict) -> tuple[str, str]:
    contracts = p.get("Contracts") or []
    starts = [date(c.get("ContractStartDate")) for c in contracts]
    ends = [date(c.get("ContractEndDate")) for c in contracts]
    start = min((s for s in starts if s), default="") or date(p.get("StartDate"))
    end = max((e for e in ends if e), default="") or date(p.get("EndDate"))
    return start, end


def sort_items(kind: str, items: list[dict]) -> list[dict]:
    """För listor som hämtas hela (utan sort i API:t): samma ordning som SORT, poster utan värde sist."""
    if kind == "publication":
        return sorted(items, key=lambda d: str(d.get("Year") or ""), reverse=True)
    if kind == "project":
        return sorted(items, key=lambda d: project_span(d)[1], reverse=True)
    return items


def org_name(o: dict, lang: str) -> str:
    return loc(o, lang, "DisplayName", "Name") or "(namnlös enhet)"


# --------------------------------------------------------------------------- laddare

def search_loader(c: ResearchClient, kind: str, query: str) -> Loader:
    async def load(start: int):
        if kind == "publication":
            data = await c.get("publications", "/api/Publications", query=query, max=PAGE, start=start,
                               **SORT["publication"])
            return _list_from(data, "Publications")
        if kind == "project":
            data = await c.get("api", "/api/ProjectSearch", query=query, max=PAGE, start=start, **SORT["project"])
            return _list_from(data, "Projects")
        if kind == "person":
            data = await c.get("persons", "/api/Persons", query=query, maxCount=PAGE, start=start)
            return _list_from(data, "Persons")
        data = await c.get("organizations", "/api/Organizations", query=query, max=PAGE, start=start)
        return _list_from(data, "Organizations")

    return load


def paged(c: ResearchClient, service: str, path: str, key: str, **params: Any) -> Loader:
    async def load(start: int):
        return _list_from(await c.get(service, path, max=PAGE, start=start, **SORT["publication"], **params), key)

    return load


def whole(c: ResearchClient, service: str, path: str, *keys: str, **params: Any) -> Loader:
    async def load(start: int):
        items, _ = _list_from(await c.get(service, path, **params), *keys)
        return items, None

    return load


def single(item: dict) -> Loader:
    async def load(start: int):
        return [item], None

    return load


def empty() -> Loader:
    async def load(start: int):
        return [], None

    return load


# --------------------------------------------------------------------------- listrader

def row(kind: str, d: dict, lang: str, wide: bool = False) -> list[str]:
    if kind == "publication":
        authors = [person_name(p.get("PersonData") or {}) for p in d.get("Persons") or []]
        n = 10 if wide else 3
        a = ", ".join(authors[:n]) + (" m.fl." if len(authors) > n else "")
        return [
            str(d.get("Year") or ""),
            loc(d.get("PublicationType"), lang, "Name"),
            d.get("Title") or "(utan titel)",
            a,
        ]
    if kind == "project":
        s, e = project_span(d)
        return [str(d.get("ID") or d.get("Id") or ""), project_title(d, lang), s, e]
    if kind == "person":
        home = (d.get("OrganizationHome") or [{}])[0]
        where = loc(home, lang, "Title") or loc(home.get("OrganizationData"), lang, "DisplayName", "Name")
        return [person_name(d), first(d, "IdentifierCid"), first(d, "IdentifierOrcid"), where]
    types = ", ".join(loc(t, lang, "Name") for t in d.get("OrganizationTypes") or [])
    return [org_name(d, lang), loc(d, lang, "DisplayPath"), types]


# --------------------------------------------------------------------------- detaljvy

def _kv(t: Text, label: str, value: Any) -> None:
    if value in (None, "", [], {}):
        return
    t.append(f"{label}: ", style="dim")
    t.append(f"{value}\n")


def _heading(t: Text, label: str) -> None:
    t.append(f"\n{label}\n", style="bold cyan")


def _extras(t: Text, d: dict, shown: set[str]) -> None:
    rest = [
        (k, v)
        for k, v in d.items()
        if k not in shown and isinstance(v, (str, int, float, bool)) and v not in ("", None)
    ]
    if rest:
        _heading(t, "Övriga fält")
        for k, v in rest[:25]:
            _kv(t, k, v)


def render_detail(kind: str, d: dict, lang: str, is_full: bool) -> Text:
    t = Text()
    shown: set[str] = set()
    hint = "" if is_full else "\nTryck Enter för att hämta hela posten."

    if kind == "publication":
        t.append((d.get("Title") or "(utan titel)") + "\n", style="bold")
        t.append(f"{d.get('Year') or ''} · {loc(d.get('PublicationType'), lang, 'Name')}\n", style="dim")
        _kv(t, "Källa", (d.get("Source") or {}).get("Title"))
        _kv(t, "DOI", first(d, "IdentifierDoi"))
        _kv(t, "Research-ID", first(d, "IdentifierCplPubid"))
        _heading(t, "Författare")
        for p in d.get("Persons") or []:
            pd = p.get("PersonData") or {}
            orgs = [loc(o.get("OrganizationData"), lang, "DisplayName") for o in p.get("Organizations") or []]
            t.append(f"  {person_name(pd)}")
            if orgs:
                t.append(f"  – {'; '.join(x for x in orgs if x)}", style="dim")
            t.append("\n")
        shown |= {"Title", "Year", "Id"}
    elif kind == "project":
        t.append(project_title(d, lang) + "\n", style="bold")
        s, e = project_span(d)
        t.append(f"{s} – {e}\n", style="dim")
        desc = loc(d, lang, "ProjectDescription")
        if desc:
            t.append(f"\n{desc}\n")
        _heading(t, "Finansiering")
        for c in d.get("Contracts") or []:
            who = org_name(c.get("ContractOrganization") or {}, lang)
            amount = c.get("ContractAmount")
            t.append(f"  {who}")
            if amount:
                t.append(f"  {amount} {c.get('ContractCurrencyCode') or ''}", style="dim")
            t.append("\n")
        _heading(t, "Deltagare")
        for p in d.get("Persons") or []:
            role = p.get("PersonRoleName_sc" if lang == "sv" else "PersonRoleName_en") or ""
            t.append(f"  {person_name(p.get('Person') or {})}")
            if role:
                t.append(f"  – {role}", style="dim")
            t.append("\n")
        shown |= {"ID"}
    elif kind == "person":
        t.append(person_name(d) + "\n", style="bold")
        _kv(t, "CID", first(d, "IdentifierCid"))
        _kv(t, "ORCID", first(d, "IdentifierOrcid"))
        if d.get("OrganizationHome"):
            _heading(t, "Tillhörighet")
            for h in d["OrganizationHome"]:
                name = loc(h.get("OrganizationData"), lang, "DisplayName", "Name") or h.get("OrganizationId", "")
                t.append(f"  {loc(h, lang, 'Title')}  {name}  ", style="")
                t.append(f"{date(h.get('StartDate'))} – {date(h.get('EndDate'))}\n", style="dim")
        if d.get("Identifiers"):
            _heading(t, "Identifierare")
            for i in d["Identifiers"][:10]:
                _kv(t, (i.get("Type") or {}).get("Value", "?"), i.get("Value"))
        shown |= {"Id", "FirstName", "LastName", "DisplayName"}
    else:
        t.append(org_name(d, lang) + "\n", style="bold")
        _kv(t, "Sökväg", loc(d, lang, "DisplayPath"))
        _kv(t, "Typ", ", ".join(loc(x, lang, "Name") for x in d.get("OrganizationTypes") or []))
        _kv(t, "Ort", ", ".join(x for x in (d.get("City"), d.get("Country")) if x))
        _kv(t, "LDAP-kod", first(d, "IdentifierLdapCode"))
        if d.get("Identifiers"):
            _heading(t, "Identifierare")
            for i in d["Identifiers"][:10]:
                _kv(t, (i.get("Type") or {}).get("Value", "?"), i.get("Value"))
        shown |= {"Id"}

    _extras(t, d, shown)
    if hint:
        t.append(hint, style="italic dim")
    return t


# --------------------------------------------------------------------------- relaterat

def related(c: ResearchClient, kind: str, d: dict, lang: str) -> list[Related]:
    out: list[Related] = []
    if kind == "publication":
        seen: set[str] = set()
        for p in (d.get("Persons") or [])[:15]:
            pd = p.get("PersonData") or {}
            name = person_name(pd)
            if first(pd, "IdentifierCplPersonId"):
                params = {"cplPersonId": first(pd, "IdentifierCplPersonId")}
            elif first(pd, "IdentifierOrcid"):
                params = {"orcid": first(pd, "IdentifierOrcid")}
            else:
                continue
            out.append(Related(
                f"Publikationer av {name}", "publication", f"Publikationer av {name}",
                paged(c, "publications", "/api/PublicationsConnectedToPerson", "Publications", **params),
            ))
            for o in p.get("Organizations") or []:
                od = o.get("OrganizationData") or {}
                code = first(od, "IdentifierLdapCode")
                if code and code not in seen:
                    seen.add(code)
                    on = loc(od, lang, "DisplayName")
                    out.append(Related(
                        f"Publikationer från {on}", "publication", f"Publikationer från {on}",
                        paged(c, "publications", "/api/PublicationsConnectedToOrganization",
                              "Publications", ldapCode=code, recursiveSearch="true"),
                    ))
    elif kind == "project":
        for p in (d.get("Persons") or [])[:10]:
            pe = p.get("Person") or {}
            name = person_name(pe)
            out.append(Related(f"Person: {name}", "person", name, single(pe)))
            if pe.get("Id"):
                out.append(Related(
                    f"Publikationer av {name}", "publication", f"Publikationer av {name}",
                    paged(c, "publications", "/api/PublicationsConnectedToPerson", "Publications",
                          personId=pe["Id"]),
                ))
        for ct in (d.get("Contracts") or [])[:5]:
            co = ct.get("ContractOrganization")
            if co:
                out.append(Related(f"Finansiär: {org_name(co, lang)}", "organization",
                                   org_name(co, lang), single(co)))
    elif kind == "person":
        pid = d.get("Id")
        if pid:
            out.append(Related("Publikationer", "publication", f"Publikationer av {person_name(d)}",
                               paged(c, "publications", "/api/PublicationsConnectedToPerson",
                                     "Publications", personId=pid)))
            out.append(Related("Projekt", "project", f"Projekt för {person_name(d)}",
                               whole(c, "api", "/api/ProjectsConnectedToPerson", personId=pid)))
        for h in (d.get("OrganizationHome") or [])[:6]:
            oid = h.get("OrganizationId")
            if oid:
                nm = loc(h.get("OrganizationData"), lang, "DisplayName", "Name") or oid[:8]
                out.append(Related(f"Enhet: {nm}", "organization", nm,
                                   whole(c, "organizations", f"/api/Organizations/{oid}")))
    else:
        oid = d.get("Id")
        if oid:
            nm = org_name(d, lang)
            out.append(Related("Publikationer", "publication", f"Publikationer från {nm}",
                               paged(c, "publications", "/api/PublicationsConnectedToOrganization",
                                     "Publications", organizationId=oid, recursiveSearch="true")))
            out.append(Related("Projekt", "project", f"Projekt för {nm}",
                               whole(c, "api", "/api/ProjectsConnectedToOrganization", organizationId=oid)))
            out.append(Related("Personer", "person", f"Personer vid {nm}",
                               whole(c, "persons", f"/api/PersonsConnectedToOrganization/{oid}")))
            out.append(Related("Underenheter", "organization", f"Underenheter till {nm}",
                               whole(c, "organizations", f"/api/OrganizationChildrenMinimalData/{oid}")))
    return out


# --------------------------------------------------------------------------- övrigt

def full_endpoint(kind: str, d: dict) -> tuple[str, str] | None:
    """Tjänst och sökväg för att hämta hela posten, om id finns."""
    if kind == "publication" and d.get("Id"):
        return "publications", f"/api/CompletePublications/{d['Id']}"
    if kind == "project" and (d.get("ID") or d.get("Id")):
        return "api", f"/api/Projects/{d.get('ID') or d.get('Id')}"
    if kind == "person" and d.get("Id"):
        return "persons", f"/api/CompletePersons/{d['Id']}"
    if kind == "organization" and d.get("Id"):
        return "organizations", f"/api/Organizations/{d['Id']}"
    return None


def primary_id(kind: str, d: dict) -> str:
    if kind == "publication":
        return first(d, "IdentifierCplPubid") or str(d.get("Id") or "")
    if kind == "project":
        return str(d.get("ID") or d.get("Id") or "")
    if kind == "person":
        return first(d, "IdentifierCid") or str(d.get("Id") or "")
    return str(d.get("Id") or "")


def web_url(kind: str, d: dict, lang: str, base: str) -> str:
    if kind == "publication":
        return d.get("DetailsUrlSwe" if lang == "sv" else "DetailsUrlEng") or d.get("DetailsUrlEng") or ""
    if kind == "project" and (d.get("ID") or d.get("Id")):
        prefix = "" if lang == "sv" else "/en"
        return f"{base}{prefix}/project/?id={d.get('ID') or d.get('Id')}"
    return ""
