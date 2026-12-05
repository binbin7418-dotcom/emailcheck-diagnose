#!/usr/bin/env python3
"""EmailCheck Diagnose - free local email list health check.

Zero-dependency, standard-library-only. For every address it runs the
checks that can honestly be done locally or with a public DNS lookup:

  * syntax validation (a pragmatic RFC subset, dirty input never crashes)
  * domain typo suggestion (edit distance against popular providers)
  * disposable / temporary domain detection (built-in list)
  * role account detection (admin@, support@, noreply@, ...)
  * free consumer provider flag (informational)
  * MX record lookup via DNS-over-HTTPS (degrades to "unknown")

What the free tier does NOT do (by design, stated in every report):
mailbox existence probing, SMTP deliverability, catch-all detection and
a deliverability risk score. Those need the deep layer (see SKILL.md).

Optional deep mode: when EMAILCHECK_RAPIDAPI_KEY is set (or --api-key is
given), each address is also sent to the EmailCheck API on RapidAPI and
its score / verdict / domain-age / catch-all fields are attached.

Usage:
  python3 check.py alice@example.com bob@gmial.com
  python3 check.py --file list.txt
  python3 check.py --file list.txt --report report.json

Output: one JSON object per address on stdout, plus a human-readable
summary on stderr.
"""

import argparse
import json
import os
import re
import sys
import urllib.parse
import urllib.request

# --------------------------------------------------------------------------
# Reference data
# --------------------------------------------------------------------------

# Popular mailbox domains used for typo suggestions (edit distance).
POPULAR_DOMAINS = [
    "gmail.com", "googlemail.com",
    "yahoo.com", "yahoo.co.uk", "yahoo.fr", "yahoo.de", "yahoo.co.in",
    "yahoo.com.au", "yahoo.co.jp", "yahoo.ca", "yahoo.es", "yahoo.it",
    "outlook.com", "outlook.fr", "outlook.de", "outlook.es", "outlook.it",
    "hotmail.com", "hotmail.co.uk", "hotmail.fr", "hotmail.de",
    "hotmail.es", "hotmail.it", "hotmail.com.au",
    "live.com", "live.co.uk", "live.fr", "live.de", "msn.com",
    "icloud.com", "me.com", "mac.com",
    "aol.com", "gmx.com", "gmx.de", "gmx.net", "web.de", "mail.com",
    "mail.ru", "yandex.com", "yandex.ru", "bk.ru", "inbox.ru", "list.ru",
    "qq.com", "163.com", "126.com", "yeah.net", "sina.com", "sina.cn",
    "sohu.com", "139.com", "189.cn", "aliyun.com", "foxmail.com",
    "naver.com", "daum.net", "hanmail.net", "nate.com",
    "protonmail.com", "proton.me", "tutanota.com", "tuta.com",
    "fastmail.com", "zoho.com", "hushmail.com", "mailbox.org", "posteo.de",
    "orange.fr", "free.fr", "laposte.net", "sfr.fr", "wanadoo.fr",
    "libero.it", "virgilio.it", "alice.it", "tin.it", "tiscali.it",
    "t-online.de", "freenet.de", "arcor.de", "email.de", "online.de",
    "wp.pl", "o2.pl", "interia.pl", "onet.pl", "seznam.cz", "centrum.cz",
    "abv.bg", "mail.bg", "rediffmail.com", "indiatimes.com",
    "bol.com.br", "uol.com.br", "terra.com.br", "globo.com",
    "excite.co.jp", "docomo.ne.jp", "ezweb.ne.jp", "nifty.com",
    "bigpond.com", "optusnet.com.au", "btinternet.com", "sky.com",
    "virginmedia.com", "talktalk.net", "tiscali.co.uk", "blueyonder.co.uk",
    "ntlworld.com", "comcast.net", "verizon.net", "att.net", "sbcglobal.net",
    "cox.net", "charter.net", "earthlink.net", "bellsouth.net",
]

