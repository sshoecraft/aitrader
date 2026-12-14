---
name: compiled-owner-directives-install-permissions-control-plane
description: Assorted owner corrections: aimemory unpinned latest install; no project settings allowlist (bypass perms); control plane executes, never decides.
metadata:
  type: feedback
tags: [compiled, feedback, owner, control-plane, permissions, aimemory]
---

Assorted group (no shared topic): three owner corrections to aitrader work.

## aimemory install: latest, no minor pin
`feedback-aimemory-install-latest-no-minor-pin`: a brief said "Pin the minor version, as smartbot does (aimemory>=0.17,<0.18)". Owner, 2026-12-14: *"ignore this - use the latest version"*.
- Why: aitrader takes aimemory's newest code, the same way the image takes ccenv from GitHub `#main`, not held at a minor.
- Apply: bring aimemory into the image from `git+https://github.com/sshoecraft/aimemory` with no version constraint. aimemory was 0.17.0 on 2026-12-14. Related: [[compiled-install-packaging-deploy]].

## No project settings allowlist; claude runs with --bypass-permissions
`feedback-no-project-settings-allowlist-claude-runs-bypass-permissions`: owner, 2026-11-27, after I created `/src/aitrader/.claude/settings.json` holding a Bash allowlist (`docker --context colima-ib run ...`, `bash scripts/run-in-image:*`, `python3 tests/:*` and so on) and listed it in my summary:
> ".claude/settings.json <== this is not necessary as claude is run w/ --bypass-permissions"
- I removed the file (the repo had no `.claude/settings.json` or `settings.local.json` before that session).
- Why I made it: the global rule step "Is it in the project's `.claude/settings.json` allowlist? If not, add it BEFORE running it" (never run a command that can trigger a permission prompt). Here that step has nothing to do: permissions are bypassed, no Bash call prompts.
- Apply: run the shell command; do not create or grow a project settings allowlist, and do not report one as a deliverable. The rest of that rule stands (prefer Read/Edit/Write over shell; no `rm` on a variable or glob path). My reading, not the owner's words: likely holds for his other projects run the same way, but he said it about this repo.

## Control plane executes the trader's plan and decides nothing
`feedback-control-plane-executes-the-traders-plan-and-decides-nothing`: owner's rulings on the two-tier design (sessions 32cf0321 and 8cce7436, 2026-11-27):
- Who decides: I had written that the control tier "chooses which armed setup to take" (reading warrior's `docs/tiers.md`). Owner: *"no thats not true ... the strategy tier is making the decisions and calling mcp tools to manage the plan ... the control plane executes on that plan."* The model (strategy tier) makes every decision; the control plane executes what it wrote.
- Warrior is not the spec: *"Warriors architecture is not that but it's one thing that we did do some research on - a multi-tier trading system."* Do not critique or measure the aitrader design against warrior's tiers doc.
- Not in the broker: I proposed building it in the broker daemon. Owner: *"this will not be done in the broker adapter - it must be broker agnostic so it needs to be a seperate toolset."* It lives in `aitrader/control/` and reaches the broker only through the daemon's HTTP surface.
- Why two tiers: a model per decision is too slow for small caps in the pre-market (his words: "the execution speed").
- Chosen by him via AskUserQuestion, 2026-11-27: hosting = stateless stdio shim + long-lived service (the broker's split), not a thread inside the MCP process; tool shape = one tool per task kind (`watch`, `enter`, `manage`, `flatten`); first user = a new `smallcaps` instance only, home `~/smallcaps`, "the same setup that aitrader has". The futures trader keeps its tools and prompt untouched.
- He asked whether the design could serve "any type of trading": yes by construction, and it must stay so. Nothing in the control plane may know what it trades.
- Why: CLAUDE.md §2 forbids code that decides; the control plane is allowed only as an executor: the "executor test" (owner-approved text, 2.10.0): could this code ever produce a different action than the one the agent wrote? It may withhold and must say why; it never substitutes.
- Apply: for anything added to `aitrader/control/`, apply the executor test to each line. A default stop, size or price, a retry at another price, a choice between tasks, a built-in setup: each belongs to the model as a required field, or is a refusal. Design: `docs/control.md`.
