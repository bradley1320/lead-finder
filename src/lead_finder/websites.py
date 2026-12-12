"""Find and read a lead's own website.

Two jobs:

1. **Find a site OpenStreetMap does not know about.** Guess the obvious domain
   from the name (Riverbend Dental -> riverbenddental.com) and accept it only
   if the page proves it is *this* business: the same phone number, or the same
   name together with its street, town or state. A guessed domain that exists
   but belongs to someone else is the failure being guarded against: the
   Dental Central at dentalcentral.com may be in another state.
2. **Fill gaps from the site.** Read the homepage, and a contact page if the
   homepage shows no email, to fill a missing phone or email.

robots.txt is honoured, every request has a short timeout, and no site gets
more than three requests: robots.txt, the homepage, one contact page.

"none found" means none of the guesses checked out. It does not prove the
business has no website; it may use another name, a .net, or only Facebook.
"""

from __future__ import annotations

import html as htmllib
import os
import re
from dataclasses import dataclass
from urllib.parse import unquote, urljoin, urlparse
from urllib.robotparser import RobotFileParser

import httpx

from lead_finder.leads import (
    SUFFIXES,
    US_STATES,
    Lead,
    fold,
    name_key,
    normalize_phone,
    phone_key,
    split_extension,
    state_code,
    us_digits,
)
from lead_finder.net import USER_AGENT

TIMEOUT = 10.0
_PHONE = re.compile(
    r"(?<!\d)(?:\+?1[\s.\-]?)?\(?([2-9]\d{2})\)?[\s.\-]?(\d{3})[\s.\-]?(\d{4})(?!\d)"
)
_EMAIL = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
_LINK = re.compile(r"<a\b[^>]*?href=[\"']([^\"'#]+)[\"'][^>]*>(.*?)</a>", re.I | re.S)
# Addresses that turn up in page source but belong to a site builder or a
# placeholder, never to the business. Placeholders are caught by the mailbox
# name too: a Rogers dentist's template showed example@mail.com.
_JUNK_EMAIL = re.compile(
    r"(sentry|wixpress|example\.(com|org|net)|domain\.com|email\.com|yourname|yourdomain"
    r"|^(example|test|your|name|email|user|someone)@|\.(png|jpe?g|gif|svg|webp)$)",
    re.I,
)
FREE_MAIL = {
    "gmail.com", "yahoo.com", "outlook.com", "hotmail.com", "aol.com", "icloud.com", "me.com",
    "live.com", "msn.com", "comcast.net", "att.net", "sbcglobal.net", "cox.net", "bellsouth.net",
}  # fmt: skip
SIBLING_PREFIX = 5
# A site that cannot be reached, and a URL that cannot be requested at all:
# OSM's website tag is typed by hand, and an invisible character pasted with
# it (U+200E) made httpx raise InvalidURL, which is not an HTTPError.
_UNREACHABLE = (httpx.HTTPError, httpx.InvalidURL)


@dataclass
class Page:
    url: str
    html: str
    text: str
    phones: list[str]
    emails: list[str]


@dataclass
class CheckSummary:
    listed: int = 0
    found: int = 0
    none_found: int = 0
    phones_added: int = 0
    emails_added: int = 0


def candidate_domains(name: str) -> list[str]:
    """`A & E Auto Repair` -> [aeautorepair.com, aandeautorepair.com]."""
    out: list[str] = []
    for keep_and in (False, True):
        drop = SUFFIXES - ({"and"} if keep_and else set())
        text = fold(name).lower().replace("&", " and ").replace("'", "")
        words = [w for w in re.sub(r"[^a-z0-9 ]", " ", text).split() if w not in drop]
        joined = "".join(words)
        domain = f"{joined}.com"
        if 3 <= len(joined) <= 40 and domain not in out:
            out.append(domain)
    return out


class SiteReader:
    """Fetches pages politely: robots.txt first, short timeouts, and a site
    that does not answer at all is never asked twice."""

    def __init__(self, client: httpx.Client):
        self.client = client
        self._robots: dict[str, RobotFileParser | bool] = {}
        self._dead: set[str] = set()

    def fetch(self, url: str) -> Page | None:
        root = _root(url)
        if root in self._dead or not self._allowed(url):
            return None
        try:
            resp = self.client.get(url, timeout=TIMEOUT, follow_redirects=True)
        except _UNREACHABLE:
            self._dead.add(root)
            return None
        if resp.status_code != 200 or "html" not in resp.headers.get("content-type", ""):
            return None
        return parse_page(str(resp.url), resp.text)

    def _allowed(self, url: str) -> bool:
        root = _root(url)
        if root not in self._robots:
            self._robots[root] = self._load_robots(root)
        rules = self._robots[root]
        if isinstance(rules, bool):
            return rules
        return rules.can_fetch(USER_AGENT, url)

    def _load_robots(self, root: str) -> RobotFileParser | bool:
        try:
            resp = self.client.get(root + "/robots.txt", timeout=TIMEOUT, follow_redirects=True)
        except _UNREACHABLE:
            self._dead.add(root)  # DNS or connection failure: the site is not there
            return False
        if resp.status_code in (401, 403):
            return False  # the robots convention: a locked robots.txt means keep out
        if resp.status_code >= 400:
            return True  # no robots.txt: nothing is disallowed
        rules = RobotFileParser()
        rules.parse(resp.text.splitlines())
        return rules


