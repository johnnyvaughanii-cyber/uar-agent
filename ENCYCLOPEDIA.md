# Quarterly UAR Agent — Encyclopedia

A running explanation of every component in this project. One entry per piece, written as the piece is built.

Project root: `C:\Projects\agentic_ai`

---

## 00 — What an agent actually is

An agent is a loop. That is the whole idea.

A normal API call is one round trip: you send a message, the model sends text back, done. An agent replaces that with a loop that keeps running until the model stops asking for things:

1. You send the model a message plus a list of tools it is allowed to call.
2. The model replies with either final text, or a request to call a tool.
3. If it requested a tool, your code runs the tool and sends the result back.
4. Go to step 2.

The model never executes anything. It emits a structured request — "call `run_expiration_checker` with this input" — and your Python code decides whether and how to run it. Every actual computation happens in code you wrote and can test. The model's job is routing and language.

This is why the rule for this project is that the model never computes a number. `1_access_reconciliation.py` produces the exception count. The model receives that count as a tool result and writes a sentence around it. If the model were asked to count anything itself, the number would be a generation, not a measurement, and it would not survive an audit.

**Three phases of this agent:**

| Phase | Who does it | Output |
|---|---|---|
| Execute | Deterministic Python tools | Counts, CSVs |
| Narrate | The model | Written findings referencing tool outputs |
| Package | Deterministic Python | Evidence bundle |

The model touches only the middle phase.

---

## 01 — The tool schema

**File:** `uar_agent.py`, the `TOOLS` list.
**Reference:** https://docs.claude.com/en/docs/agents-and-tools/tool-use/overview

The tool schema is the menu you hand the model. It is a Python list of dictionaries, sent with every API call. The model reads it and decides which entry, if any, applies to the task.

Each tool has three keys:

**`name`** — the identifier the model returns when it wants that tool called. Your code matches on this string to decide which function to run. It must be unique within the list.

**`description`** — natural language, read by the model, and the single most important field for behavior. This is where routing is decided. Two tools with vague descriptions get confused for each other; two tools with precise descriptions do not. Three things belong in every description:

- What the tool does mechanically
- What it returns
- When to use it

The "what it returns" clause is doing compliance work here. By stating that the tool returns the exception count, the description tells the model where numbers come from. It has no reason to produce one itself.

**`input_schema`** — JSON Schema describing the arguments. `type` is always `object` at the top level. `properties` names each argument and gives it a type and a description. `required` lists the arguments that must be present.

The model generates a JSON object matching this shape. The API validates it against the schema before the request ever reaches your code, so a malformed call is rejected upstream rather than crashing your function. The per-property `description` fields matter as much as the types — that is how the model knows `hr_roster_csv` takes the HR export and not the system export, since both are strings and the type alone cannot distinguish them.

**What the schema does not do:** it does not run anything, does not import your scripts, and does not verify the files exist. It is a description sent as data. The connection between the name `run_access_reconciliation` and the actual script is code you write next, in the dispatch layer.

---

## 02 — Why the tools take arguments

**Files:** `tools\1_access_reconciliation.py`, `tools\4_expiration_checker.py`

Both scripts originally had their filenames written directly into the code: `load_usernames("system_access.csv")`. They read whatever was in the working directory. The refactor replaced those literals with `argparse` flags.

```python
parser = argparse.ArgumentParser(description="...")
parser.add_argument("--system-access", required=True, help="...")
args = parser.parse_args()
```

`add_argument("--system-access")` defines the flag. Argparse converts the dash to an underscore for the attribute, so the value is read as `args.system_access`. `required=True` makes the script exit immediately with usage text and exit code 2 if the flag is missing, instead of failing later with a confusing `FileNotFoundError`. That clean early exit is something the dispatch layer can catch and report.

Two argument types appear here. Paths are strings and required. `--warning-days` uses `type=int, default=45`, which makes it optional — omit it and the script behaves as it did with the old `WARNING_DAYS = 45` constant. `type=int` is not optional detail: argparse hands you strings by default, and comparing an integer to the string `"45"` raises a `TypeError`.

**Note on where the literals were.** `load_usernames(filename)` never needed changing — it already took the path as a parameter. The hardcoded values were only at the *call sites*. That is the pattern for refactoring the remaining tools: find the calls, not the function definitions.