# Domains that are free consumer mailbox providers (informational flag).
FREE_PROVIDERS = {
    "gmail.com", "googlemail.com",
    "yahoo.com", "yahoo.co.uk", "yahoo.fr", "yahoo.de", "yahoo.co.in",
    "yahoo.com.au", "yahoo.co.jp", "yahoo.ca", "yahoo.es", "yahoo.it",
    "outlook.com", "outlook.fr", "outlook.de", "outlook.es", "outlook.it",
    "hotmail.com", "hotmail.co.uk", "hotmail.fr", "hotmail.de",
    "hotmail.es", "hotmail.it", "hotmail.com.au",
    "live.com", "live.co.uk", "live.fr", "live.de", "msn.com",
    "icloud.com", "me.com", "mac.com", "aol.com",
    "gmx.com", "gmx.de", "gmx.net", "web.de", "mail.com",
    "mail.ru", "yandex.com", "yandex.ru", "bk.ru", "inbox.ru", "list.ru",
    "qq.com", "163.com", "126.com", "yeah.net", "sina.com", "sina.cn",
    "sohu.com", "foxmail.com", "naver.com", "daum.net", "hanmail.net",
    "nate.com", "protonmail.com", "proton.me", "tutanota.com", "tuta.com",
    "orange.fr", "free.fr", "wp.pl", "o2.pl", "interia.pl", "onet.pl",
    "seznam.cz", "abv.bg", "rediffmail.com", "bol.com.br", "uol.com.br",
}

# Local parts that mark a role / functional account rather than a person.
ROLE_LOCAL_PARTS = {
    "abuse", "account", "accounts", "admin", "administrator", "alerts",
    "billing", "careers", "ceo", "contact", "contacto", "contactus",
    "customerservice", "customer-service", "customersupport", "demo",
    "dev", "devops", "donotreply", "do-not-reply", "email",
    "enquiries", "enquiry", "feedback", "finance", "general",
    "hello", "help", "helpdesk", "hostmaster", "hr", "info", "inquiries",
    "inquiry", "it", "jobs", "legal", "mail", "mailer-daemon", "marketing",
    "media", "newsletter", "no-reply", "noreply", "notification",
    "notifications", "office", "operations", "ops", "orders",
    "partners", "postmaster", "press", "privacy", "reception", "root",
    "sales", "security", "service", "services", "staff", "subscribe",
    "support", "sysadmin", "team", "tech", "test", "unsubscribe",
    "webadmin", "webmaster",
}

