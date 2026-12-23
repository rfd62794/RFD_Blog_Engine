---
title: "I gave my game prettier characters and locked collision out of it"
excerpt: "My sports game got detailed hand-drawn characters, so I locked collision out of the art. Otherwise a longer arm in a drawing becomes a stat."
tags: [gamedev, typescript, architecture, gamedesign, buildinpublic]
categories: [Build in public]
keyword: decouple collision from rendering game
lane: dev
status: draft
source: rfd62794/RFDGameStudio docs/adr/ADR-021-collision-rendering-decoupling.md (Aug 15 2026)
---

One of my games, Mutant Battle Ball, got a big visual upgrade in August. Its simple generated characters were replaced with hand-authored SVG figures: different shapes per team brand, front, back and side views, weld seams and sparks for higher-quality parts, and each brand moving in its own way.

That raised a question I didn't want answered by accident: should the tackles and blocks in a match care about any of that?

## The answer: no, on purpose

Collision in the match engine works on simple geometry. Each player is a position and a fixed radius. A tackle lands when the distance between two players is under 6.0. A block works the same way at 7.0. None of the art feeds into it.

I wrote that down as a locked decision, for three reasons.

**It protects the stat system.** Each brand's gameplay identity comes from a stat modifier, like +15% power for one brand and +15% endurance for another. If collision used the drawn shapes, a brand whose artwork happened to have longer arms would get a longer reach. That's a gameplay advantage nobody designed, created by whoever drew the arms. It would quietly undo the stat balance I'd just shipped.

**It keeps matches reproducible.** The match engine is pure functions on position and radius data. Tying collision to rendered SVG would make the simulation depend on the rendering output, and the same match could play out differently depending on how it was drawn. It also means the engine can run and be tested with no renderer at all.

**It's what the code already did.** The directive for the art port required reading the current collision code before deciding, not assuming. The read confirmed it: the tackle and block checks use only distance and radius, and the simulation file doesn't import anything from the rendering side. The decision didn't change the code. It made sure nobody changes it without meaning to.

## What the rule frees up

Now the art can change as much as it likes. New brands, new body types, new animations and new effects carry no risk of changing how a match plays.

And if I ever want reach to matter, say a mechanic where longer limbs really do tackle from further away, the rule doesn't forbid it. It says a future change has to replace the decision openly and explain how the stat balance survives.

## The general version

Whenever visuals get richer, ask which systems are allowed to read them. In my case the answer was: rendering only. Gameplay gets its numbers from the stat table, which is the single place a brand's strength is defined. Two sources of truth for how strong something is will eventually disagree, and the player will notice before you do.