**Three reasons this had to happen before the schema was written:**

1. *The schema is a claim about the tool.* It tells the model what arguments exist and what they do. If the tool ignored those arguments and read the working directory instead, the schema would describe behavior the code does not have — and the schema is the artifact that demonstrates the model never touched a number.

2. *Scoping is the point of a UAR.* A quarterly review runs per system. With fixed paths, the ERP review and the VPN review are indistinguishable to the agent, and you would be renaming files between runs — a manual step in the middle of the automation, and ambiguous evidence about which population was actually tested.

3. *Reproducibility.* With path arguments, the invocation records what was read. That command string goes into the evidence bundle and re-runs identically a year later. With hardcoded paths, the run is only reproducible if you also know what the directory contained that day, which nobody records.

`--warning-days` carries a fourth, subtler reason. Forty-five days is a materiality decision — it defines what counts as "due soon." Hardcoded, that threshold is invisible in the invocation and can drift between runs unnoticed. As a flag, the recorded command states the threshold that was actually applied.

---

## 03 — The dispatch layer

**File:** `uar_agent.py`, the `SCRIPTS` dict and the `build_command`, `read_rows`, and `dispatch` functions.
**Reference:** https://docs.python.org/3/library/subprocess.html#subprocess.run

The model does not run anything. It emits a request — a tool name and a JSON object of arguments. Dispatch is the code that turns that request into an actual process, and it is where the "model never computes a number" rule is enforced mechanically rather than by instruction.

**`SCRIPTS`** maps schema tool names to filenames. It is also a whitelist: `dispatch` checks membership before doing anything, so a tool name the model invented cannot resolve to a file.

**`build_command`** converts the schema's property names back into command-line flags, reversing the underscore-to-dash conversion from entry 02. Keeping the schema properties aligned with the flag names means this is one mechanical `.replace()` instead of a translation table that can rot.

It returns a **list**, not a string, and this matters more than it looks:

```python
command = [sys.executable, str(TOOLS_DIR / SCRIPTS[tool_name])]
```

`subprocess.run` given a list passes each element to the process as a separate argument, with no shell involved. A path containing spaces needs no quoting, and a value the model generated cannot become a shell command. Passing a single string with `shell=True` would open that door.

`sys.executable` is the absolute path to the interpreter currently running the agent, rather than the bare word `python`. It guarantees the tool runs under the same interpreter, which becomes load-bearing the moment a virtual environment exists.

**`returncode`** is the process exit code. Zero means success; anything else means failure. Argparse returns 2 on a missing required flag, which is the clean failure designed in entry 02. On non-zero, dispatch returns an error dict containing stderr, which goes back to the model as the tool result so the failure gets reported instead of silently swallowed.

**`read_rows` is where the counts come from.** Dispatch opens the CSV the tool just wrote and counts rows in Python:

```python
result["exception_count"] = len(rows)
```

Nothing is scraped from printed text and nothing is estimated. The number in the final narrative traces to `len(rows)` against a file on disk, and `invocation` records the exact command that produced that file. That is the whole defense, in two fields.

**`subprocess.list2cmdline(command)`** builds the invocation string. The first version used `" ".join(command)`, which produced an unquoted path containing spaces — `subprocess` did not care, since it received a list, but the recorded string would not re-run if pasted into a terminal. `list2cmdline` applies Windows' own quoting rules, so the string it produces re-parses into the identical argument list. This was a real defect caught by reading the output, not a theoretical one.

---

## 04 — Secrets and the .env file

**Files:** `.env`, `.gitignore`, the `load_dotenv(override=True)` call in `uar_agent.py`

The API key is a value that varies per environment and must never be shared. That makes it the same category of problem as the hardcoded paths in entry 02, with a much worse failure mode: a key committed to a public repo gets scraped within minutes.

`.env` is a plain text file of `NAME=value` lines sitting beside the code and excluded by `.gitignore`. `load_dotenv()` reads it at runtime and injects each line into the process environment. The `anthropic` client then finds `ANTHROPIC_API_KEY` there on its own — the key never appears in source, and the whole repo can be handed to someone with no secret traveling with it.

Ordering constraint: `load_dotenv()` must run before `client = anthropic.Anthropic()`. Importing the library does not read the key; *constructing the client* does. Since the client is created at module level, the call has to be near the top of the file.

