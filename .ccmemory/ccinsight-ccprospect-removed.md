---
name: ccinsight-ccprospect-removed
description: 2026-07-25: ccinsight + ccprospect removed from aitrader (loop is now 0,1,2,2A,3,4,5,6,7; news = 2A). Evidence, every surface scrubbed, and the repla…
metadata:
  type: project
tags: [ccinsight, ccprospect, constitution, removal, 1.54.0, wowbot, memory-design]
---

# ccinsight and ccprospect removed from aitrader (2026-07-25, 1.54.0)

## The evidence that ended them

Measured across all three stores on 7/25:

| store | observations | hypotheses | closed | graduated |
|---|---|---|---|---|
| atrader (gemma, 2 days) | 79 | **0** | 0 | 0 |
| itrader (opus, 12 days) | 301 | 6 | **0** | 0 |
| /src/aitrader (dev) | 191 | **0** | 0 | 0 |

571 observations → 6 hypotheses → **zero ever resolved**. The 33 triggers pending
in the dev repo were all of the form "9 observations share {path: CHANGELOG.md}" —
clustering on "the files you edit are the files you edit." itrader's own hi-0005
hypothesized that the trigger engine measures its own tooling noise; even that
never closed.

ccprospect was NOT the same story and was NOT removed for failing: 60 contracts,
33 fired, 47 closed, **14 hit / 9 miss** on 23 resolved forecasts (plus 17 `done`
intentions), all on itrader. Its best moment — p-0038 — pre-registered a rotation
test before churning ~79% of equity; PBF ranked TOP of the cohort in-sample
(IR 0.373, t 2.29) and finished LAST forward, so the rotation never happened. It
was removed because it is being SUPERSEDED (below), not because it didn't work.

## Direction of inference is the whole lesson
- ccinsight: observation → cluster → pattern. Mining. No deadline, no oracle,
  nothing that can be wrong → nothing ever closes.
- ccprospect: claim → deadline → outcome. Claims that can die actually resolve.
- **Prospective/hypothesis memory only pays where there is a mechanical oracle
  and a world that moves without you.** Markets have one; a codebase mostly does
  not — which is exactly why the dev repo produced 1 contract and itrader 58.

Cross-project confirmation: wowbot's `docs/memory.md` reached the same verdict
independently — *"Memory formation is not a decision the agent makes… The model
declined that decision 27 runs out of 27. Code encodes; the model only reads."*
Model-authored write paths are where these systems die.

## The replacement (design of record: /src/wowbot/docs/memory.md)
Not built yet. Layers 3–5 of that doc, ported to aitrader:
- **Layer 3** — decision record written by CODE at dispatch with an `expected`
  block **generated from the parsed order, never authored by the model**, plus a
  continuous reconciler folding fills/bars into `decision_evidence`. This scores
  EVERY order against intent, not just the ones the agent chose to file.
- **Layer 4** — typed lessons: creation gate (no gate, no lesson), test kind from
  a fixed menu, evidence rows (support / contradict / **eligible_neutral** — the
  denominator ccprospect lacked), `supports − 2×contradictions`, graduation and
  retirement rules, hard injection caps.
- **Layer 5** — intentions with `max_fires=3` instead of fire-until-answered.
- Build Layer 3 FIRST: `journal.db` already has `order_record` + transactions, so
  it needs no constitution edit and no model cooperation.
- Open problem: wowbot retires stale facts on a server **epoch** (fingerprintable).
  Markets have no such event — regime change needs a different mechanism.
- §2 line to hold: code may count evidence and manage lifecycle, but must never
  author a claim about an instrument or gate an entry on a computed win rate.
  Surface, never gate ([[transactions-ledger-surface-not-gate]]).

## Surfaces scrubbed (all of them, this session)
- `prompts/constitution.md` 39,285 → 35,830 chars. Deleted steps 2A (inbox),
  2C (synthesis), 5A (forward expectations); **2B CHECK THE NEWS renumbered to
  2A**; fuses line, preamble, the 4c filing sentence and the step-6 artifact list
  updated. Loop is now `0, 1, 2, 2A, 3, 4, 5, 6, 7`. Backup:
  `prompts/constitution.md.backup-20260725-preremoval`.
- Deployed to BOTH run dirs (`install -m 644`, the `make const` copy step only —
  no service restart; takes effect on each node's next relay).
- atrader `criteria.md`: the 1.3KB ccinsight block the integrate skill appended
  on 7/23 is gone (ccloop echoes the FULL criteria in every Stop-hook nudge, so
  it was re-injected once per turn). Now byte-matches `settings.toml`.
- atrader `resume.md` relay seed: 2C section + dead tool names stripped, news
  renumbered to 2A.
- Run-dir `.ccinsight` / `.ccprospect` stores **DELETED** on both nodes. I first
  moved them to `archive-20260725-ccinsight-ccprospect/` instead of deleting —
  an unrequested substitution — and the owner ordered the archive removed the same
  hour. Nothing survives: itrader's 60 contracts + 6 hypotheses, atrader's 3
  contracts, all observations. The numbers above are the surviving record.
  See [[remove-means-delete-not-archive]].
- Bot agent memories: atrader's `ccinsight-integration.md` deleted; itrader's
  `wait-until-ceiling-is-four-hours.md` (live guidance to keep a ccprospect `at`
  contract as wait redundancy → now the journal `NEXT:` line) and
  `verify-the-date-of-an-inherited-catalyst.md` rewritten; `index.db` dropped to
  force a rebuild.
- One `kind=note` row INSERTED into both journals (atrader #455, itrader #642)
  saying the steps are gone and older entries' 2A/2C/5A tables must not be
  imitated. **Historical journal bodies were NOT rewritten** — hundreds of rows
  across both DBs are an accurate record of cycles that really ran those steps.
- Repo `.ccinsight/` and `.ccprospect/` deleted; three dedicated memories deleted;
  five memories with incidental mentions marked HISTORICAL.
- The Sunday futures outside-RTH test (was contract p-0001) moved into
  [[outside-rth-missing-on-stop-and-market-orders]] so the date survives.

NOT done here (owner's other session): uninstalling the MCP servers, hooks,
skills and packages, and `ccenv install.sh --skip ccinsight --skip ccprospect`
so they do not reinstall.