def parse_page(url: str, source: str) -> Page:
    text = _text(source)
    # Links are URL-encoded: a live site wrote tel:+1-479-555-0157%20, and the
    # "20" of the encoded space turned a good number into 13 digits.
    hrefs = re.findall(r"href=[\"']tel:([^\"']+)", source, re.I)
    # Only whole US numbers. Tulsa dentists' sites had a bare tel:+1 link
    # ("+1" went into the list as a phone) and a link with HTML pasted into
    # it ("1span data-sheets-root=1918-258-8658/span").
    tel = [normalize_phone(unquote(h).strip()) for h in hrefs]
    tel = [p for p in tel if us_digits(split_extension(p)[0])]
    seen = [normalize_phone("".join(m)) for m in _PHONE.findall(text)]
    mailto = [unquote(m).strip() for m in re.findall(r"href=[\"']mailto:([^\"'?]+)", source, re.I)]
    emails = [e.lower() for e in mailto + _EMAIL.findall(text) if not _JUNK_EMAIL.search(e)]
    return Page(url=url, html=source, text=text, phones=_unique(tel + seen), emails=_unique(emails))


def belongs_to(lead: Lead, page: Page, state_hint: str = "") -> bool:
    """Is this page the website of this lead?"""
    mine = phone_key(lead.phone)
    if mine and any(phone_key(p) == mine for p in page.phones):
        return True
    page_words = f" {name_key(page.text)} "
    name = name_key(lead.name)
    if not name or f" {name} " not in page_words:
        return False
    # The place must show up outside the name: "Springdale Family Dentistry"
    # names its own town, and so does its namesake in Springdale, Ohio.
    page_words = re.sub(rf"(?<= ){re.escape(name)}(?= )", "", page_words)
    if any(f" {name_key(h)} " in page_words for h in (lead.street, lead.city) if h):
        return True
    # The lead's own state when it has one: a search around Fort Smith, AR
    # also finds businesses across the line in Oklahoma.
    code = state_code(lead.state) or state_code(state_hint)
    if not code:
        return False
    full = next(state for state, c in US_STATES.items() if c == code)
    if f" {name_key(full)} " in page_words:
        return True
    # Pages write "Fort Smith, AR 72903" far more often than "Arkansas", but
    # the code counts only in that address shape: as a bare word, OK, IN, OR,
    # ME and HI turn up on nearly every page ("OK" on a cookie banner).
    return re.search(rf"(?:,\s*{code}|\b{code}\s+\d{{5}})\b", page.text) is not None


def contact_link(page: Page) -> str | None:
    host = urlparse(page.url).netloc
    for href, label in _LINK.findall(page.html):
        if re.search(r"contact", href + " " + _text(label), re.I):
            url = urljoin(page.url, href)
            if urlparse(url).netloc == host:
                return url
    return None


def enrich(leads: list[Lead], client: httpx.Client, state_hint: str = "") -> CheckSummary:
    reader = SiteReader(client)
    summary = CheckSummary()
    for lead in leads:
        page = None
        if lead.website:
            lead.web = "listed"
            summary.listed += 1
            page = reader.fetch(lead.website)
        else:
            for domain in candidate_domains(lead.name):
                got = reader.fetch(f"https://{domain}")
                if got and belongs_to(lead, got, state_hint):
                    page = got
                    lead.website = got.url.rstrip("/")
                    lead.web = "found"
                    summary.found += 1
                    break
            else:
                lead.web = "none found"
                summary.none_found += 1
        if page:
            _fill_contacts(lead, page, reader, summary)
    return summary


def _fill_contacts(lead: Lead, page: Page, reader: SiteReader, summary: CheckSummary) -> None:
    host = urlparse(page.url).netloc.lower().removeprefix("www.")

    def rank(email: str) -> int | None:
        return email_rank(email, host, lead.name)

    phones = list(page.phones)
    # A designer's address in the homepage footer must not stop the contact
    # page from being read, so only usable addresses count as found.
    emails = [e for e in page.emails if rank(e) is not None]
    if not emails and (link := contact_link(page)):
        if contact := reader.fetch(link):
            phones += contact.phones
            emails += [e for e in contact.emails if rank(e) is not None]
    emails.sort(key=rank)  # stable: page order within a rank
    added = []
    if not lead.phone and phones:
        lead.phone = phones[0]
        added.append("phone")
        summary.phones_added += 1
    if not lead.email and emails:
        lead.email = emails[0]
        added.append("email")
        summary.emails_added += 1
    lead.from_site = ",".join(added)


def email_rank(email: str, host: str, name: str = "") -> int | None:
    """How surely an address on a business's site is the business's own.

    0 on the site's domain. 1 on a sibling domain whose first five letters
    match the site's or the business name's (office@ridgeperio.com on
    ridgeimplantsandperio.com; frontdesk@mapleleafdental.com for Maple
    Leaf Dental on mytowndentist.com). 2 at a free provider, which
    small offices use a lot. None for any other company's domain: on a small
    business's site that is most often whoever built the site
    (team@webagency.com on a Rogers dentist's page), and a lead list that
    sends a sales call to the web designer is worse than one with a blank.
    """
    domain = email.rpartition("@")[2]
    if domain == host:
        return 0
    ours = [host, *candidate_domains(name)] if name else [host]
    if any(len(os.path.commonprefix([domain, d])) >= SIBLING_PREFIX for d in ours):
        return 1
    if domain in FREE_MAIL:
        return 2
    return None


def _text(source: str) -> str:
    source = re.sub(r"<(script|style|noscript)\b.*?</\1>", " ", source, flags=re.I | re.S)
    return " ".join(htmllib.unescape(re.sub(r"<[^>]+>", " ", source)).split())


def _root(url: str) -> str:
    parts = urlparse(url)
    return f"{parts.scheme}://{parts.netloc}"


def _unique(items: list[str]) -> list[str]:
    return list(dict.fromkeys(i for i in items if i))
