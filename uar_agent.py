"""Quarterly user access review agent.

Three phases: execute (deterministic Python tools), narrate (model),
package (deterministic evidence bundle). The model never computes a number.
"""

import csv
import hashlib
import json
import os
import subprocess
import sys
import tarfile
from datetime import datetime
from pathlib import Path

import anthropic
from dotenv import load_dotenv

load_dotenv(override=True)

MODEL = "claude-sonnet-5"
TOOLS_DIR = Path(__file__).parent / "tools"

SCRIPTS = {
    "run_access_reconciliation": "1_access_reconciliation.py",
    "run_expiration_checker": "4_expiration_checker.py",
}

client = anthropic.Anthropic()

TOOLS = [
    {
        "name": "run_access_reconciliation",
        "description": (
            "Runs 1_access_reconciliation.py. Compares a system access export "
            "against the HR active employee roster using set subtraction and "
            "writes every account with no matching HR record to a CSV. "
            "Returns the total account count, the active employee count, the "
            "exception count, and the output path. Use this to identify "
            "accounts belonging to people who are no longer employed. "
            "All counts in the result come from this tool; do not calculate them."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "system_access": {
                    "type": "string",
                    "description": "Path to the system access export CSV. Must contain a 'username' column."
                },
                "hr_roster": {
                    "type": "string",
                    "description": "Path to the HR active employee roster CSV. Must contain a 'username' column."
                },
                "output": {
                    "type": "string",
                    "description": "Path to write the exceptions CSV."
                }
            },
            "required": ["system_access", "hr_roster", "output"]
        }
    },
    {
        "name": "run_expiration_checker",
        "description": (
            "Runs 4_expiration_checker.py. Compares each access review item's "
            "due date against today and assigns it a status of OVERDUE, "
            "DUE SOON, or OK, then writes the full report to a CSV sorted by "
            "urgency. Returns the count in each status category and the output "
            "path. Use this to identify access reviews that have lapsed or are "
            "approaching their deadline. "
            "All counts in the result come from this tool; do not calculate them."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "input": {
                    "type": "string",
                    "description": "Path to the access reviews CSV. Must contain 'item', 'owner', and 'due_date' columns."
                },
                "output": {
                    "type": "string",
                    "description": "Path to write the status report CSV."
                },
                "warning_days": {
                    "type": "integer",
                    "description": "Days before the due date at which an item is flagged DUE SOON. Defaults to 45 if omitted."
                }
            },
            "required": ["input", "output"]
        }
    }
]

SCRIPTS = {
    "run_access_reconciliation": "1_access_reconciliation.py",
    "run_expiration_checker": "4_expiration_checker.py",
}


def build_command(tool_name, tool_input):
    """Turn a tool request into a command list."""
    command = [sys.executable, str(TOOLS_DIR / SCRIPTS[tool_name])]
    for key, value in tool_input.items():
        command.append("--" + key.replace("_", "-"))
        command.append(str(value))
    return command


def read_rows(path):
    """Read a CSV written by a tool and return its rows as dicts."""
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def dispatch(tool_name, tool_input):
    """Run the requested tool and return its result."""
    if tool_name not in SCRIPTS:
        return {"error": f"Unknown tool: {tool_name}"}

    command = build_command(tool_name, tool_input)
    completed = subprocess.run(command, capture_output=True, text=True)

    if completed.returncode != 0:
        return {
            "error": "Tool failed",
            "invocation": subprocess.list2cmdline(command),
            "stderr": completed.stderr.strip(),
        }

    result = {
        "invocation": subprocess.list2cmdline(command),
        "output_file": tool_input["output"],
    }

    rows = read_rows(tool_input["output"])

    if tool_name == "run_access_reconciliation":
        result["exception_count"] = len(rows)
    else:
        statuses = [row["status"] for row in rows]
        result["overdue_count"] = statuses.count("OVERDUE")
        result["due_soon_count"] = statuses.count("DUE SOON")
        result["ok_count"] = statuses.count("OK")
        result["attention_count"] = result["overdue_count"] + result["due_soon_count"]
        result["total_items"] = len(rows)

    return result

SYSTEM_PROMPT = """You are assisting with a quarterly user access review.

You have tools that read access data and return counts.

Every number you write must appear verbatim in a tool result. Do not add,
subtract, total, or otherwise derive a number from other numbers, even when
the arithmetic is trivial. If a total would be useful and no tool returned
it, say so rather than computing it.

Call the tools you need, then summarize what they found.

Write in plain text. No emoji, no bold, no headers. Short declarative
sentences. State what the tools found and what it means. Do not recommend
remediation actions unless asked."""

