import httpx

from lead_finder.leads import Lead
from lead_finder.websites import (
    belongs_to,
    candidate_domains,
    contact_link,
    email_rank,
    enrich,
    parse_page,
)
from tests.conftest import html_page


def _lead(name, **kw):
    return Lead(f"osm:node/{abs(hash(name)) % 10_000}", name, "dentist", **kw)


def test_candidate_domains_drop_suffixes_and_try_both_ampersand_spellings():
    assert candidate_domains("Riverbend Dental") == ["riverbenddental.com"]
    assert candidate_domains("Polk's Bug Shop") == ["polksbugshop.com"]
    assert candidate_domains("A & E Auto Repair, LLC") == [
        "aeautorepair.com",
        "aandeautorepair.com",
    ]


def test_page_parsing_prefers_tel_and_mailto_links_and_drops_builder_junk():
    page = parse_page(
        "https://x.com",
        '<a href="tel:+14795550127">Call</a> or (479) 555-0100. '
        '<a href="mailto:office@x.com">Email</a> img@2x.png sentry@sentry.io '
        "<script>var phone='479-000-0000'</script>",
    )
    assert page.phones == ["+1 479-555-0127", "+1 479-555-0100"]
    assert page.emails == ["office@x.com"]


def test_placeholder_mailbox_is_junk_on_any_domain():
    # A Rogers dentist's contact form template, seen live.
    page = parse_page(
        "https://x.com", "Write to example@mail.com or your@site.net, or office@x.com"
    )
    assert page.emails == ["office@x.com"]


def test_email_rank_trusts_the_business_and_skips_other_companies():
    host = "ridgeimplantsandperio.com"
    assert email_rank("info@ridgeimplantsandperio.com", host) == 0
    assert email_rank("office@ridgeperio.com", host) == 1  # the practice's other domain
    assert email_rank("frontdesk@gmail.com", host) == 2
    assert email_rank("team@webagency.com", "smiles4youar.com", "Smiles4You") is None  # builder
    # The site is named for the town, the mailbox for the practice.
    bright = ("frontdesk@mapleleafdental.com", "mytowndentist.com")
    assert email_rank(*bright, "Maple Leaf Dental") == 1
    assert email_rank(*bright) is None
    assert email_rank("hi@parentdentalgroup.com", "myoaksmiles.com", "My Oak") is None


def test_site_with_only_a_designers_address_leaves_the_email_blank(fake_osm):
    fake_osm.sites.update(
        {
            "smiles4youar.com": {"/": html_page("Call 479-555-0162. Site by team@webagency.com")},
            "hilltopdental.com": {
                "/": html_page("hilltopdentistry@gmail.com | built by hello@pixelstudio.com")
            },
        }
    )
    agency = _lead("Smiles4You", website="https://smiles4youar.com")
    gmail = _lead("Hilltop", website="https://hilltopdental.com")
    enrich([agency, gmail], fake_osm)
    assert (agency.email, agency.from_site) == ("", "phone")
    assert gmail.email == "hilltopdentistry@gmail.com"


def test_designers_footer_address_does_not_stop_the_contact_page_read(fake_osm):
    fake_osm.sites.update(
        {
            "brookdental.com": {
                "/": html_page("<a href='/contact'>Contact</a> Site by team@webagency.com"),
                "/contact": html_page("<a href='mailto:office@brookdental.com'>Email us</a>"),
            }
        }
    )
    lead = _lead("Brook Dental", website="https://brookdental.com")
    enrich([lead], fake_osm)
    assert lead.email == "office@brookdental.com"


def test_url_encoded_tel_link_is_decoded_before_normalising():
    # Seen live on a Crawford County dentist's site.
    page = parse_page("https://x.com", '<a href="tel:+1-479-555-0157%20">Call</a>')
    assert page.phones == ["+1 479-555-0157"]


def test_same_phone_proves_the_site():
    page = parse_page("https://x.com", "Questions? Call 479.555.0127")
    assert belongs_to(_lead("Anything", phone="+1 479-555-0127"), page)


def test_same_name_in_another_state_is_not_our_business():
    page = parse_page("https://dentalcentral.com", "Dental Central - Phoenix, AZ 85001")
    assert not belongs_to(_lead("Dental Central"), page, state_hint="Arkansas")


def test_same_name_with_the_state_abbreviation_is_accepted():
    page = parse_page(
        "https://riverbenddental.com", "Riverbend Dental | 6600 Garden Ave, Fort Smith, AR 72903"
    )
    assert belongs_to(_lead("Riverbend Dental"), page, state_hint="Arkansas")


def test_contact_link_stays_on_the_same_site():
    page = parse_page(
        "https://x.com/",
        '<a href="https://facebook.com/x/contact">FB</a><a href="/contact-us">Contact</a>',
    )
    assert contact_link(page) == "https://x.com/contact-us"


def test_enrich_finds_reads_and_refuses(fake_osm):
    fake_osm.sites.update(
        {
            "riverbenddental.com": {
                "/": html_page("Riverbend Dental, Fort Smith, AR. <a href='/contact'>Contact</a>")
            },
            "dentalcentral.com": {"/": html_page("Dental Central of Phoenix, AZ")},
            "fortsmithsmiles.com": {
                "/": html_page(
                    "Fort Smith Smiles. Call (479) 555-0123. <a href='/contact-us'>Contact us</a>"
                ),
                "/contact-us": html_page("<a href='mailto:hello@fortsmithsmiles.com'>hello</a>"),
            },
            "blocked.com": {"/robots.txt": httpx.Response(200, text="User-agent: *\nDisallow: /")},
        }
    )
    belle = _lead("Riverbend Dental")
    central = _lead("Dental Central")
    smiles = _lead("Fort Smith Smiles", website="https://fortsmithsmiles.com")
    blocked = _lead("Blocked", website="https://blocked.com")
    ghost = _lead("Quinten Motors")

    summary = enrich([belle, central, smiles, blocked, ghost], fake_osm, state_hint="Arkansas")

    assert (belle.web, belle.website) == ("found", "https://riverbenddental.com")
    assert (central.web, central.website) == ("none found", "")  # someone else's Dental Central
    assert ghost.web == "none found"  # the domain does not resolve
    assert (smiles.web, smiles.phone, smiles.email) == (
        "listed",
        "+1 479-555-0123",
        "hello@fortsmithsmiles.com",
    )
    assert smiles.from_site == "phone,email"
    assert "blocked.com/" not in fake_osm.calls  # robots.txt said no; only robots was read
    assert (summary.listed, summary.found, summary.none_found) == (2, 1, 2)
    assert (summary.phones_added, summary.emails_added) == (1, 1)


def test_a_dead_site_is_asked_once(fake_osm):
    enrich([_lead("Quinten Motors")], fake_osm)
    assert [c for c in fake_osm.calls if c.startswith("quintenmotors.com")] == [
        "quintenmotors.com/robots.txt"
    ]
