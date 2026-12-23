---
title: "How I added behavior states to my fish simulation with Yuka, without using its steering"
excerpt: "I used Yuka's StateMachine to give fish and sharks states like Foraging and Hunting, kept my own steering math, and proved it was untouched."
tags: [typescript, gamedev, ai, yuka, simulation]
categories: [How-to]
keyword: yuka state machine game ai typescript
lane: client
status: draft
source: rfd62794/RFDGameStudio docs/adr/ADR-022-yuka-fsm-adapter.md (Aug 22 2026)
---

You can use the Yuka game AI library for its state machine alone, and keep your own steering code. I did that in my fish simulation, Shoal: Yuka decides what each fish or shark is doing, and my existing steering functions decide how it moves.

## The problem

Shoal already had solid steering: seek, flee, separation, alignment, cohesion and avoidance. I'd moved those into a shared module and proved the move changed nothing, with a byte-identical comparison before and after.

But every fish ran the same blend of all those forces, all the time. There was no decision layer. A starving fish and a well-fed fish behaved the same. For a simulation meant to feel alive, that was the gap.

## Why a library this time

I'm wary of new dependencies, and Yuka became the first gamedev-specific package in the whole studio. I added it because a state machine is a well-understood thing that Yuka implements properly, writing my own would have been reinventing it, and behavior states were a new capability, not a replacement for anything. The version I picked, 0.7.8, had been out for years.

## Use only the part you need

Yuka also ships its own steering behaviors. I never import them. Using them would have meant two implementations of the same forces, which is the exact duplication I'd just removed.

To keep that boundary from drifting, the project has its own small type declaration file that declares only `State` and `StateMachine`. Anything else from Yuka doesn't type-check. A grep confirms Yuka's steering classes appear nowhere in the simulation code.

## States built from what the simulation already tracks

Each fish gets one of Schooling, Foraging or Fleeing. Each shark gets one of Hunting, Resting or Fleeing. Each state's `execute()` picks which of my steering forces apply this tick, and how strongly.

The transitions use values the simulation already had: hunger, cold exposure, and distance to sharks or food. Thresholds live in config, like a fish's hunger level for starting to forage. I didn't invent any new tracked values to make the states work.

## Proving the math didn't change

The important test: with the state machines switched off, the simulation's output is byte-identical to before Yuka was added. That shows the force math itself is untouched, and every difference in behavior comes from the new decision layer.

## The cost

About 100 KB added to the bundle. For fish that now school, forage and flee depending on what's happening, and sharks that hunt, rest and retreat, that's worth it. And the wrapper around Yuka is generic, so other games in the studio can use the same pattern for their own AI.

If you're looking at a library that does five things and you need one, take the one and fence off the rest at the type level. It keeps the decision you made from being quietly unmade later.
