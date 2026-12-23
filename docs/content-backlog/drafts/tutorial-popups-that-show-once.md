---
title: "How to make tutorial popups show once and never stack, in any game"
excerpt: "Stateless tutorial triggers fire every time a condition is true. Four rules fixed it: shown IDs, ID order, one popup at a time, and a startup guard."
tags: [gamedev, rust, bevy, ux, tutorial]
categories: [How-to]
keyword: game tutorial popup show once
lane: client
status: draft
source: rfd62794/VoidDrift docs/adr/ADR-009-tutorial-trigger-pattern.md, src/components/resources.rs, src/systems/ui/tutorial.rs (read Dec 22 2026)
---

To make in-game tutorial popups show once and never pile up, keep a set of the popup IDs a player has already seen, check popups in ID order, allow only one on screen at a time, and don't check anything until your intro is finished. Those four rules replaced a pile of overlapping popups in my game with a tutorial that behaves.

## What went wrong first

My game VoidDrift is a mining and economy game. As it grew, players needed hints: what the smelter does, when cargo is full, how drones work. The first version fired a hint whenever its condition was true.

That's the trap. "Cargo is 80% full" isn't a one-time event. It's true over and over. So the same popup came back every time cargo filled up, and when two conditions were true at once, two popups opened on top of each other.

## The four rules

**1. Remember what was shown.** The tutorial state holds a set of IDs:

```rust
#[derive(Resource, Default)]
pub struct TutorialState {
    pub shown: HashSet<u32>,
    pub active: Option<TutorialPopup>,
}
```

Before a popup opens, check `shown`. After it opens, add its ID. A condition can stay true forever and the popup still appears once.

**2. Check in ID order.** Popups are numbered, and the system checks them lowest first. When two could fire at the same moment, the earlier lesson wins, so players learn things in the order you meant.

**3. One at a time.** If `active` holds a popup, nothing else opens. The next one waits until the player dismisses the current one.

**4. Wait for the intro.** All tutorial checks are switched off until the opening sequence is complete. Otherwise hints fire during a cutscene, when the player can't act on them.

## Small extras that help

- **Put the logic in one place.** All conditions live in one system, and all popups draw through one UI call. Adding a hint means adding one condition, not touching three files.
- **Tie actions to dismissal.** A popup's button can do something, like opening the smelter panel, so the hint leads straight into the thing it describes.
- **Reset on a new game.** When a save is cleared, reset the tutorial state too, or a new player inherits the old player's "already seen" list.

## Why not a scripted cinematic?

For a game where players can do things in any order, a fixed sequence of lessons fights the player. Contextual popups, gated by these rules, show up when the thing they explain actually happens. That's when a hint is most useful.