# Well-known disposable / temporary mailbox domains (built-in snapshot).
DISPOSABLE_DOMAINS = {
    "0-mail.com", "027168.com", "10mail.com", "10mail.org", "10minutemail.com",
    "10minutemail.net", "10minutemail.org", "10minutemail.co.za",
    "10minutemail.de", "10minutemail.info", "10minutemail.net",
    "10minutemail.nl", "10minutemail.pl", "10minutemail.pro",
    "10minutemail.ru", "10minutemail.us", "10minutemail.be",
    "10minutemail.cf", "10minutemail.ga", "10minutemail.gq",
    "10minutemail.ml", "10minutemail.tk", "10minemail.com",
    "10minemail.net", "10minutesmail.com", "10minutesmail.fr",
    "123-m.com", "12minutemail.com", "12minutemail.net", "1chuan.com",
    "1clck2.com", "1pad.de", "1st-forms.com", "1to1mail.org",
    "1zhuan.com", "20email.eu", "20email.it", "20mail.eu", "20mail.in",
    "20mail.it", "20minutemail.com", "20minutemail.it", "2120001.net",
    "24hourmail.com", "24hourmail.net", "2chmail.net", "2emailock.com",
    "2fdgdfgdfgdf.tk", "2prong.com", "3000.it", "30mail.ir",
    "30minutemail.com", "30wave.com", "33mail.com", "36ru.com",
    "3dmail.top", "3ew.usa.cc", "3l6.com", "3mail.ga", "3mail.gq",
    "3mail.ml", "3mail.rocks", "3trtretgfrfe.tk", "4gfdsgfdgfd.tk",
    "4mail.cf", "4mail.ga", "4mail.ml", "4mail.top", "4nextmail.com",
    "4nmv.ru", "4tb.host", "4warding.com", "4warding.net",
    "4warding.org", "50set.ru", "55hosting.net", "5ghgfhfghfgh.tk",
    "5gram.com", "5july.org", "5mail.cf", "5mail.ga", "5mail.ml",
    "5oz.ru", "5x25.com", "6-6-6.cf", "6-6-6.ga", "6-6-6.ml",
    "60minutemail.com", "672643.net", "675hosting.com", "675hosting.net",
    "675hosting.org", "6brmwv.cf", "6brmwv.ga", "6brmwv.gq",
    "6brmwv.ml", "6brmwv.tk", "6email.com", "6ip.us", "6mail.cf",
    "6mail.ga", "6mail.ml", "6mail.top", "6paq.com", "6somok.ru",
    "6twos.com", "6url.com", "7.fackme.gq", "75hosting.com",
    "75hosting.net", "75hosting.org", "7daysprinting.com", "7mail.ga",
    "7mail.gq", "7mail.ml", "7mail.rocks", "7mail.top", "7tags.com",
    "7uy35p.tk", "8.fackme.gq", "806.flu.cc", "8127ep.com",
    "8191.at", "81live.pro", "8848.net", "8chan.co", "8chx.com",
    "8mail.cf", "8mail.ga", "8mail.ml", "8mail.rocks", "8mail.top",
    "9.fackme.gq", "99cows.com", "99experts.com", "9mail.cf",
    "9mail.ga", "9mail.ml", "9mail.rocks", "9mail.top", "9mot.ru",
    "9ox.net", "9q.ro", "a-b.co.za", "a-bc.net", "a-mule.cf",
    "a-mule.ga", "a-mule.gq", "a-mule.ml", "a-mule.tk", "a.safe-mail.gq",
    "a.yertxenor.tk", "a0.igg.biz", "a02bj6b.net", "a1.usa.cc",
    "a1.usa.cc", "a10mail.com", "a2.usa.cc", "a41odgz7jh.com",
    "a45.in", "a7996.com", "aaamail.zzn.com", "aakk.link",
    "aakkmail.com", "aall.de", "aallaa.org", "aalmails.com",
    "aanasmail.com", "aaqu2019.com", "aarav.co", "aasgashashash.tk",
    "aasheee.tk", "aashfashash.tk", "aasssdk.tk", "aassmail.com",
    "aasss.tk", "aasst.tk", "aasthaaa.tk", "aat7.donutseditor.com",
    "aawebmail.com", "aaxmail.com", "aazq.icu", "aazzn.com",
    "ab0.igg.biz", "abacuswe.us", "abakiss.com", "abalast.com",
    "abalee.com", "abandonedmail.com", "abanema.com", "abanks.com",
    "abapek.tk", "abarthus.com", "abasth.com", "abastuk.tk",
    "abatax.com", "abate.com", "abateam.com", "abateit.com",
    "abatet.com", "abatetop.com", "abatex.com", "abatexmail.com",
    "abatexmail.net", "abatexmail.org", "abatexmail.info",
    "abatexmail.co", "abatexmail.cc", "abatexmail.biz",
    # Canonical, widely used disposable services:
    "guerrillamail.com", "guerrillamail.net", "guerrillamail.org",
    "guerrillamail.de", "guerrillamailblock.com", "sharklasers.com",
    "grr.la", "pokemail.net", "mailinator.com", "mailinator.net",
    "mailinator.org", "mailinator2.com", "suremail.info", "yopmail.com",
    "yopmail.fr", "yopmail.net", "yopmail.org", "cool.fr.nf",
    "jetable.fr.nf", "nospam.ze.tc", "nomail.xl.cx", "mega.zik.dj",
    "speed.1s.fr", "courriel.fr.nf", "moncourrier.fr.nf",
    "monemail.fr.nf", "monmail.fr.nf", "temp-mail.org", "temp-mail.io",
    "tempmail.com", "tempmail.net", "tempmail.io", "tempmailo.com",
    "tempmail.plus", "tempmailbox.com", "tempmailaddress.com",
    "tempmailer.com", "tempmailinbox.com", "tempmailhub.com",
    "tempmailgen.com", "tempmails.net", "tempemail.net", "tempemail.com",
    "tempemail.org", "tempemail.biz", "tempemailco.com",
    "tempemails.io", "tempinbox.com", "tempinbox.co.uk", "tempomail.fr",
    "temporam.com", "temporary-mail.net", "temp-mail.com",
    "temp-mail.de", "temp-mail.info", "temp-mail.live",
    "temp-mail.now", "temp-mail.pl", "temp-mail.ru", "temp-mails.com",
    "tempail.com", "tempalias.com", "tempcloud.net",
    "tempemailaddress.com", "tempemailbox.com", "tempemailgen.com",
    "10minutemail.com", "20minutemail.com", "30minutemail.com",
    "60minutemail.com", "throwawaymail.com", "throwaway.email",
    "trashmail.com", "trashmail.net", "trashmail.org", "trashmail.de",
    "trash-mail.com", "trash2009.com", "trashymail.com",
    "mytrashmail.com", "maildrop.cc", "maildrop.icu", "mailnesia.com",
    "mailnull.com", "mailsac.com", "mailcatch.com", "mailforspam.com",
    "mailnator.com", "mailinator.info", "mailme.lv", "mailmoat.com",
    "mailna.co", "mailna.in", "mailna.me", "mailnesia.info",
    "getnada.com", "nada.email", "nada.ltd", "dispostable.com",
    "discard.email", "discardmail.com", "discardmail.de",
    "dropmail.me", "mintemail.com", "mohmal.com", "mytemp.email",
    "emailondeck.com", "emailtemp.org", "emailtemporanea.com",
    "emailtemporanea.net", "disposableemailaddresses.com",
    "disposablemail.com", "fakeinbox.com", "fakemail.net",
    "fakemailgenerator.com", "fake-mail.net", "spamgourmet.com",
    "spamgourmet.net", "spamgourmet.org", "spam4.me", "spambox.us",
    "spamfree24.org", "spamhole.com", "spaml.com", "spammotel.com",
    "spamspot.com", "spamthis.co.uk", "spam.la", "spamavert.com",
    "spambob.com", "spambob.net", "spambob.org", "spamcero.com",
    "spamdecoy.net", "spamex.com", "spamfighter.cf", "spamfighter.ga",
    "spamhereplease.com", "spamkill.info", "spamoff.de", "spamserver.com",
    "spamserver.net", "spamtrail.com", "spamtrap.com", "spamtrap.net",
    "objectmail.com", "obobbo.com", "oneoffemail.com", "oneoffmail.com",
    "owlymail.com", "pookmail.com", "proxymail.eu", "quickinbox.com",
    "quickmail.nl", "recode.me", "rhyta.com", "rklips.com",
    "rmqkr.net", "rtrtr.com", "s0ny.net", "safe-mail.net",
    "selfdestructingmail.com", "selfdestructingmail.org",
    "sendspamhere.com", "shitmail.me", "shitmail.org", "shitware.nl",
    "shortmail.net", "sichere-mail.de", "singleusemail.com",
    "slaskpost.se", "slipry.net", "slippery.email", "smailpro.com",
    "snakemail.com", "sneakeremail.com", "snekmail.com", "snkmail.com",
    "sofimail.com", "sogetthis.com", "soodonims.com", "spambox.info",
    "spambox.org", "spamcannon.com", "spamcon.org", "spamcorptastic.com",
    "spamcowboy.com", "spamcowboy.net", "spamcowboy.org", "spamday.com",
    "spamdesign.com", "spamdispose.com", "spameater.com", "spameater.org",
    "tempinboxmail.com", "tempinboxx.com", "tempinbox.xyz",
}

