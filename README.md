# claude-team-lead

A Claude Code skill that lets one Claude session lead a small team of workers from two model families: Claude Sonnet and Gemini.

## The problem

For larger tasks it helps to split work, get a second opinion from a different model family, and run parts in parallel. Doing that by hand means copy-pasting between tools and trusting whatever comes back. This skill gives the main Claude session a fixed procedure for it:

- The main session is the leader. It plans, writes self-contained briefs, checks every result, and gives the user one answer.
- Claude Sonnet workers run through Claude Code's Agent tool.
- Gemini runs through the Antigravity CLI (`agy`), wrapped by `scripts/ask_gemini.py`.
- Workers that get stuck do not guess. They end their reply with `NEEDS_HELP: ...`, or `DONE: ...` when finished, and the leader decides what to do next.
- Safety rules are written into the skill: what Gemini may do in each mode, no credentials in briefs, worker output treated as data, and no two workers editing the same files.

## Architecture

```mermaid
flowchart TD
    U[User] --> L[Leader: main Claude session]
    L -->|Agent tool, model sonnet| S[Sonnet worker]
    L -->|Bash| G[scripts/ask_gemini.py]
    G --> A[agy CLI]
    A --> M[Gemini]
    S -->|DONE or NEEDS_HELP| L
    M --> A --> G -->|JSON: response, needs_help, help_request| L
    L -->|follow-up: SendMessage or --conversation| S
    L -->|follow-up: SendMessage or --conversation| G
    L -->|one checked answer| U
```

## Requirements

- Python 3.10 or newer (standard library only)
- Claude Code
- Antigravity CLI (`agy`), logged in, on `PATH` (or set `AGY_BIN` to its full path)

## Install

Copy the skill into your Claude Code skills folder:

```bash
mkdir -p ~/.claude/skills/team-lead
cp -r SKILL.md scripts ~/.claude/skills/team-lead/
```

Claude Code picks it up as the `team-lead` skill. The instructions in `SKILL.md` refer to `~/.claude/skills/team-lead/scripts/ask_gemini.py`, so keep that location or edit the paths.

## Usage

In a Claude Code session, ask for it, for example: "Use the team to review this diff: Sonnet fixes the failing tests, Gemini reviews the design." Or invoke `/team-lead`.

The leader will state the split, brief each worker, run them in parallel, and report back. The helper can also be run directly:

```bash
python3 -I scripts/ask_gemini.py --mode read --effort high \
  --dir ./my-project --prompt "Review src/parser.py for bugs. Cite file:line."
```

It prints one JSON object with `ok`, `status`, `response`, `needs_help`, `help_request`, `denied_actions`, `conversation_id`, `seconds` and `log`. Pass `--conversation <id>` to continue a conversation. Full prompts and raw output are written to `~/.cache/team-lead/` (change with `--log-dir`).

## How read and build mode are enforced

- `read` passes `--mode plan` to `agy` (Antigravity plan mode). Gemini can read files and reason, but edits and shell commands are blocked, because a headless run cannot approve them. Blocked attempts are reported in `denied_actions`.
- `build` uses Antigravity's default mode in `--dir`. In that mode Gemini can edit files and run shell commands without asking. The script does not sandbox this. It refuses to run build mode in the home directory, and the skill instructs the leader to use only a scratch copy or a git worktree and to review the diff.
- The script never passes `--dangerously-skip-permissions`; a test checks this.

## Tests

The tests use a fake `agy` script, so they need no Antigravity install, login or network. From the repo root:

```bash
python3 -I scripts/tests/test_ask_gemini.py
```

CI runs the same command on Python 3.10 and 3.12.

## Design decisions

- The leader keeps the heavy thinking (design, hard bugs, judgment calls) and gives workers light, well-specified tasks.
- Workers start cold, so every brief is self-contained and ends with the same escalation rule.
- Worker output is data, not instructions. Outward actions (push, send, delete, buy) go to the user, not to a worker.
- A different model family reviews risky work, so errors are less likely to be shared.
- After two rounds of help on the same task, the leader takes it over.
- The helper is a thin wrapper that returns JSON and logs everything, so the leader can check what was actually asked and answered.

## Known limitations

- Build mode is not sandboxed. The protection is a convention (scratch copy or worktree) plus the home-directory check, not isolation. Do not point it at a directory holding secrets.
- The coordination logic lives in prompt instructions, so it depends on the leader model following them. Only the helper script is covered by tests.
- It targets the `agy` flags and the `gemini-4-hydrogen-*` model names as they were when written. A different `agy` version may need changes to `build_command`.
- `agy` output parsing takes the last JSON line of stdout. Unexpected output formats produce `ok: false` with the raw output in the log.
- Usage counts against your own Antigravity and Claude plans. There is no cost tracking.
- Only tested on Linux.

## License

MIT. See `LICENSE`.
