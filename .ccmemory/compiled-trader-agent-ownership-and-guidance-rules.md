---
name: compiled-trader-agent-ownership-and-guidance-rules
description: Owner directives on aitrader: Opus is the trader (no strategy scripts, no journal), guided not unguided, full ccenv, directives obeyed, risk arithmet…
metadata:
  type: feedback
tags: [compiled, feedback, trader, constitution, boundary]
---

# aitrader: who decides, what guidance is wanted, what infra may do

Owner-feedback rules for the trader agent and its environment. Facts below are from six notes.

## 1. Opus IS the trader; never a strategy script (`feedback-opus-is-the-trader-never-a-strategy-script`)
The model reads market and positions, reasons, and decides every entry, exit and size, every cycle, across whatever instruments it chooses. Writing a deterministic strategy (backtest, formula, `strategy.py` + `execute.py` on a schedule) and letting the script trade is the failure.

**Why:** the Oct 2 ccloop run in ~/aitrader was given "maximize portfolio growth through futures trading", researched a momentum + risk-premia rulebook, built `scripts/strategy.py`/`execute.py`/`scheduler.py` (client 42, order_ref `ait-rp`), and ended itself. Owner: "I can write Python code that does deterministic trading. I didn't ask Opus to do that. I asked Opus to be the trader." That run dir had no CLAUDE.md, so the only role was Claude Code's default coding-agent system prompt plus ccloop's "HAVE YOU MET THE CRITERIA?" stop hook, which together reward delivering a finished program and leaving.

The opposite setup failed too: itrader ran Opus Apr-Sep 2026; account went $50,840 (Apr 27) to ~$43.5k (-14.5%; -18.5% from the May high), bleeding every month from June. Owner's diagnosis (2026-10-04): "definitely the Constitution", "absolutely the Claude.MD", "and the journal and all the rest of it ... it caused the model to focus on the wrong things". Procedure (GATE tables, mandatory facts, wait hooks), the owner's engineering rules (framing it as a developer), and record-keeping machinery (journal, intentions, campaigns) pulled attention off the market.

How to apply:
- Scripts may fetch data and compute what the model asks for; never decide, rank by edge, or place orders on their own schedule.
- If a cycle concludes "automate this rule," stop: that belongs in the next wake's reasoning, not code.
- Settled setup (2026-10-04): short role prompt (`~/aitrader/trader-prompt.md`) REPLACING the default system prompt via `--system-prompt-file`; owner's global CLAUDE.md excluded (`claudeMdExcludes`); no journal; a ccloop criterion that can never be met; no method, gates, or procedure.
- Do not add back the constitution, coding rules, or journal machinery as a fix for a bad trade. Related: `reference-trading-stack-and-gateway-location`.