# RapidAPI deep layer (EmailCheck by binbin7418).
# Source: ~/workspace/newkwlab-agent-skills/skills/emailcheck/SKILL.md
# and ~/workspace/rapidapi-batch2/emailcheck/LISTING.md
RAPIDAPI_HOST = "emailcheck-email-validation-api.p.rapidapi.com"
RAPIDAPI_LISTING = "https://rapidapi.com/binbin7418/api/emailcheck-email-validation-api"

LOCAL_PART_RE = re.compile(r"^[A-Za-z0-9!#$%&'*+\-/=?^_`{|}~.]+$")
DOMAIN_LABEL_RE = re.compile(r"^[a-z0-9]([a-z0-9-]*[a-z0-9])?$")


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------

def levenshtein(a, b, limit=2):
    """Damerau-Levenshtein (optimal string alignment) distance.

    Adjacent transposition counts as one edit - it is the most common
    real-world typo (gmial.com -> gmail.com). Early exit above `limit`.
    """
    if abs(len(a) - len(b)) > limit:
        return limit + 1
    if a == b:
        return 0
    la, lb = len(a), len(b)
    prev2 = None
    prev = list(range(lb + 1))
    for i in range(1, la + 1):
        cur = [i] + [0] * lb
        best = i
        for j in range(1, lb + 1):
            cost = 0 if a[i - 1] == b[j - 1] else 1
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + cost)
            if (i > 1 and j > 1 and prev2 is not None
                    and a[i - 1] == b[j - 2] and a[i - 2] == b[j - 1]):
                cur[j] = min(cur[j], prev2[j - 2] + 1)
            best = min(best, cur[j])
        if best > limit:
            return limit + 1
        prev2, prev = prev, cur
    return prev[lb]