**`override=True` and the precedence trap.** By default `load_dotenv()` will not overwrite a variable that already exists in the environment. This project had a stale `ANTHROPIC_API_KEY` set at the Windows user level from an earlier setup, holding placeholder text. The file was correct, the code was correct, and every request still returned 401, because the stale variable won and `.env` was silently ignored.

The default precedence exists for a reason — in a real deployment, the platform supplies real values and `.env` is a checked-in template that should lose. On a laptop where `.env` is the single source of truth, the opposite is correct, so `override=True`.

Clearing the stale value took two steps:

```powershell
[Environment]::SetEnvironmentVariable("ANTHROPIC_API_KEY", $null, "User")
```

then a full VS Code restart. Environment changes only reach processes started afterward, and the integrated terminal inherits from the VS Code process itself, so killing the terminal is not enough.

**Diagnostic worth keeping.** To see what a process actually receives, without dotenv in the picture:

```powershell
python -c "import os; print(os.environ.get('ANTHROPIC_API_KEY', 'not set'))"
```

The same trick applies to the file on disk versus the editor buffer — reading a file's length and first characters from PowerShell catches unsaved edits, which cost time here too.

Note also that `.env` files are written with the same no-BOM method as `.gitignore` (`WriteAllText` with `UTF8Encoding($false)`). A BOM would attach to the first variable *name*, so the key gets stored under a name that looks right and does not match.

---

## 05 — The agent loop

**File:** `uar_agent.py`, `SYSTEM_PROMPT` and `run_agent`.
**Reference:** https://docs.claude.com/en/docs/agents-and-tools/tool-use/overview#handling-tool-use-and-tool-result-content-blocks

This is the loop described in entry 00, made concrete. Six mechanics carry it.

**`messages` is the whole conversation, resent every pass.** The API is stateless — it retains nothing between calls — so each request includes the full history. That list is also the audit trail: every tool request and every result sits in it, in order, and it is returned alongside the final response for exactly that reason.

**`stop_reason` is the exit condition.** It comes back as `"tool_use"` when the model wants a tool run and `"end_turn"` when it is finished. Branching on that field rather than inspecting the content is what makes the loop terminate reliably.

**`response.content` is a list of blocks, not a string.** A single response can contain a text block and one or more `tool_use` blocks. It is appended to `messages` unchanged *before* anything is dispatched, because the API requires the assistant's request to appear in history before the result answering it.

**`tool_use_id` is the pairing key.** When the model requests two tools in one turn, both results return in a single message, and the id is the only thing telling the API which result answers which request. It is copied verbatim from `block.id`.

**Tool results are sent with `"role": "user"`.** This reads oddly, since you are not the user of that message. From the API's perspective the model produced a turn and something outside it responded, so the response occupies the user slot.

**`max_turns` is a circuit breaker.** A model that misreads a tool result can request the same tool indefinitely, and the loop would run and bill without end. Ten is generous for two tools; reaching it indicates a bug, so it raises rather than returning quietly.

**The system prompt states the rule in the place the model reads.** It instructs that every figure must come from a tool result and that nothing may be calculated or inferred. This is belt and suspenders — the architecture already makes it structurally true, since dispatch computes the counts and the model only receives them — but the instruction removes any reason for the model to attempt otherwise.

**First run, verbatim result:** the model selected `run_expiration_checker`, dispatch executed it, and the summary reported 5 total, 2 OVERDUE, 2 DUE SOON, 1 OK — identical to the dispatch output from the standalone test. It also stated that the 45-day window was the default, which it knew only because the schema description said so. That is the schema doing routing work, visible in the output.

---

## 06 — Phase two: who decides what

Once both tools ran in a single task, the model started making decisions that were not its to make. Two showed up immediately in the first multi-tool run.

**It invented output filenames.** `access_exceptions_Q3_2026.csv` and `access_review_status_Q3_2026.csv` — sensible names, and unpredictable. Phase three cannot bundle a directory when it does not know what the files are called. A run that names its own artifacts cannot be packaged deterministically.

**It wrote emoji and markdown headers.** Red, yellow, and green circles against the status counts. Fine in a chat window, wrong in anything that goes to a client.

Both are the same failure: the orchestrator left a decision open, so the model filled it. The fix is `start_run`, which decides the run directory and every output path *before* the model is called, and passes them into the task:

