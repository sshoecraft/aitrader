---
name: constitution-edit-protocol
description: Standing rule: constitution.md / curated card edits need a backup + a review by a model ABOVE the editor. Fable 5.1 has none: it self-reviews (owner,…
metadata:
  type: feedback
---

Owner directive (2026-07-12, broadened 2026-07-12 to cover cards too, amended
2026-09-04): every time `prompts/constitution.md` OR any curated card under
`prompts/ccmemory-seed/*.md` is edited or created, two steps are MANDATORY,
not optional judgment calls:

1. **Backup first (constitution.md only — cards are new/small files, a
   backup is moot for a brand-new card; still back up before EDITING an
   existing card).** Copy the current file to
   `prompts/constitution.md.backup-<YYYYMMDD>` (append a short suffix like
   `-prenews` if a second backup is needed same day — see the existing
   backup file naming precedent) BEFORE making any change.
2. **Get review from a model ABOVE the one doing the edit.** The review
   question is fixed: does this read as neutral fact/mechanics, or does
   repeated phrasing function as a behavioral nudge in either direction?
   Send the proposed text (draft, placement, rationale) and the target
   doc's known fragility (constitution.md: a persona/voice rewrite once
   broke the trading agent and had to be reverted same day — ccmemory
   `constitution-persona-reverted`; a card: `card-shorting`'s first draft
   was flagged as over-encouraging shorting and rewritten as pure
   mechanics). Incorporate the feedback before finalizing.

   **Who reviews depends on who is editing.** Owner, 2026-09-04: *"if you
   were opus 4.8 then i would want it to consult fable 5 or gpt sol 5.6
   ... but you are fable 5.1 there IS no higher order model avail to me."*
   So: an Opus/Sonnet session sends the draft to `mcp__ask_fable__query`
   or `mcp__ask_gpt__query`. A **Fable 5.1 session is the top of the
   stack and reviews its own draft** — write the review explicitly (the
   nudge question, answered per changed sentence) rather than skipping it,
   and do not send the draft to a lesser model and call that a review.

Why cards are in scope, not just the constitution: a card is read by the
agent with the SAME authority as constitution text — "your card-* notes
are this account's hard-won per-asset evidence... consult with judgment"
— so a card that reads as encouragement rather than fact biases behavior
exactly like a constitution edit would, just via a smaller file that's
easier to add without thinking it needs the same scrutiny. It does.

This applies to EVERY constitution.md edit AND every new/edited card —
do not skip either step because a change "looks small." Deploy
(`make const`) remains owner-run regardless (see `deploys-are-owner-run`);
this rule is about the edit/preparation step, not deployment.