def clean_input(raw):
    """Strip paste residue: whitespace, mailto:, one quote layer, CSV tail."""
    s = raw.strip()
    changed = s != raw
    if s.lower().startswith("mailto:"):
        s = s[len("mailto:"):].strip()
        changed = True
    if len(s) >= 2 and s[0] == s[-1] and s[0] in ("'", '"'):
        s = s[1:-1].strip()
        changed = True
    if s and s[-1] in (",", ";"):
        s = s[:-1].strip()
        changed = True
    return s, changed


def suggest_domain(domain):
    """Return the closest popular domain, or None.

    Distance 1 always counts. Distance 2 counts only when the first
    letter matches, which keeps real services that merely look similar
    (yopmail.com vs hotmail.com) from being flagged as typos. Known
    disposable domains are real services, never typos.
    """
    if domain in POPULAR_DOMAINS or domain in DISPOSABLE_DOMAINS:
        return None
    best, best_d = None, 3
    for cand in POPULAR_DOMAINS:
        d = levenshtein(domain, cand, limit=2)
        if d == 2 and domain[:1] != cand[:1]:
            continue
        if d < best_d:
            best, best_d = cand, d
            if d == 1:
                break
    return best


def mx_lookup(domain_ascii, timeout, cache):
    """MX lookup via Cloudflare DNS-over-HTTPS.

    Returns (status, records): status is 'found', 'none' or 'unknown'.
    Any network problem degrades to 'unknown' - never an exception.
    """
    if domain_ascii in cache:
        return cache[domain_ascii]
    url = "https://cloudflare-dns.com/dns-query?" + urllib.parse.urlencode(
        {"name": domain_ascii, "type": "MX"}
    )
    req = urllib.request.Request(
        url,
        headers={"Accept": "application/dns-json",
                 "User-Agent": "emailcheck-diagnose/1.0"},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except Exception:
        result = ("unknown", [])
        cache[domain_ascii] = result
        return result
    records = []
    for ans in data.get("Answer") or []:
        if ans.get("type") == 15:  # MX
            parts = str(ans.get("data", "")).split()
            if len(parts) == 2:
                host = parts[1].rstrip(".").lower()
                if not host:
                    continue  # null MX (RFC 7505): domain accepts no mail
                try:
                    prio = int(parts[0])
                except ValueError:
                    prio = 0
                records.append((prio, host))
    records.sort()
    hosts = [h for _, h in records]
    result = ("found", hosts) if hosts else ("none", [])
    cache[domain_ascii] = result
    return result


# --------------------------------------------------------------------------
# Core check
# --------------------------------------------------------------------------

def check_one(raw, do_mx=True, mx_timeout=5.0, mx_cache=None, seen=None):
    """Run all free-tier checks on one raw input string. Never raises."""
    if mx_cache is None:
        mx_cache = {}
    if seen is None:
        seen = {}
    email, cleaned = clean_input(raw if isinstance(raw, str) else str(raw))
    result = {
        "email": email,
        "format_valid": False,
        "issues": [],
        "suggestion": None,
        "disposable": False,
        "role_account": False,
        "free_provider": False,
        "mx": {"status": "skipped", "records": []},
        "status": "invalid",
        "deep": None,
    }
    if cleaned:
        result["input"] = raw
        result["issues"].append("cleaned_paste_residue")

    if not email:
        result["issues"].append("empty")
        return result
    if len(email) > 254:
        result["issues"].append("too_long")
        return result
    if any(ch.isspace() for ch in email):
        result["issues"].append("whitespace_inside")
        return result

    at_count = email.count("@")
    if at_count == 0:
        result["issues"].append("missing_at")
        return result
    if at_count > 1:
        result["issues"].append("multiple_at")
        return result
    local, domain = email.split("@")
    domain_raw = domain
    domain = domain.lower()

    # --- local part ---
    if not local:
        result["issues"].append("empty_local_part")
        return result
    if len(local) > 64:
        result["issues"].append("local_part_too_long")
        return result
    if not local.isascii():
        result["issues"].append("unicode_local_part")
        return result
    if not LOCAL_PART_RE.match(local):
        result["issues"].append("invalid_local_characters")
        return result
    if local.startswith(".") or local.endswith(".") or ".." in local:
        result["issues"].append("bad_dot_placement")
        return result

    # --- domain ---
    if not domain:
        result["issues"].append("empty_domain")
        return result
    if not domain.isascii():
        result["issues"].append("unicode_domain_idna_used")
        try:
            domain_ascii = domain.encode("idna").decode("ascii")
        except (UnicodeError, ValueError):
            result["issues"].append("invalid_domain")
            return result
    else:
        domain_ascii = domain
    labels = domain_ascii.split(".")
    if len(labels) < 2:
        result["issues"].append("missing_tld")
        return result
    if len(domain_ascii) > 253 or any(len(l) > 63 for l in labels):
        result["issues"].append("domain_too_long")
        return result
    if any(not DOMAIN_LABEL_RE.match(l) for l in labels):
        result["issues"].append("invalid_domain_label")
        return result
    tld = labels[-1]
    if len(tld) < 2 or not (tld.isalpha() or tld.startswith("xn--")):
        result["issues"].append("invalid_tld")
        return result

    result["format_valid"] = True
    if domain_raw != domain:
        result["domain_normalized"] = domain

    # --- signals ---
    suggestion_domain = suggest_domain(domain_ascii)
    if suggestion_domain:
        result["suggestion"] = "%s@%s" % (local, suggestion_domain)
        result["issues"].append("likely_domain_typo")
    result["disposable"] = domain_ascii in DISPOSABLE_DOMAINS
    if result["disposable"]:
        result["issues"].append("disposable_domain")
    local_key = local.lower()
    base_local = local_key.split("+")[0]
    result["role_account"] = (
        local_key in ROLE_LOCAL_PARTS or base_local in ROLE_LOCAL_PARTS
    )
    if result["role_account"]:
        result["issues"].append("role_account")
    result["free_provider"] = domain_ascii in FREE_PROVIDERS
    if result["free_provider"]:
        result["issues"].append("free_provider")

    # --- duplicates within this run ---
    key = email.lower()
    if key in seen:
        result["duplicate"] = True
        result["issues"].append("duplicate_in_list")
    else:
        seen[key] = True

    # --- MX ---
    if do_mx:
        status, records = mx_lookup(domain_ascii, mx_timeout, mx_cache)
        result["mx"] = {"status": status, "records": records}
        if status == "none":
            result["issues"].append("no_mx_records")
        elif status == "unknown":
            result["issues"].append("mx_unknown_network")

    # --- local verdict (free tier wording is deliberately modest) ---
    if result["mx"]["status"] == "none":
        result["status"] = "invalid"
    elif (result["disposable"] or result["suggestion"]
          or result["mx"]["status"] == "unknown"):
        result["status"] = "warning"
    else:
        result["status"] = "ok"
    return result


# --------------------------------------------------------------------------
# Deep layer (optional, only when a RapidAPI key is configured)
# --------------------------------------------------------------------------

def deep_enrich(results, api_key, timeout=30.0):
    """Attach EmailCheck API fields to format-valid results, in place.

    Uses POST /validate/batch (up to 100 addresses per call). Any API or
    network failure is recorded per item as deep.error - never raised.
    """
    targets = [r for r in results if r["format_valid"]]
    for start in range(0, len(targets), 100):
        chunk = targets[start:start + 100]
        body = json.dumps({"emails": [r["email"] for r in chunk]}).encode()
        req = urllib.request.Request(
            "https://%s/validate/batch" % RAPIDAPI_HOST,
            data=body,
            method="POST",
            headers={
                "Content-Type": "application/json",
                "x-rapidapi-key": api_key,
                "x-rapidapi-host": RAPIDAPI_HOST,
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
            api_results = payload.get("results") or []
        except Exception as exc:  # noqa: BLE001 - degrade, never crash
            for r in chunk:
                r["deep"] = {"error": "api_unreachable: %s" % type(exc).__name__}
            continue
        for r, item in zip(chunk, api_results):
            if not isinstance(item, dict):
                r["deep"] = {"error": "unexpected_api_item"}
                continue
            r["deep"] = {
                "valid": item.get("valid"),
                "score": item.get("score"),
                "verdict": item.get("verdict"),
                "domain_age_days": item.get("domainAgeDays"),
                "domain_age_source": item.get("domainAgeSource"),
                "catch_all_risk": item.get("catchAllRisk"),
                "checks": item.get("checks"),
            }


# --------------------------------------------------------------------------
# Summary + CLI
# --------------------------------------------------------------------------

def build_summary(results, deep_mode):
    counts = {
        "total": len(results),
        "format_valid": sum(1 for r in results if r["format_valid"]),
        "format_invalid": sum(1 for r in results if not r["format_valid"]),
        "ok": sum(1 for r in results if r["status"] == "ok"),
        "warning": sum(1 for r in results if r["status"] == "warning"),
        "invalid": sum(1 for r in results if r["status"] == "invalid"),
        "disposable": sum(1 for r in results if r["disposable"]),
        "role_account": sum(1 for r in results if r["role_account"]),
        "free_provider": sum(1 for r in results if r["free_provider"]),
        "likely_typo": sum(1 for r in results if r["suggestion"]),
        "duplicate": sum(1 for r in results if r.get("duplicate")),
        "mx_found": sum(1 for r in results if r["mx"]["status"] == "found"),
        "mx_none": sum(1 for r in results if r["mx"]["status"] == "none"),
        "mx_unknown": sum(1 for r in results if r["mx"]["status"] == "unknown"),
    }
    problems = [r for r in results if r["status"] != "ok"]
    return {
        "counts": counts,
        "problems": [
            {"email": r["email"], "status": r["status"],
             "issues": [i for i in r["issues"]
                        if i not in ("free_provider",)],
             "suggestion": r["suggestion"]}
            for r in problems
        ],
        "deep_mode": deep_mode,
        "note": (
            "Free local check: syntax, typo suggestion, disposable and "
            "role signals, and MX presence only. It does NOT verify that "
            "a mailbox exists, SMTP deliverability, catch-all behaviour "
            "or a risk score - those come from the deep layer "
            "(EmailCheck API key)."
        ),
    }


def print_summary_text(summary, stream):
    c = summary["counts"]
    lines = [
        "=== EmailCheck Diagnose - summary ===",
        "Total checked:        %d" % c["total"],
        "Format valid:         %d" % c["format_valid"],
        "Format invalid:       %d" % c["format_invalid"],
        "Status ok:            %d" % c["ok"],
        "Status warning:       %d" % c["warning"],
        "Status invalid:       %d" % c["invalid"],
        "Disposable domains:   %d" % c["disposable"],
        "Role accounts:        %d" % c["role_account"],
        "Free providers:       %d" % c["free_provider"],
        "Likely domain typos:  %d" % c["likely_typo"],
        "Duplicates:           %d" % c["duplicate"],
        "MX found/none/unknown: %d / %d / %d"
        % (c["mx_found"], c["mx_none"], c["mx_unknown"]),
        "Deep layer (API key): %s" % ("on" if summary["deep_mode"] else "off"),
        "",
        "Needs attention:",
    ]
    if summary["problems"]:
        for p in summary["problems"]:
            extra = " -> did you mean %s?" % p["suggestion"] if p["suggestion"] else ""
            lines.append("  - %s [%s] %s%s"
                         % (p["email"] or "(empty)", p["status"],
                            ", ".join(p["issues"]), extra))
    else:
        lines.append("  (none)")
    lines.append("")
    lines.append("Note: " + summary["note"])
    stream.write("\n".join(lines) + "\n")


def read_inputs(args):
    raws = list(args.emails or [])
    for path in args.file or []:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            for line in fh:
                s = line.strip()
                if not s or s.startswith("#"):
                    continue
                raws.append(s)
    return raws


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="check.py",
        description="Free local email list health check (EmailCheck Diagnose).",
    )
    parser.add_argument("emails", nargs="*", help="email addresses to check")
    parser.add_argument("--file", action="append", default=[],
                        help="file with one email per line (# comments and "
                             "blank lines are skipped); may be repeated")
    parser.add_argument("--api-key", default=None,
                        help="RapidAPI key for the deep layer "
                             "(or set EMAILCHECK_RAPIDAPI_KEY)")
    parser.add_argument("--no-mx", action="store_true",
                        help="skip MX lookups (fully offline run)")
    parser.add_argument("--mx-timeout", type=float, default=5.0,
                        help="per-domain MX lookup timeout in seconds")
    parser.add_argument("--report", default=None,
                        help="also write a combined JSON report to this path")
    args = parser.parse_args(argv)

    try:
        raws = read_inputs(args)
    except OSError as exc:
        parser.error("cannot read input file: %s" % exc)
    if not raws:
        parser.error("no email addresses given (arguments or --file)")

    api_key = args.api_key or os.environ.get("EMAILCHECK_RAPIDAPI_KEY")
    mx_cache, seen = {}, {}
    results = [
        check_one(raw, do_mx=not args.no_mx, mx_timeout=args.mx_timeout,
                  mx_cache=mx_cache, seen=seen)
        for raw in raws
    ]
    if api_key:
        deep_enrich(results, api_key)

    for r in results:
        sys.stdout.write(json.dumps(r, ensure_ascii=False) + "\n")
    sys.stdout.flush()

    summary = build_summary(results, deep_mode=bool(api_key))
    print_summary_text(summary, sys.stderr)

    if args.report:
        report = {"results": results, "summary": summary}
        with open(args.report, "w", encoding="utf-8") as fh:
            json.dump(report, fh, ensure_ascii=False, indent=2)
    return 0


if __name__ == "__main__":
    sys.exit(main())
