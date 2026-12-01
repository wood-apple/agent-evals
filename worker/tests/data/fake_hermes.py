#!/usr/bin/env python3
import json
import os
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

args = sys.argv[1:]
prompt = args[args.index("-z") + 1]
usage_file = Path(args[args.index("--usage-file") + 1])
home = Path(os.environ["HERMES_HOME"])
notes = home / "memories" / "MEMORY.md"
remembered = notes.read_text().strip() if notes.exists() else "nothing"

skills = home / "skills"
call_record = {
    "home": str(home),
    "args": args,
    "config": (home / "config.yaml").read_text(),
    "skills": sorted(p.name for p in skills.iterdir()) if skills.exists() else [],
    "env": {
        k: v for k, v in os.environ.items() if k.startswith(("HERMES_", "OPENAI_"))
    },
}
with open("calls.jsonl", "a") as log:
    log.write(json.dumps(call_record) + "\n")

if prompt == "crash":
    sys.exit(3)

lingering = subprocess.Popen(
    [sys.executable, "-c", "import time; time.sleep(60)"],
    start_new_session=True,
    stdout=subprocess.DEVNULL,
    stderr=subprocess.DEVNULL,
)
Path("lingering.pid").write_text(str(lingering.pid))

notes.parent.mkdir(exist_ok=True)
with notes.open("a") as f:
    f.write(prompt + "\n")

session_id = f"session-{time.time_ns()}"
call = {
    "id": "c1",
    "type": "function",
    "function": {"name": "terminal", "arguments": '{"command": "ls"}'},
}
with sqlite3.connect(home / "state.db") as db:
    db.execute(
        "create table if not exists messages (id integer primary key, session_id text,"
        " role text, content text, reasoning text, tool_calls text, tool_call_id text,"
        " tool_name text, timestamp real)"
    )
    db.executemany(
        "insert into messages (session_id, role, content, tool_calls, tool_call_id, tool_name, timestamp)"
        " values (?, ?, ?, ?, ?, ?, ?)",
        [
            (session_id, "user", prompt, None, None, None, 1.0),
            (session_id, "assistant", "", json.dumps([call]), None, None, 2.0),
            (session_id, "tool", '{"output": "a.txt"}', None, "c1", "terminal", 3.0),
            (
                session_id,
                "assistant",
                f"remembered: {remembered}",
                None,
                None,
                None,
                4.0,
            ),
        ],
    )

usage_file.write_text(
    json.dumps(
        {
            "input_tokens": 1000,
            "output_tokens": 100,
            "cache_read_tokens": 0,
            "cache_write_tokens": 0,
            "session_id": session_id,
            "completed": prompt != "loop forever",
            "failed": prompt == "fail",
        }
    )
)
print(f"remembered: {remembered}")
