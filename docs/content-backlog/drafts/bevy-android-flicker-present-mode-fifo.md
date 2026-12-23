---
title: "Bevy on Android flickering with 'Can't acquire next buffer': set PresentMode::Fifo"
excerpt: "My Bevy game flickered and dropped frames on a Mali phone, with BufferQueueProducer errors in logcat. Setting the window's present mode to Fifo fixed it."
tags: [rust, bevy, android, gamedev, mali]
categories: [How-to]
keyword: bevy android flickering present mode fifo
lane: client
status: draft
source: rfd62794/VoidDrift docs/adr/ADR-001-present-mode-fifo.md and src/lib.rs (read Dec 22 2026)
---

If a Bevy game flickers and drops frames on an Android phone with a Mali GPU, and logcat keeps printing `BufferQueueProducer: Can't acquire next buffer`, set the window's present mode to `PresentMode::Fifo`. That one line stopped the flicker in my game and held it at a steady 60 frames a second.

## What it looked like

My Rust game VoidDrift targets a Moto G 2025: Android 15, Mali GPU. Partway through building the mining systems, the screen started flickering and frames went missing. Logcat filled with buffer errors:

```
BufferQueueProducer: Can't acquire next buffer
```

along with `BLASTBufferQueue` errors. The game logic was fine. The display pipeline was starving: the app was asking for frames the driver couldn't hand over in time.

## The fix

Set the present mode explicitly on the primary window:

```rust
app.add_plugins(DefaultPlugins.set(WindowPlugin {
    primary_window: Some(Window {
        present_mode: bevy::window::PresentMode::Fifo,
        ..default()
    }),
    ..default()
}));
```

`Fifo` waits for the display's vertical blank before showing the next frame. That's classic vsync. On this phone, the default didn't negotiate well with the Mali driver's buffer queue, and Fifo did. The flicker went away, and so did the buffer errors.

I set it in both entry points of the game, the native one and the WASM one, so every target behaves the same way.

## The trade-off

Fifo can add a little input latency compared with modes that show frames as soon as they're ready. For an idle mining game that's invisible. For a fast action game you'd want to measure it, but a steady picture is worth more than a few milliseconds you can't feel.

## Make it a rule, not a fix

I wrote this down as a decision record: every Android build for Mali hardware sets Fifo. Bugs like this come back when someone refactors the window setup and drops a line that looks optional. A written rule, plus the setting in both entry points, is what keeps it fixed.

If you're seeing the same logcat errors on a different phone, try Fifo first. It's one line, and it rules out the display pipeline before you go hunting in your own code.