```python
def start_run(period, system):
    run_dir = Path("evidence") / f"{period}-{system}"
    os.makedirs(run_dir, exist_ok=True)
    return {...}
```

`exist_ok=True` means re-running the same period overwrites rather than crashing. The directory name — period plus system — is the scoping argument from entry 02 showing up in the filesystem: `2026Q3-erp` and `2026Q3-vpn` are separate bundles because they tested separate populations, and the folder name says which.

Format was fixed by adding an explicit paragraph to the system prompt: plain text, no emoji, no bold, no headers, no unrequested remediation advice.

**The general principle:** anything the orchestrator does not specify, the model will decide. That is not misbehavior, it is the model filling a gap. Every gap that matters to the evidence has to be closed in code before the call, not corrected after.

---

## 07 — The arithmetic defect

The narrative from an early run ended: "4 of the 5 scheduled access reviews require attention."

No tool returned 4. The model added `overdue_count` (2) and `due_soon_count` (2).

The arithmetic was trivial and the answer was right, which is exactly what makes it worth logging. A model that will add two numbers will also subtract them, or express one as a percentage of another, and the next one may be wrong. More importantly, the claim that every figure traces to a tool becomes false the moment one figure does not — and that claim is the whole basis for handing the narrative to an assessor.

**Two fixes, both applied.**

The system prompt was too loose. It said figures must come from tool results, which the model could read as satisfied since both 2s did. Replaced with:

> Every number you write must appear verbatim in a tool result. Do not add, subtract, total, or otherwise derive a number from other numbers, even when the arithmetic is trivial.

"Verbatim" and the named operations close the reading that let it through.

Then the number was made available so it did not need deriving. One line in `dispatch`:

```python
result["attention_count"] = result["overdue_count"] + result["due_soon_count"]
```

Python computes it, the model receives it, and the sentence becomes a quote of a tool result.

**The general pattern:** when the model reaches for arithmetic, that is a signal the tool should be returning the figure. Prohibiting the derivation without supplying the number just leaves a gap the model has a reason to fill.

**And the thing that actually mattered.** After the fix, the narrative read identically to the version the model had computed. Same sentence, same number, different provenance — and no way to tell from the prose which one you were looking at.

That is the argument for phase three in one observation. The narrative can never be evidence that the rule was followed. Only the tool results can be, and until they were written to disk they existed for the length of the process and then vanished.

---

## 08 — Phase three: the evidence bundle

**File:** `uar_agent.py`, `sha256_file` and `package_run`.

One directory per run, containing everything needed to check the narrative against the data:

```
evidence\2026Q3-erp\
    access_exceptions.csv          tool output
    access_review_status.csv       tool output
    manifest.json                  structured record of the run
    messages.json                  the full conversation
    SHA256SUMS.txt                 hash of every file above
```

**`manifest.json`** holds the period and system, start and completion timestamps, the model identifier, a SHA-256 of every input file, every tool result verbatim, and the narrative. Reading it top to bottom, every number in the narrative can be traced to a `tool_results` entry above it.

The narrative key is named `narrative_generated_by_model` deliberately. Someone opening the file cold should not have to infer which field is the untrusted one.

**Input hashes** close a gap the first version had: the manifest named the files it read but not what was in them. Without a hash, a change in next quarter's numbers is indistinguishable from someone having edited the source data. The hash pins the population that was actually tested.

**`messages.json`** is the raw conversation — every tool request, every result, in order. The manifest is the readable version; this is the complete one. Keeping both means the readable artifact never has to be trusted on its own.

**`SHA256SUMS.txt`** is separate from the manifest for a structural reason: the manifest is itself an output, and a file cannot contain its own hash. It is written last, after both JSON files exist, and excludes itself from the listing.

Format is hash, two spaces, filename — what `sha256sum -c` expects — so verification is one command rather than a custom script:

```
sha256sum -c SHA256SUMS.txt
```

`newline="\n"` on that write is not optional. Windows would produce CRLF, and `sha256sum` treats the trailing carriage return as part of the filename, so every line fails to resolve.

**`sha256_file`** reads in 64KB chunks rather than loading the file into memory. `iter(lambda: f.read(65536), b"")` calls the lambda repeatedly until it returns empty bytes, which is what `read` gives at end of file. Irrelevant for a five-row CSV, load-bearing for a real access export.

