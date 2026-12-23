---
title: "My game had two kinds of drones. I made one of them illegal."
excerpt: "A bug I couldn't trace led to two rules in my Rust game: one drone state machine only, and no drone is born with a target."
tags: [rust, bevy, gamedev, architecture, buildinpublic]
categories: [Build in public]
keyword: game entity state machine invariant
lane: dev
status: draft
source: rfd62794/VoidDrift docs/adr/ADR-020-drone-spawn-invariant.md and ADR-021-architecture-b-only-drone-fsm.md (May 17 2026)
---

There was a drone in my game that had a target it shouldn't have had. I traced it through five files and never found where the target came from.

That bug is how I ended up writing two rules that now hold the whole drone system together.

## Two ways to be a drone

VoidDrift is a mining game in Rust and Bevy. It had grown two ways of running a ship.

The first was a player-steered ship with an autopilot. One of these exists, in the opening cinematic. The second was an autonomous drone running a five-step loop: holding, outbound, mining, returning, unloading, then around again forever.

At the end of the opening, the cinematic ship gets converted in place into the first autonomous drone. And after that conversion, that drone showed up in my debug output with a target attached, as if it had already been sent somewhere. Nothing in the conversion code added one. Something upstream did, probably during the cinematic, and I couldn't find it.

## Rule one: a target belongs to a trip, not to a drone

The target marker says "this drone is on a job." So I wrote down who's allowed to touch it:

- Every drone is created holding, with no target, no matter how it's created.
- Only the dispatch system adds a target, when it sends a drone out.
- Only the cleanup system removes it, when the drone comes home.
- The conversion step removes any target after it runs, whether or not it should be there.

That last line is the honest part. I didn't find the source of the stray target. I made the bug impossible at the one place it mattered, and filed the real hunt as debt with a test to write.

## Rule two: one drone state machine, permanently

The second rule is bigger. Every mining drone runs the autonomous loop, and only that loop. The player-steered model stays in the code for the opening ship and the bottle-carrier drones, and it's never extended to mining drones. New drone tiers become new branches inside the one state machine, not a third way of being a drone.

That gave the rest of the game a stable contract. The fleet counter, the visibility system and the tests all assert against one shape: a drone, running the autonomous loop, starting in holding. Anything that doesn't match isn't counted and can't be dispatched.

## What writing it down bought

Both rules took a few lines in a decision record. Before them, every new drone feature was a question: which kind of ship is this, and which systems need to know? After them, there's one answer.

The same rule carries over to AntColony, a fork of the same game code: every worker, scout or soldier starts idle with no job attached. When you can't find where bad state comes from, deciding where good state is allowed to come from is the next best thing.
