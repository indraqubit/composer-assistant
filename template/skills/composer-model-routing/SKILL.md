---
name: "composer-model-routing"
description: "Use in composer-assistant film-scoring work: the main session decides and writes, scripts measure first, subagents only for large reads or independent checks, with write bounds and an evidence log."
---

# Composer assistant: model routing

Route by **cost of being wrong + need for judgment**, not by task size. Do not ask the composer per task.

## 1. Who does what

| Who | Does | Does not |
|---|---|---|
| **Main session** (the strongest model you have) | talk with the composer, all music decisions are the composer's but you prepare them, every write (STATE.md, REAPER edits, ReaScript, code), reviewing subagent reports, commits | hand off writes |
| **Subagent** (cheaper model) | reads/measurements with large output (long item lists, .RPP diffs, loudness scans), docs audits, running tests, tidying text whose content is already decided | decide, write STATE.md, change REAPER, publish, download, commit |

The main-session model never switches by itself; only the composer changes it.

## 2. Order of preference
1. **Script or hook first.** A measurement that can be deterministic (parse the .RPP, diff two saves, compute TCs, check copies) becomes a script whose output is a few lines, run in the main session. Recurring checks go into the pre-commit hook. No model reads the raw data.
2. **Subagent** only when its reading is much larger than its fixed cost (measured once at about 60k tokens per spawn) or an independent check is wanted. A mid-tier model for multi-step parsing, the smallest model for short mechanical jobs. Cheaper models sometimes take more steps and end up costing more: measure before assuming.
3. **Main session** for decisions, writes, review, commits. Small tasks (one status read, one grep, one ffprobe) stay in the main session.

## 3. Bounds (hard)
1. Subagents never write STATE.md, never change REAPER (bridge reads only: no transport, no edits), never publish, download, or commit.
2. All writes go through the main session: STATE.md stays the single source of truth.
3. A subagent number that drives a decision is spot-checked by the main session before it enters STATE.md as [terukur].
4. No model can hear. Labels terukur / dinyatakan / inferensi apply whichever model produced the claim.
5. Subagent prompts carry the film's standing constraints that bear on the task (genre, off-limits tracks, licences).

## 4. Subagent prompt shape
Goal in one line; inputs as absolute paths; exact commands; output format; bounds. Cold start: the subagent has none of the chat. Pass what it needs.

## 5. Evidence log (add a row per routed job; revise the rules when a job fails)

| Date | Task | Model | Result |
|---|---|---|---|
| | | | |
