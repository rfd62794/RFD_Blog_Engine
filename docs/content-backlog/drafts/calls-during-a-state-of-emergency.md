---
title: "Can you make sales calls during a state of emergency? Louisiana and New York say no"
excerpt: "Louisiana and New York ban most telemarketing during a declared emergency. One reads statewide, one covers only the declared area."
tags: [tcpa, compliance, telemarketing, contactcenter, dialer]
categories: [How-to]
keyword: telemarketing state of emergency ban
lane: client
status: draft
source: tcpa-hours library rules data (states.json; Louisiana and New York records retrieved Nov 4 2026)
---

Two states in my verified rule data ban most telemarketing during a declared state of emergency: Louisiana and New York. Neither ban shows up in calling hours, so a dialer that only checks the clock will happily call into a disaster area. You need a separate check for active emergency declarations.

> Not legal advice. These laws have exemptions and change. Have counsel review before relying on any of this.

## Louisiana

Louisiana R.S. 45:844.31(A): during a state of emergency declared by the governor, telephonic solicitors may not make solicitation calls, apart from listed exceptions.

The text doesn't limit the ban to the affected area. Some vendors apply it only to affected parishes, but the statute reads statewide. The cautious reading is: when the governor has declared an emergency, no sales calls into Louisiana at all.

The listed exceptions include an express request from the person, an existing debt or contract, an existing or recent business relationship, certain nonprofits, market research and polling, political activity, and calls to set up a face-to-face appointment.

## New York

New York General Business Law 399-z(5-a): no unsolicited telemarketing sales calls to a customer in a county, city, town or village under a declared state of emergency or disaster emergency.

This one is geographic. It covers the specific places named in the declaration, under the state's executive law. "Unsolicited" excludes calls to people you have an established business relationship with. New York's calling hours match federal hours, so this emergency rule is the stricter one there.

## What this means for a dialer

**You need a feed of declarations.** Neither rule can be checked from the call record alone. Something has to know which emergencies are active right now, and where.

**Louisiana is a switch.** If an emergency is declared, block Louisiana sales calls. That's simple to build and easy to verify.

**New York needs a location.** You have to know which county or city the called person is in and compare it with the declared areas. Area codes are a poor guide to that. If you can't place the person, treat a New York number as inside the declared area while any New York emergency is active.

**Write down your exemptions.** Both laws carve out existing relationships. If your campaigns rely on that, decide it with counsel once, record it, and make the dialer apply it as data.

## The pattern

Hours rules ask "what time is it where they are?" Emergency rules ask "what's happening where they are?" A dialer that only answers the first question is complete until the day a hurricane makes landfall, and then it isn't.
