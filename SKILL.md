---
name: emailcheck-diagnose
description: Diagnose a list of email addresses before using it - free local health check covering syntax validation, domain typo suggestions (gmial.com -> gmail.com), disposable/temporary domain detection, role account flags, free provider flags and MX record presence, with an optional deep layer (0-100 score, verdict, domain age, catch-all risk) via the EmailCheck API. Use when the user wants to clean, audit or sanity-check email addresses, a signup export, a mailing list, a CSV of contacts, or asks "are these emails valid / why did these bounce / which of these signups look fake".
---

# EmailCheck Diagnose

Give a batch of email addresses a proper health check before you send to
it, import it, or trust it. The free layer runs entirely locally (plus a
public DNS lookup for MX records) and needs **no API key**. An optional
deep layer adds the checks that cannot be done locally.

## When to use this skill

- The user has a list of email addresses (in chat, a file, a CSV export)
  and wants to know which ones are broken, risky or fake-looking.
- Before a campaign send, a CRM import, or a signup-quality audit.
- When the user asks why addresses bounced, or which signups look
  disposable or typo'd.

## Install

Copy this folder into your agent's skills directory:

```bash
git clone <this-repo-url> emailcheck-diagnose
cp -r emailcheck-diagnose ~/.claude/skills/        # personal, all projects
# or: cp -r emailcheck-diagnose .claude/skills/    # per project
```

The only runtime is Python 3.8+ (standard library only, zero dependencies).

## Run it

```bash
# Addresses as arguments
python3 scripts/check.py alice@example.com user@gmial.com temp@mailinator.com

# A list file: one address per line, blank lines and # comments are skipped
python3 scripts/check.py --file list.txt

# Fully offline (skip MX lookups)
python3 scripts/check.py --file list.txt --no-mx

# Also write a combined JSON report file
python3 scripts/check.py --file list.txt --report report.json
```

Output: one JSON object per address on **stdout**, a human-readable
summary on **stderr**.

## What the free layer checks

| Check | How |
|---|---|
| Syntax | Pragmatic RFC subset: one `@`, length limits, dot rules, label rules. Dirty input (paste residue, quotes, `mailto:`, duplicates, Unicode, overlong parts) is flagged, never crashes the run. |
| Domain typo | Damerau-Levenshtein against ~120 popular providers. `user@gmial.com` -> suggestion `user@gmail.com`. |
| Disposable domain | Built-in list of 400 known temporary-mail domains. |
| Role account | Local parts like `admin@`, `support@`, `noreply@`, `postmaster@`. |
| Free provider | Informational flag for consumer mailbox domains (Gmail, QQ, Outlook, ...). |
| MX records | DNS-over-HTTPS lookup. `found` / `none` / `unknown` - if the network is down the result degrades to `unknown` and the address is marked `warning`, never `invalid`. A null MX (RFC 7505) counts as `none`. |

Per-address `status`: `ok`, `warning` (disposable, likely typo, or MX
unknown) or `invalid` (bad syntax, or the domain publishes no MX).

## What the free layer does NOT do

Be straight with the user about this: the free check **cannot** tell you
whether a specific mailbox exists, whether a domain is catch-all, how old
the domain is, or give a deliverability risk score. It never pretends to.
Those are exactly the deep layer's job.

## Deep layer (optional, needs an API key)

With a key, every format-valid address is also sent to the **EmailCheck
API** (batch endpoint, up to 100 addresses per call) and each result
gains a `deep` object:

- `score` - 0-100 deliverability-risk score
- `verdict` - `valid` / `risky` / `invalid`
- `domain_age_days` - from the domain's real RDAP registration record
  (`null` when there is no record - never estimated)
- `catch_all_risk` - `possible` / `low` / `unknown` risk signal
- `checks` - the API's own syntax / domain / MX / disposable / role /
  free-provider evidence

Enable it:

```bash
export EMAILCHECK_RAPIDAPI_KEY=your_key_here
python3 scripts/check.py --file list.txt
# or: python3 scripts/check.py --api-key your_key_here --file list.txt
```

If the API is unreachable, each affected address gets `deep.error` and
the free results still stand - the run never fails because of the deep
layer.

### Get a key

Subscribe on RapidAPI (free BASIC tier: 100 calls/month - one batch call
validates up to 100 addresses, so the free tier covers a 10,000-address
list in 100 calls):

https://rapidapi.com/binbin7418/api/emailcheck-email-validation-api?utm_source=github&utm_medium=referral&utm_campaign=20261205-emailcheck-skill

Plans: BASIC $0 - 100 calls/month · PRO $9/month - 10,000 calls ·
ULTRA $29/month - 50,000 calls.

## Reading the report for the user

Lead with the summary counts, then the "Needs attention" list grouped
by problem: syntax-broken (fix or drop), likely typos (offer the
suggestion - these are usually real people who mistyped), disposable
(drop for signup quality), no-MX (will hard-bounce). Mention explicitly
which conclusions are free-layer (local evidence) and which need the
deep layer, and offer the deep run when the user needs per-mailbox
confidence.
