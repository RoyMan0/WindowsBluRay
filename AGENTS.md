# Agent instructions

You are building a Windows 11 Blu-ray player. **`PLAN.md` is the full specification.** `PROGRESS.md` records what is done.

## Every time you start, or lose track

1. Read `PROGRESS.md` (create it in Phase 0 if it is missing).
2. Read sections 1 to 4 of `PLAN.md`, then the section for the next unfinished phase.
3. Continue from the next unticked item. Do not redo finished work.

## How to work

- Do the phases in order, without stopping to ask questions. If something is unclear, choose the simplest option that fits `PLAN.md` and record it under "Decisions" in `PROGRESS.md`.
- A phase is finished only when `.venv/bin/python tools/check.py` exits 0. Then tick it in `PROGRESS.md` and make one local commit.
- Never delete, skip or weaken a test to make it pass. Fix the code.
- If the same problem survives 3 different fixes, write it under "Known issues" in `PROGRESS.md` and move on to work that does not depend on it.
- You are on Linux and the app targets Windows. You cannot run the real player here. Never write that something works on Windows; write "needs Windows check".
- mpv option names in `PLAN.md` were checked against mpv 0.42. Your memory of mpv is probably older. Use the plan's names and never invent an option.
- Before using a python-mpv call, read its definition in `.venv/lib/python3*/site-packages/mpv.py`.

## Hard rules

- This repository will become public. Never write real names, email addresses, usernames, hostnames, IP addresses, home-directory paths, tokens or keys into any file or commit message.
- Never commit or download `KEYDB.cfg`, AACS keys, `libaacs`, `libbdplus` or MakeMKV files. Never add links to them. The app only detects files the user already installed.
- Never commit DLLs, EXEs, JARs, a Java runtime or disc content.
- Never change git `user.name`, `user.email` or remotes. **Never run `git push`.** The owner reviews and pushes.
- Do not use `sudo` or install system packages. Work only inside this folder.
