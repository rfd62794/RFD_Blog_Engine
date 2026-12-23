---
title: "Which states limit sales calls to 3 in 24 hours, and how to count them"
excerpt: "Florida, Maryland, Oklahoma and Oregon cap sales calls at 3 per person per 24 hours; Maine caps autodialed calls. How the caps differ and how to count."
tags: [tcpa, compliance, telemarketing, contactcenter, dialer]
categories: [How-to]
keyword: telemarketing call frequency limit by state
lane: client
status: draft
source: tcpa-hours library rules data (states.json; Florida, Maryland, Maine and Oregon retrieved Nov 4 2026, Oklahoma Dec 3 2026)
---

Several states limit how often you can call the same person with a sales call, separate from calling hours. In the rules I've verified so far, Florida, Maryland, Oklahoma and Oregon cap it at three solicitation calls per person in 24 hours, and Maine allows one completed autodialed call per number every 8 hours. The details differ enough that one "max 3 a day" setting in a dialer won't cover all of them.

> Not legal advice. These laws have exemptions and change. Have counsel review before relying on any of this.

## The caps

From the rule table in my calling-rules library, each with its citation:

- **Florida** (Fla. Stat. 501.616(6)(b)): no more than three commercial solicitation calls to a person in 24 hours on the same subject, from any number.
- **Maryland** (Md. Com. Law 14-4502(c)(2)): no more than three solicitations to the same called party in 24 hours on the same subject, regardless of the number used.
- **Oklahoma** (15 O.S. 775C.4(A)(2)): three commercial solicitation calls from any number to a person per 24 hours on the same subject.
- **Oregon** (ORS 646.563 and 646A.372(5)): three solicitations to a party in 24 hours, with a parallel three-call limit for autodialed calls. New as of January 1, 2026.
- **Maine** (10 M.R.S. 1498(3)): autodialed solicitation calls only, no more than one completed call to a number in each 8-hour period.

## Four things that change how you count

**"From any number."** Florida, Maryland and Oklahoma say the cap applies regardless of which number you call from. Rotating caller IDs doesn't reset the count. Count per called person, not per outbound line.

**"Same subject matter."** Three of the caps are per subject or issue. That reads like a reason to count per campaign, but it's also the part of the text most open to interpretation. The safe default is to count all sales calls to a person together, unless counsel tells you otherwise.

**Completed vs. attempted.** Maine counts completed calls. The others say calls or solicitations without that word. Counting every attempt is the cautious reading, and it's simpler to build.

**A rolling 24 hours, not a calendar day.** Three calls between 2 p.m. and 4 p.m. today means no fourth call until 2 p.m. tomorrow, even though the date changes at midnight. Store the time of each call and look back 24 hours from now.

## Exemptions exist, and they're the hard part

Each of these laws has exemptions, like an existing business relationship in Oregon or a long list of exempt businesses in Florida. My rule data notes them but doesn't model them. If your calls fall under one, that's a legal question to settle once and write down, not something to guess at in code.

## How to build it

- Keep a call log keyed by the called person's number, with a timestamp per attempt.
- Before each call, count attempts in the last 24 hours (or 8 hours for Maine autodialed calls) and compare with the cap for the state the person is in.
- Use the called party's state, and when you're unsure where they are, apply the strictest cap of the states they might be in.
- Keep the caps as data with their citations, so a new state law is a data change.

Calling-hours rules get most of the attention. Frequency caps are the ones a busy campaign breaks without noticing, because each call looks fine on its own.