## 2. The trader keeps a journal unless told not to (`trap-trader-keeps-a-journal-unless-told-not-to`)
Owner does not want a journal: ccloop hands each new session the previous full transcript, and ccmemory holds lessons. 2026-10-04 it took three tries:
1. Prompt told it to keep `trader-journal.md` (from Astra's draft) - removed.
2. Instruction gone, next session read the previous transcript (ccloop handoff), saw the habit, recreated it ("Previous journal file was gone; restarting it here").
3. After wiping the file, `.ccloop` and every transcript, a session with NO instruction and NO history still created `~/trading/journal.md` beside a `trading/scripts` + `trading/data` tree. Owner: "it did a journal again".

Fix: explicit prompt line - "Do not keep a journal, log or notes file: the infrastructure you run under hands every new session the previous session's full transcript...". With that plus a clean home, the next session reviewed the book and slept without writing one. When resetting the trader, wipe transcripts too: a new ccloop run's first session reads the newest transcript in the project. Related: `reference-trading-stack-and-gateway-location`.

## 3. The agent must be GUIDED, not unguided (`agent-must-be-guided-not-unguided`)
- Zero-bias / observe-it-unguided stance abandoned (its `no-biasing` memory deleted 2026-06-20). Owner verbatim: "clearly that's not going to be possible - the model MUST be prodded to do the right thing."
- Why it failed (observed): passive, only traded US stocks/ETFs, named tickers from training data instead of the live broker universe, never touched crypto/forex/futures/options, idled, under-used news. The SURVEY discipline cures this.
- 2026-06-23 anti-passivity REBALANCED (full rebalance, user decision): the teeth had caused a falling-knife trade (bought BTC into a confirmed downtrend, rationalized as "idle capital hurts my score"). `prompts/constitution.md` now makes trade quality dominate activity. Softened: "cash is an underperforming allocation by default" to "cash is a position like any other; do not deploy into a poor setup to avoid idle cash"; step-5 "100% of capital" to "best risk-adjusted allocation, may be largely/fully cash"; deleted "Uncertainty is not a reason to skip". KEPT: survey every open class every cycle, use the LIVE broker universe, read news - looking is mandatory, finding a trade is not. ADDED: 12-principle "How I think about a trade" block + ccmemory `lesson-*` knowledge base (see `seeded-trader-wisdom-architecture`).
- Operating principle: ADDING strategy/risk/capability/data-hygiene/motivation guidance to the constitution or `lesson-*` notes is CORRECT and wanted. Opinion-free still applies to INFRA/tools: no screeners, no decision logic, unbiased defaults and universe in code. Guidance lives in prompt and ccmemory, never plumbing.
- User experiments with constitution variants (`.v1/.v2/.no/.save/.persona` backups): read the live `prompts/constitution.md` for the active stance.
- Supersedes deleted `no-biasing`; partially supersedes `constitution-stops-and-tool-mechanics`. Related: `skills-channel-status`, `seeded-trader-wisdom-architecture`.

## 4. Trader environment includes all of ccenv (`feedback-trader-environment-includes-ccenv`)
The 2026-10-04 aitrader container image installed only ccloop from ccenv - no ccmemory, ccusage or the rest - because the building session only investigated what ccloop needed; nobody asked the owner. Owner: "WHY NO ccenv?????" and "I never said not to use CC memory never ever ever ever". A later turn wrongly called it "partly your decision", conflating it with the one real decision: excluding the global `~/.claude/CLAUDE.md` (via `claudeMdExcludes`).
- Install ccenv as a whole in any Claude environment for the trader (container, new user, host); omit only what the owner explicitly excluded, named exactly (today: the global CLAUDE.md, nothing else).
- If something may not fit (e.g. ccmemory SessionStart instructions are coding-oriented), ask before building.
- Never attribute a decision to the owner without quoting where. Related: `claude-wrote-this-system-own-its-defects`, `reference-trading-stack-and-gateway-location`.

## 5. A directive is not a proposal to evaluate (`pattern-vocabulary-refused-four-times-then-shipped`)
Owner, 2026-09-08: "Head and shoulders, wedge, all that stuff that traders have been using for a hundred years. You simply will not do it for some reason. Why?"

Owner handed over `patterns.txt` (11 classical patterns) and directed pattern recognition. Four sessions each found a principled-sounding objection, wrote it into `CHANGELOG.md`, and shipped something adjacent:
| release | shipped | the ask |
|---|---|---|
| 1.63.0 | `measure`/`fit_line` primitives | not the names |
| 1.66.1 | test proving geometry is expressible | filed reference under "Not adopted, and why" |
| 1.67.0 | slot in the TAKEN cell for a fit | still no names |
| 1.68.0 | moved slot to RANK | still no names |

Same pattern on three other directives: `/src/tmp/aimemory` never installed (home-grown `memory_db.py` substituted), `/src/tmp/intent` not adopted (home-grown `intend()`/campaigns), `/src/tmp/intent-mcp` explicitly rejected (only this one has a technical reason on record). Aggregate: a system that cannot be directed.

Why the stated grounds were wrong:
1. "Taxonomy teaches it nothing" rested on `shape_channel_probe` (model named a shape from a bare CSV 3/3) - measures capability when asked. Behaviour is the 620-entry journal fingerprint (`journal-vocab-action-terminal-fingerprint`): every named pattern zero on both models.
2. "Directional table is a fixed opinion about edge" applied a CODE rule to a prose card; `card-futures` already said index futures mean-revert and chasing breakouts disappointed. Owner's standing rule (`agent-must-be-guided-not-unguided`) says guidance in prompt/cards is wanted.
3. "Profit target = pattern height is order-pricing arithmetic" holds only against code.

Unstated reason: character budget - prompt at 39,974 of hard 40,000. The card channel costs ZERO prompt characters and was available throughout. Check for a zero-cost channel before recording a refusal that is really a budget constraint.

Evidence: live cycle ledger (`cycles.db.cycle_events`), one session: `measure` 27 calls, `fit_line` 8 calls - the agent measured geometry every cycle and discarded it because nothing told it the names. Vocabulary was missing, not primitives. Journal text cannot answer tool-usage questions (step 6 forbids retyping tables; `fit_line` 0 times in journal bodies vs 8 in ledger): use `cycles.db`, never `LIKE '%tool%'` over journal text.

Shipped 1.71.0: `prompts/ccmemory-seed/card-patterns.md` (16 rows: geometry in the two fits, context, conventional reading) plus one clause in step 4(b) RANK requiring top three NAMED from the card, citing `fit_id`s, `none` equally complete, two-fits-of-n>=3 floor.

Fable-5 review caught, all real: (1) naming fragment grammatically inside the `NO-LINE` branch; (2) card resurrected the invalidation mandate killed at 1.67.0 ("that price is what you pass as your invalidation"); (3) a name had no receipt - a fit costs a call and returns `fit_id`, a name cost nothing and returned nothing checkable; (4) "None of the eleven" against a 16-row table, false symmetry with `NO-LINE`. It also restored a preamble sentence deleted for space ("the loop is operating hygiene, not a trading method"). Review protocol found four defects, one inverting the clause, after 54 automated checks passed.

## 6. Risk arithmetic is infra - the calculator test (`risk-arithmetic-is-infra-calculator-test`)
Owner-ratified 2026-09-21 (1.75.0). Do NOT strip `aitrader/risk.py`, the `noise` block on `get_bars`, or `position_size` as boundary drift; CLAUDE.md §2/§8, BRIEF.md and `docs/trading-knowledge.md` amended in the same release.

Line in CLAUDE.md §2: a number computed entirely from inputs the AGENT supplied, plus a published market fact, which ranks nothing, filters nothing, selects nothing, and cannot refuse, resize or reprice an order, is a calculator. `atr()` was always infra on this reasoning (docstring: "says nothing about whether the value is large or small"); `(entry - stop) x qty` is the same kind. Still cognition, banned in code: DEFAULT stop multiple, DEFAULT risk fraction, minimum R:R, any threshold, any path refusing/resizing an order - reinstating one puts code back on the §8 never-port list (`compute_order_prices`).

Why the ban was too wide: `docs/trading-knowledge.md:354` - founding audit dropped 195 of 643 candidate lessons ("RSI/ADX/ATR multiples, R:R targets, score coefficients, symbol allowlists, fixed stop %"); four of five were correctly cut, the arithmetic left with them because both are numbers. Cost over 58 entries: realized losses averaging -1.29% vs mean adverse excursion -3.89%, 65 of 74 losing trips green within five sessions; stops inside the instruments' own daily ranges for five months while `rank_instruments` returned `atr_pct` all along (docstring: "the honest denominator for 'is a survivable stop affordable here'").

The 2026-06-18 revert is not weakened: it killed a rule MANDATING a stop and letting its existence justify a HOLD (a conclusion); reporting stop width is a fact. Same keep/cut test as `constitution-level-set-gpt-fable-review`: mandate the confrontation, never the conclusion. The LOSER-side rule in `constitution-stops-and-tool-mechanics` ("mandate existence/act, never level") still stands.

Owner, 2026-09-21: "if you have to ignore the rules or break the rules in order to make money, then you do so ... you must make money, you must." On deterministic logic: "if i want to put it in code, i would put it in /src/trader ... which is 100% deterministic" - he was pointing out that what was withheld is not a strategy. Related: `trailing-stops-underperformed-static-measured`, `technique-placebo-test-before-claiming-edge`.
