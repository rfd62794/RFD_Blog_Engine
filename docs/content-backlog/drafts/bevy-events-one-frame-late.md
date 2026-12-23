---
title: "Why your Bevy event is handled one frame late, and when it matters"
excerpt: "I moved Bevy button logic out of an egui closure and into events. Clicks now land one frame late. Why that happens and the fix for when it shows."
tags: [rust, bevy, egui, gamedev, ecs]
categories: [How-to]
keyword: bevy event one frame delay system order
lane: client
status: draft
source: rfd62794/VoidDrift docs/adr/ADR-011-event-bus-srp.md (Apr 28 2026, read Dec 22 2026)
---

A Bevy event fired in one system is read in the same frame only by systems that run after it in the schedule. If the reader runs first, it sees the event on the next frame. I hit this when I moved button logic out of an egui render closure and into events. Every click now changes game state one frame after the click.

## How I got here

In my game VoidDrift, one system had become a hub. The autopilot system moved ships, and when a ship docked it also unloaded cargo into the station, reset the dock, queued the next trip, saved the game, wrote to the signal log and handed out quest cards. Meanwhile, a UI function changed station fields directly when the player clicked a button, inside the egui closure that drew the button.

Two problems came out of that. Anything that wanted to react to a ship docking had to be added inside autopilot. And because state changes lived inside drawing code, there was no clean place to add a click sound or a button animation later.

## The event bus

I split it with five events:

| Event | Fired by | Read by |
|---|---|---|
| `ShipDockedWithCargo` | autopilot | economy |
| `ShipDockedWithBottle` | autopilot | economy, narrative |
| `FulfillRequestEvent` | UI button | economy |
| `RepairStationEvent` | UI button | economy |
| `OpeningCompleteEvent` | opening sequence | narrative |

Now autopilot only moves ships and detects arrival. Economy owns every change to station stock. Narrative owns the log and the quest cards. The UI only reads state and fires events.

For the docking events, the order is guaranteed by a chain:

```rust
(autopilot_system, ship_docked_economy_system, narrative_event_system).chain()
```

Bevy lets a system read events written earlier in the same schedule that frame, so docking is handled in the same frame it happens.

## Where the frame goes missing

The button events are different. They're fired inside the UI system, and in my schedule the economy system runs before the UI system. So when a player clicks Fulfill, the event goes out this frame and economy reads it next frame. The ingots are deducted one frame after the click.

At 60 frames a second nobody can see that today. But it shows up the moment you add anything that has to happen on the click itself:

- a click sound plays one frame late,
- a press animation springs one frame late,
- a count on the button shows the old number for one frame.

## The fix, when it matters

Either run the economy system after the UI system in the same frame, or flush pending events mid-frame with `apply_deferred`. What I wrote down as off limits is the shortcut: moving the economy logic back into the render closure. That would bring back the exact coupling the refactor removed.

## The general lesson

When you split a Bevy system into events, write down the order your systems actually run in, and check each event against it. Some will be same-frame and some won't. A one-frame delay you documented on purpose is fine. One you find later through a sound effect that feels off is a debugging session.