def start_run(period, system):
    """Create the evidence directory for one review and return its paths."""
    run_dir = Path("evidence") / f"{period}-{system}"
    os.makedirs(run_dir, exist_ok=True)
    return {
        "run_dir": run_dir,
        "period": period,
        "system": system,
        "started": datetime.now().isoformat(timespec="seconds"),
        "exceptions_csv": str(run_dir / "access_exceptions.csv"),
        "status_csv": str(run_dir / "access_review_status.csv"),
    }

def run_agent(task, max_turns=10):
    """Send a task to the model and run its tool calls until it stops."""
    messages = [{"role": "user", "content": task}]

    for turn in range(max_turns):
        response = client.messages.create(
            model=MODEL,
            max_tokens=2000,
            system=SYSTEM_PROMPT,
            tools=TOOLS,
            messages=messages,
        )

        messages.append({"role": "assistant", "content": response.content})

        if response.stop_reason != "tool_use":
            return response, messages

        tool_results = []
        for block in response.content:
            if block.type == "tool_use":
                print(f"[tool] {block.name} {block.input}")
                result = dispatch(block.name, block.input)
                tool_results.append({
                    "type": "tool_result",
                    "tool_use_id": block.id,
                    "content": json.dumps(result),
                })

        messages.append({"role": "user", "content": tool_results})

    raise RuntimeError(f"Agent did not finish within {max_turns} turns")

def sha256_file(path):
    """Return the SHA-256 hex digest of a file."""
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()

def bundle_run(run):
    """Tar the run directory into a single archive and hash it."""
    archive = Path("evidence") / f"{run['period']}-{run['system']}.tar.gz"
    with tarfile.open(archive, "w:gz") as tar:
        tar.add(run["run_dir"], arcname=run["run_dir"].name)

    digest = sha256_file(archive)
    with open(f"{archive}.sha256", "w", encoding="utf-8", newline="\n") as f:
        f.write(f"{digest}  {archive.name}\n")

    return archive

def package_run(run, response, messages, inputs):
    """Write the evidence bundle for one review run."""
    narrative = "\n".join(
        block.text for block in response.content if block.type == "text"
    )

    tool_results = []
    for message in messages:
        if isinstance(message["content"], str):
            continue
        for block in message["content"]:
            if isinstance(block, dict) and block.get("type") == "tool_result":
                tool_results.append(json.loads(block["content"]))

    manifest = {
        "period": run["period"],
        "system": run["system"],
        "started": run["started"],
        "completed": datetime.now().isoformat(timespec="seconds"),
        "model": MODEL,
        "inputs": {path: sha256_file(path) for path in inputs},
        "tool_results": tool_results,
        "narrative_generated_by_model": narrative,
    }

    with open(run["run_dir"] / "manifest.json", "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2)

    with open(run["run_dir"] / "messages.json", "w", encoding="utf-8") as f:
        json.dump(messages, f, indent=2, default=str)

    outputs = sorted(
        p for p in run["run_dir"].iterdir() if p.name != "SHA256SUMS.txt"
    )
    lines = [f"{sha256_file(p)}  {p.name}" for p in outputs]

    with open(run["run_dir"] / "SHA256SUMS.txt", "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")

    return manifest


if __name__ == "__main__":
    run = start_run("2026Q3", "erp")

    inputs = [
        r"C:\Projects\GRC Engineering Projects\system_access.csv",
        r"C:\Projects\GRC Engineering Projects\hr_active_employees.csv",
        r"C:\Projects\GRC Engineering Projects\access_reviews.csv",
    ]

    response, messages = run_agent(
        "Perform the 2026Q3 access review for the ERP system.\n\n"
        f"System access export: {inputs[0]}\n"
        f"HR roster: {inputs[1]}\n"
        f"Access review schedule: {inputs[2]}\n\n"
        f"Write the reconciliation output to {run['exceptions_csv']}\n"
        f"Write the expiration output to {run['status_csv']}\n\n"
        "Summarize what both checks found."
    )

    print()
    for block in response.content:
        if block.type == "text":
            print(block.text)

    package_run(run, response, messages, inputs)
    archive = bundle_run(run)
    print(f"\nBundle: {archive}")