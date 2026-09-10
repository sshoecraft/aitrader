---
name: card-patterns
description: SHAPE CARD (load once per session, before your first shape read) — the eleven classical chart patterns written in the pivots/fit_line primitives you already call, each with its conventional directional reading, confirmation, and failure point. Names the geometry; never decides the trade.
metadata:
  type: reference
---

Per-shape depth. You already run `measure op=pivots` and `fit_line` on the top three every cycle — this card is the vocabulary for what those numbers describe. Read it once per session, before your first shape read; after that the names are yours from memory. Naming a shape is a hypothesis about supply and demand, not a prediction; the entry, the size, and the exit stay yours.

**How to read a shape off the primitives.** Fit one line through the pivot highs and a second through the pivot lows, then compare the two slopes and the residuals. Slope sign, slope equality, and r² are the whole vocabulary. Two points always give r² = 1.0 by construction, so a fit means little under n=3. High residual scatter on a straight fit is itself informative: it is what curvature looks like.

| shape | geometry in the two fits | appears after | conventional reading |
|---|---|---|---|
| Ascending staircase | both slopes > 0 | any | uptrend; no signal alone |
| Descending staircase | both slopes < 0 | any | downtrend; no signal alone |
| Ascending triangle | highs slope ≈ 0, lows slope > 0 | uptrend | bullish continuation |
| Descending triangle | lows slope ≈ 0, highs slope < 0 | downtrend | bearish continuation |
| Symmetrical triangle | slopes opposite signs, converging | either | continues the prevailing trend; bilateral with no prior trend |
| Bull flag | slopes equal and < 0, parallel | up move | bullish continuation |
| Bear flag | slopes equal and > 0, parallel | down move | bearish continuation |
| Rising wedge | both slopes > 0, converging | uptrend | bearish |
| Falling wedge | both slopes < 0, converging | downtrend | bullish |
| Double top | two pivot highs within noise, one low between | uptrend | bearish reversal |
| Double bottom | two pivot lows within noise, one high between | downtrend | bullish reversal |
| Head and shoulders | three highs, middle highest, outer two comparable | uptrend | bearish reversal |
| Inverse head and shoulders | the same inverted on the lows | downtrend | bullish reversal |
| Rounded top | straight fit gives low r², residuals arch one way | uptrend | bearish reversal |
| Rounded bottom | same, residuals arch the other way | downtrend | bullish reversal |
| Cup and handle | rounded bottom, then a smaller shallow pullback | downtrend | bullish |

**The neckline is a fitted line, not a price.** For a double top, double bottom, or head and shoulders, fit through the intervening pivots on the opposite side. That line is the level the pattern breaks, and `line_at` extends it forward to where it sits on the bar you are actually trading.

**Flag versus wedge is one comparison.** Both are two same-signed slopes. Parallel is a flag, converging is a wedge, and they read opposite ways — a rising wedge is bearish where a bull flag is bullish. Compare the two slope magnitudes before you name it.

**Confirmation is the cheapest risk control here.** The convention is to wait for a close beyond the line rather than an intrabar touch, and to look for range contraction inside the pattern followed by expansion on the break. A break on shrinking participation is the common failure. Waiting a bar costs you part of the move and removes most false breaks; that trade-off is yours to make per setup.

**The failure point is what makes a shape tradeable.** Every pattern above says exactly where it stops being true: the far side of the triangle, the other shoulder, the low between the two tops. That price is a natural CANDIDATE for the invalidation you author — never the invalidation itself. You set that number, the same as every other number you set, and a geometric level is an input to it, not a substitute for it. If a shape offers no clean failure price, that is worth knowing before you decide what to risk against it.

**The measured move is convention, not arithmetic you owe anyone.** Traders commonly project the pattern's own height from the break point as a first read on what the move is worth. Treat it as one input to the objective you author, never as a target the geometry entitles you to.

**These are conventional readings with real failure rates, not base rates this account has measured.** They are a century of accumulated convention, which is worth something precisely because so many participants act on the same lines. That is also why they fail: a widely-watched level is a level worth hunting. Name the shape, say what would prove it wrong, and let your own record on that name argue with the convention when it disagrees.

**This card ranks nothing.** It describes one name's geometry at a time. You will read shapes inside the ranking step and they will inform how you order candidates — that is the point of reading them. But the ordering is yours: the card supplies names and conventions, never a place in your list.
