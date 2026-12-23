---
title: "My game runs on a retro handheld, and I proved it without touching the device"
excerpt: "My studio wanted a photo on the real device before a port counts. I swapped it for a framebuffer capture plus run log, and listed what that can't prove."
tags: [gamedev, rust, miyoo, retrohandheld, testing]
categories: [Build in public]
keyword: miyoo mini plus homebrew game port
lane: dev
status: draft
source: rfd62794/RFDGameStudio docs/adr/ADR-028, docs/state/miyoo-host/phase1.md, hosts/miyoo/README.md (Nov 28 2026)
---

On November 28, one of my games ran on a Miyoo Mini Plus, a small handheld that usually plays retro games. Nobody pressed its buttons and nobody took a photo of it. That second part took a rule change.

## The rule I had

My game studio has a standing rule for new platforms: a port doesn't count as working until there's a photo or recording of it running on the real device. Emulators and PC builds don't count. That rule exists because I've been burned by "it works" claims that turned out to mean "it works on my PC."

The trouble is that a photo needs a person. I'd decided I wanted to be hands-off from here, and the rule as written put me back in the loop every single time.

## The replacement

The new rule: device proof can be a screen capture taken by software from the device's own framebuffer, plus the log of that run, in place of a photo. The capture has to come from the reference device itself. The record names the model, the firmware and how input was produced.

For the Miyoo, that meant: model MY354, stock firmware, the game Chimera Wilds, and every button press injected by software.

## What the run showed

The checks were simple and specific:

- Down moved focus, and Up moved it back. The frames before Down and after Up were identical.
- A played a turn.
- Start and Menu each opened the same menu, and the two frames matched.
- B closed the menu, and the frame matched the one before it opened.
- Quitting returned to the stock firmware, and the log ended with exit 0.
- The game's own files were unchanged by the port, checked with a git diff against the starting commit.

A second run replayed a fixed script of button presses with a fixed seed. All 11 frames from the device matched the frames the PC build produced for the same script, pixel for pixel.

## What it can't prove

This is the part I made sure got written down in the same record. A framebuffer capture shows what the software wrote. It doesn't show the physical screen. So it can't catch a panel that's upside down, washed out or cracked. And injected button presses don't prove the physical buttons work.

The record also lists what wasn't checked: left, right, X, Y, Select and the shoulder buttons. And it says the device status covers that model, that firmware and that one game. Other Miyoo models and other games aren't covered.

## Why this beats the photo

A photo is one moment, judged by eye. A capture is exact and repeatable. I can run the same script next month and compare every pixel. If something changes, I know it changed and roughly where.

The photo rule protected me from overclaiming. The capture rule does the same job, as long as the limits sit right next to the claim. That's the bit I'd copy if you're writing proof rules for your own projects: say what the evidence proves, and say just as clearly what it doesn't.
