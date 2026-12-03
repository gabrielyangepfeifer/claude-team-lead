#!/usr/bin/env python3
"""Send one task to Gemini 4 Hydrogen through the Antigravity CLI (agy) and print its answer.

Modes:
  read   Antigravity plan mode: Gemini may read files and think, but file edits and shell
         commands are blocked (headless runs cannot approve them). Use for research,
         review, second opinions and plans.
  build  Antigravity's default mode in --dir: Gemini can edit files AND run
         shell commands there without asking. Only point it at a scratch copy or a git
         worktree, and review its diff before keeping anything.

--dangerously-skip-permissions is never passed.

Examples:
  ask_gemini.py --mode read --effort high --dir ./my-project --prompt-file /tmp/task.md
  ask_gemini.py --mode build --effort medium --dir /tmp/wt-gemini --prompt "Add tests for ..."

Prints a JSON object: {ok, status, response, needs_help, help_request, denied_actions, conversation_id, seconds, log}
Exit 0 when Gemini finished with status SUCCESS, 1 otherwise.
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

EFFORTS = ("low", "medium", "high", "xhigh")
MODES = ("read", "build")


def model_for(effort: str) -> str:
    return f"gemini-4-hydrogen-{effort}"


def build_command(agy: str, mode: str, effort: str, prompt: str, timeout_s: int,
                  conversation: str | None = None) -> list[str]:
    if mode not in MODES:
        raise ValueError(f"mode must be one of {MODES}")
    if effort not in EFFORTS:
        raise ValueError(f"effort must be one of {EFFORTS}")
    cmd = [agy, "--model", model_for(effort), "--output-format", "json",
           "--print-timeout", f"{timeout_s}s"]
    if mode == "read":
        cmd += ["--mode", "plan"]
    if conversation:
        cmd += ["--conversation", conversation]
    # --print=<text> keeps a prompt that starts with "-" from being read as a flag
    cmd.append("--print=" + prompt)
    return cmd


def help_request(response: str):
    """Text of a real NEEDS_HELP: marker, or None.

    Counts only when a line starts with the marker within the last 15 non-empty
    lines and the reply does not end with a DONE: line. Quoted mentions elsewhere
    in the text are ignored.
    """
    lines = [ln for ln in (response or "").splitlines() if ln.strip()]
    if not lines or lines[-1].strip().startswith("DONE:"):
        return None
    tail = lines[-15:]
    for i in range(len(tail) - 1, -1, -1):
        st = tail[i].strip()
        if st.startswith("NEEDS_HELP:"):
            text = "\n".join([st[len("NEEDS_HELP:"):]] + tail[i + 1:]).strip()
            return text or "(no details given)"
    return None


def parse_output(stdout: str) -> dict:
    """agy prints one JSON object, sometimes after a warning line. Take the last JSON line."""
    for line in reversed(stdout.strip().splitlines()):
        line = line.strip()
        if line.startswith("{"):
            try:
                return json.loads(line)
            except json.JSONDecodeError:
                continue
    return {}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--mode", choices=MODES, default="read")
    ap.add_argument("--effort", choices=EFFORTS, default="medium")
    ap.add_argument("--dir", required=True, help="working directory Gemini runs in")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--prompt", help="task text")
    g.add_argument("--prompt-file", help="file holding the task text")
    ap.add_argument("--timeout", type=int, default=900, help="seconds (default 900)")
    ap.add_argument("--conversation", help="continue an earlier Gemini conversation id")
    ap.add_argument("--log-dir", default=os.path.expanduser("~/.cache/team-lead"))
    a = ap.parse_args(argv)

    agy = os.environ.get("AGY_BIN") or shutil.which("agy")
    if not agy:
        print("error: Antigravity CLI 'agy' not found on PATH", file=sys.stderr)
        return 1
    workdir = Path(a.dir).expanduser()
    if not workdir.is_dir():
        print(f"error: --dir {workdir} is not a directory", file=sys.stderr)
        return 1
    prompt = a.prompt if a.prompt is not None else Path(a.prompt_file).expanduser().read_text()
    if not prompt.strip():
        print("error: empty prompt", file=sys.stderr)
        return 1
    if a.mode == "build" and workdir.resolve() == Path.home().resolve():
        print("error: build mode in the home directory is refused; use a scratch copy or worktree", file=sys.stderr)
        return 1

    cmd = build_command(agy, a.mode, a.effort, prompt, a.timeout, a.conversation)
    t0 = time.time()
    try:
        p = subprocess.run(cmd, cwd=workdir, capture_output=True, text=True, timeout=a.timeout + 60)
        out, err, code = p.stdout, p.stderr, p.returncode
    except subprocess.TimeoutExpired as e:
        out, err, code = (e.stdout or ""), (e.stderr or ""), 124
        out = out.decode() if isinstance(out, bytes) else out
        err = err.decode() if isinstance(err, bytes) else err
        err = (err + "\ntimed out").strip()
    data = parse_output(out)

    log_dir = Path(a.log_dir)
    log_dir.mkdir(parents=True, exist_ok=True)
    log = log_dir / f"gemini_{time.strftime('%Y%m%d_%H%M%S')}_{os.getpid()}.json"
    log.write_text(json.dumps({"cmd": cmd[:-1] + ["--print=<prompt>"], "dir": str(workdir), "mode": a.mode,
                               "prompt": prompt, "exit": code, "stdout": out, "stderr": err}, indent=1))

    help_text = help_request(data.get("response", ""))
    result = {
        "ok": data.get("status") == "SUCCESS",
        "status": data.get("status") or f"no JSON (exit {code})",
        "response": data.get("response", ""),
        "needs_help": help_text is not None,
        "help_request": help_text,
        "denied_actions": data.get("denied_actions", []),
        "conversation_id": data.get("conversation_id"),
        "seconds": round(time.time() - t0, 1),
        "log": str(log),
    }
    if not data:
        result["error"] = (err or out)[-2000:]
    print(json.dumps(result, indent=1))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