**The tamper test.** Copy the manifest, append one byte, re-run the check: `manifest.json: FAILED`, the other three still `OK`. Restore, and all four pass. Same test as Week 4 of the pipeline challenge, and it is the deliverable — a passing verification alone proves nothing, because a verification that always passes looks exactly the same.

**What this is not, yet.** These hashes prove the bundle has not changed since it was written. They do not prove who wrote it or when, because anyone who edits a file can also recompute the hashes. Authenticity and timeliness need a signature over the bundle, which is the next step and connects this chain to the Cosign work from Week 4.

---

## 09 — Signing the bundle

**File:** `uar_agent.py`, `bundle_run`. Verification is manual, from PowerShell.

Entry 08 ended with a limitation: `SHA256SUMS.txt` proves the bundle has not changed since it was written, but anyone who edits a file can also recompute the hashes. Hashes give integrity and nothing else. Authenticity — who produced this — and timeliness — when — need a signature.

**Why tar first.** Cosign signs one blob. Signing four files separately produces four signatures with nothing binding them together: someone could remove a file from the set and every remaining signature would still verify. One archive, one signature, and the membership of the set is fixed.

```python
with tarfile.open(archive, "w:gz") as tar:
    tar.add(run["run_dir"], arcname=run["run_dir"].name)
```

`arcname` stores internal paths as `2026Q3-erp/manifest.json` rather than `evidence/2026Q3-erp/manifest.json`, so extraction on another machine does not recreate this project's directory layout.

`bundle_run` runs after `package_run`, because it archives what that function wrote — including `SHA256SUMS.txt`. Order is a real dependency, not a preference.

**Signing.**

```powershell
cosign sign-blob --yes evidence\2026Q3-erp.tar.gz --bundle evidence\2026Q3-erp.tar.gz.bundle
```

Keyless. Cosign generates an ephemeral key pair, proves an identity through OIDC, Fulcio issues a short-lived certificate bound to that identity, the blob is signed, and the event is recorded in Rekor, the public transparency log. The `.bundle` file holds the signature, the certificate, and the log entry. No long-lived private key exists to store, rotate, or lose.

**Local versus CI identity — an honest limitation.** In Week 4 of the pipeline challenge the signing happened inside GitHub Actions, so the certificate encoded the repository and workflow that produced it: the *pipeline* was the identity. This agent signs on a laptop, so the certificate encodes a personal email. That is a materially weaker claim — it says Johnny signed this, not this pipeline produced this — and it requires a human at a browser, which rules out scheduling. Moving the run into CI is the stated next step, and the reason it is worth doing is precisely this difference.

**Verification, and the two flags that matter.**

```powershell
cosign verify-blob evidence\2026Q3-erp.tar.gz `
  --bundle evidence\2026Q3-erp.tar.gz.bundle `
  --certificate-identity "johnnyvaughanii@gmail.com" `
  --certificate-oidc-issuer "https://accounts.google.com"
