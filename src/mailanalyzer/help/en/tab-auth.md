---
title: The Authentication tab
section: analysis
order: 30
keywords: [authentication, DKIM, SPF, DMARC, ARC, BIMI, provider, own check, pass, fail, softfail, alignment, policy, signature, key, DNS]
summary: >-
  Is the sender genuine? Your provider's check next to the app's own verification, plus every DKIM
  signature, SPF, DMARC, ARC and BIMI in detail.
---

This tab answers one question: **does the message really come from the domain in the sender
address?** What each method does is explained in [SPF](spf), [DKIM](dkim), [DMARC](dmarc),
[ARC](arc) and [BIMI](bimi).

At the top are **Re-check now** (see [Re-checking](analysis-overview#neu-pruefen)) and the time of the
last check.

## Comparison {#vergleich}

The first table puts two results side by side for DKIM, SPF, DMARC and ARC.

[[shot:tab-auth-compare|The comparison table: provider and own check, one row marked “different”]]

### “Provider” column {#provider}

The result your mail provider wrote into the message on arrival. In brackets you see which server
wrote it. If it says “not in trust boundary”, the line can't be shown to come from your provider –
then it doesn't count. A dash means the provider noted nothing for this method.

The advantage of this column: your provider saw the connection itself, at the time of delivery.

### “App's own check” column {#eigene-pruefung}

The app's own result, using the DNS records at the time of the check, with a short explanation;
the column heading says when DKIM was checked. The advantage: you see
every detail and can follow it. The drawback: for old messages the sender's key may have changed by
now (see [late checks](analysis-overview#nachtraeglich)).

“different” marks rows where the two disagree. That's common for old messages and after
forwarding – and for a fresh message it's a reason to look more closely.

## The results {#ergebnisse}

| Result | Meaning |
|---|---|
| [[pill:pass]] | passed |
| [[pill:fail]] | failed |
| [[pill:softfail]] | SPF: “probably not allowed” – a weak rejection |
| [[pill:neutral]] | no statement, e.g. because only headers are available |
| [[pill:none]] | not present – no signature, no record |
| [[pill:temperror]] | temporary error, usually DNS – re-check later |
| [[pill:permerror]] | permanent error, such as a broken record at the sender |

## DKIM {#dkim}

One card per signature: result, signing domain (`d=`), selector (`s=`) and algorithm. Below that,
where relevant:

- the **reason** for the result,
- **body hash mismatch** – the content was changed after signing, for example by a footer,
  rewritten links or a mailing list,
- **signed headers** – which header lines the seal protects; “From is not signed!” is a serious
  warning sign,
- **over-signed** – header lines that can't be added afterwards,
- **present, not signed** – header lines someone could have changed,
- `l=` – the signature covers only part of the text; something else may have been appended,
- **key** – key size (RSA under 2048 bits counts as weak), “revoked”, when it was fetched, and the
  DNS record to expand.

If the own check ran more than 30 days after delivery, “Checked afterwards” with its age appears
at the top.

## SPF {#spf}

- the **result** and explanation,
- **connecting IP** – which server delivered the message and how the app determined it,
- **rDNS** – the name for that IP and whether it matches both ways (FCrDNS),
- **MAIL FROM** and **HELO** – the details from delivery,
- the **checked domain** and the **SPF record**.

At the bottom you see which trust boundary applied (see
[How the analysis works](analysis-overview#provider-vs-eigene)).

## DMARC {#dmarc}

- the **result** and the **From domain** with its organisational domain,
- **record** and **policy** – what the sender asks for in case of failure and what of that is
  applied ([policy](dmarc#policy)),
- **alignment** – how strictly the domains must match, and whether a DKIM signature or SPF matches
  the sender domain ([alignment](dmarc#alignment)).

DMARC is the result the [traffic light](traffic-light) relies on most.

## BIMI {#bimi}

Whether the domain publishes a brand logo, whether a verified mark certificate belongs to it and
whether its DMARC policy is strict enough. “Logo in the app” shows which logo the app fetched and why
it is (or isn't) shown for this message. Logos only appear on confirmed messages with no findings.

## ARC {#arc}

Appears only when the message carries an ARC chain – typical after forwarding and mailing lists.
`cv=pass` means the intermediate stations sealed their check results without gaps.

## Raw check data {#rohdaten}

- **Authentication-Results** – every check header in the message, the top one added last. Your own
  provider's is highlighted; only that one can be trusted.
- **DNS lookups** – every query with its answer and time, to expand.
