---
title: "Copying frames to a handheld's framebuffer: what I measured, and why NEON won"
excerpt: "I benchmarked five ways to copy frames on a Miyoo Mini Plus. NEON cut the copy from about 5.9 ms to 2.1 ms. My PC benchmarks predicted none of it."
tags: [rust, performance, arm, neon, gamedev]
categories: [How-to]
keyword: framebuffer copy arm neon performance
lane: client
status: draft
source: rfd62794/RFDGameStudio hosts/miyoo/PERFORMANCE.md (device numbers Nov 29 2026, PC numbers Nov 28 2026)
---

If you're writing frames straight to a Linux framebuffer on a small ARM device, measure the copy on the device itself, and try a version that uses the CPU's NEON vector unit. On my Miyoo Mini Plus, the NEON copy cut the median copy time in the running app from about 5.9 ms to about 2.1 ms. My PC benchmarks pointed somewhere else entirely.

## The setup

My game runs on the handheld through a small Rust host that draws each frame in memory and then copies it into `/dev/fb0`. On this device every row has to be turned around on the way in, and that copy runs every frame.

The goal was a steady 60 frames a second, which is 16.7 ms per frame, with room left for effects.

## Five ways to copy

I built a bench mode into the host that draws the same screen hundreds of times with each copy method:

| Method | What it does |
|---|---|
| pixel | one write per pixel (the first version, kept as a baseline) |
| rows | turn each row around in a cached buffer, then copy it whole |
| direct | turn each row around straight into the framebuffer |
| neon | like direct, 16 pixels at a time with the vector unit |
| changed | like rows, but only copy rows that differ from last frame |

## Device numbers

Average copy time on the device, in microseconds, across four runs:

| Method | Copy |
|---|---|
| neon | 1899 |
| pixel | 3343 |
| direct | 3392 |
| rows | 4156 |
| changed | 6883 |

Two surprises. The "smart" method that skips unchanged rows was the slowest, because comparing rows cost more than copying them. And the method the app had been using, rows, was slower than the naive per-pixel baseline.

In the real app, where a frame follows a button press and the CPU may be clocked down, the median copy went from about 5900 microseconds with rows to about 2060 with NEON.

## What didn't change

Frames per second in the bench barely moved: 54 to 56 for every single-core method except changed. Drawing takes about 10 ms, and presenting waits for the display. A faster copy frees time for drawing and effects, but it doesn't raise the frame rate on its own. With a second core presenting the previous frame, the bench reached 58 to 59, though the app doesn't use that yet.

## Why the PC lied

I ran the same bench on my laptop first. There, the copy was a tiny part of each frame, and the methods differed by about as much as run-to-run noise. Rows wasn't even faster than pixel.

The reason: on a PC, the frame goes into ordinary cached memory. On the handheld, the framebuffer isn't ordinary cached memory, so the cost of each write is completely different. A PC benchmark tells you the code works. It can't tell you which copy method wins on the device.

## Checking it's still correct

Speed tricks are where pixel bugs hide, so the NEON copy is checked pixel for pixel: its tests run built for the device's CPU under an emulator, the same test binary passed on the device, and a capture of the running app matched a headless render of the same input in every pixel.

## Next

Drawing is now the bigger cost. The next targets are filling whole rows instead of single pixels with bounds checks, and a fast path for plain layers. Same rule as before: measure on the device.