```

`--certificate-identity` pins who the certificate must belong to. Without it, any valid Sigstore signature from anyone on earth passes, which verifies nothing. `--certificate-oidc-issuer` pins which provider vouched for that identity, so the same email registered at a different provider cannot be used to sign as you.

This was demonstrated by accident. The first verification asserted the GitHub issuer, and Cosign refused:

> expected issuer value "https://github.com/login/oauth", got "https://accounts.google.com"

Google had been selected during the device flow. The flag rejected a signature that did not match the claim made about it — which is the entire function of the flag, visible in a real failure rather than in a description.

**Device flow.** Cosign could not open a browser directly and fell back to printing a URL and a verification code, valid for 300 seconds. It polls while waiting; it is not hung. If the window expires, Ctrl+C and re-run for a fresh code.

**Note on the transparency log.** Rekor is public and permanent, and the entry contains the email authenticated with. That is the mechanism functioning as intended — public verifiability is what lets someone check the signature without trusting the signer — but it is a real disclosure, and the address should be chosen deliberately.

**The tamper test.** Copy the archive, append one byte, verify against the original bundle. It fails on signature mismatch, because the signature was computed over the original bytes. Verify the untampered archive and it returns `Verified OK`.

Both results together are the deliverable. A passing verification on its own proves nothing, since a verification that always passes looks identical.

---

## 10 — Where this stands

**Working end to end:**

| Phase | Mechanism | Artifact |
|---|---|---|
| Execute | `subprocess` against argparse tools | Two CSVs |
| Narrate | Model, constrained by system prompt | `narrative_generated_by_model` |
| Package | `package_run`, `bundle_run` | manifest, messages, SHA256SUMS, signed tarball |

Every number in the narrative traces to a tool result recorded in the manifest. Every file in the bundle is hashed. The bundle is signed and the signature has been verified and shown to fail on a one-byte change.

**Honest limitations, for the case study and for interviews:**

- Runs on synthetic data. Not used in a live engagement, not peer-reviewed.
- Signed locally, so the certificate identity is a person, not a pipeline. Week 4's CI signing is the stronger pattern and has not been applied here yet.
- Two tools of the ten in the toolkit. The other eight still have hardcoded paths.
- No tests. The tools were verified by reading their output, which is the same gap the Python curriculum addresses next with pytest.
- The narrative is model-generated prose and needs a human read before it goes anywhere. Nothing in the pipeline checks it for sense, only for provenance.

**Next steps, in order of value:**

1. Move the run into GitHub Actions and sign with the workflow identity.
2. pytest against an answer key for both tools.
3. Refactor the remaining eight tools to accept arguments, using entry 02 as the template.

---

## 11 — Making the tools testable

Both tools originally ran as one straight sequence: open the file, compute, print, save, all at the top level of the script. Nothing inside them could be called on its own. The only way to use either was to run the whole thing and inspect the CSV it left behind.

That works for a person at a terminal. It is poor for testing, because a test wants to check one specific thing, and a failure that says "the script produced the wrong file" does not say whether the reading, the comparing, or the writing broke.

**The reshape.** Each tool was split into named blocks — functions — with a single job each:

| Tool | Function | Job |
|---|---|---|
| `access_reconciliation.py` | `load_usernames` | Read a CSV into a set of usernames |
| | `reconcile` | Return usernames with access but no HR record |
| | `write_exceptions` | Write the result, return how many |
| `expiration_checker.py` | `load_items` | Read a CSV into a list of items |
| | `classify` | Assign OVERDUE / DUE SOON / OK, sort by urgency |
| | `write_report` | Write the result, return how many |

Everything else — reading the command line, printing, calling the pieces in order — moved into `main()`, run only under `if __name__ == "__main__":`. That guard means a test file can borrow `reconcile` without `main()` firing, so nothing prints and no files are written just because the module was imported.

**One decision worth isolating.** `classify` takes `today` as an argument rather than looking it up itself. If the function asked the system for the current date, a test written this week would pass and the same test would fail next month as the fixture's due dates aged past the thresholds. Passing the date in means the tests give the same answer in 2030 as they do today.

**Renaming.** `1_access_reconciliation.py` and `4_expiration_checker.py` became `access_reconciliation.py` and `expiration_checker.py`. Python will not import a module whose name starts with a digit, so the original names forced a four-line `importlib` workaround in every test file. The rename reduced that to a plain `from access_reconciliation import reconcile`. Done with `git mv` so the file history follows the move rather than reading as a delete plus an unrelated new file.

**The tests.** Nine, across two files in `tests/`. pytest finds any function whose name begins with `test_` and runs it; `assert` states what must be true, and a failure prints the expected value beside what was actually produced.

Coverage worth noting:

- Reconciliation: an account with no HR record, everything matching, and an employee with no account. The third pins down what the tool deliberately ignores.
- Expiration: overdue, due soon, ok, and two boundaries — exactly at the 45-day threshold, and due today. Boundaries are where off-by-one errors live.
- Sorting order, as its own test.

**Proving the tests work.** `reconcile` was deliberately broken — the subtraction reversed — and pytest was re-run. Two of three failed. A suite that passes against broken code is worse than no suite, because it reports safety that is not there. This is the same move as the tamper test in entry 09: demonstrate the check fails when it should, not only that it passes.

The one test that still passed against the broken version compared two identical sets, so subtracting in either direction gave the same answer. No single test catches everything; the suite catches things collectively, and `test_ignores_employees_with_no_account` is the one that pins the direction down.

**What this leaves open.** `load_usernames`, `load_items`, `write_exceptions`, and `write_report` are untested — they touch the filesystem, which needs temporary files to test properly. The decision logic, which is what an auditor would question, is covered.
