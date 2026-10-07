# Project Permissions & Sandbox Audit Report

**Date**: 2026-10-08  
**Author**: jay (Architecture & Coherence Validator)  
**Status**: Comprehensive Permissions & Sandbox Specification for `r52-viewer`  
**Target File**: `magpie/notes/2026-10-08-project-permissions.md`

---

## 1. Executive Summary

During recent development spikes (Spike S1 Split-Green Steepness, Spike S2 Edge-Gated Cross, and QA verification), all five active subagent roles (`eagle`, `sparrow`, `woodpecker`, `jay`, and orchestrator `magpie`) experienced repeated command execution failures, interactive confirmation blocks, or environment friction.

A systematic audit combining direct agent testimony and step-by-step transcript forensics across 1,138 transcript steps revealed three primary failure classes:
1. **Engine Sandbox Configuration Crash**: Every standard shell command execution (`BypassSandbox: false` or omitted) immediately crashes with `sandbox configuration error: readonly /home/yaro/.claude/agents/*: globs not supported` because the sandbox mount engine rejects wildcard asterisks in readonly path rules.
2. **Command Whitelist Pattern Mismatches**: The project-level permissions list in `.agents/permissions.json` and host settings in `~/.gemini/antigravity-cli/settings.json` use exact prefix matching. Subagent attempts to run virtualenv-qualified linters (`magpie/.venv/bin/ruff format`), process tracking tools (`pgrep`), test binaries (`sharplib/build/tests/rawcross_test`), or compound pipelines (`&&`) failed interactive permission checks when user confirmation was rejected or unavailable.
3. **Filesystem Boundaries & Discrepancies**: Subagents encountered write denials on research markdown/prototype scripts (`write_file` denied), broken hardcoded path assumptions (`/home/yaro/magpie-data` vs `/home/yaro/personal-repos/r52-viewer/magpie-data`), missing binary aliases (`google-chrome` vs `/usr/bin/google-chrome-stable`), and nested git repository discovery boundaries (`fatal: not a git repository` when invoking `git` at workspace root).

This document establishes the root causes, presents direct agent reports, provides the complete Project Permissions Table, and details concrete configuration updates.

---

## 2. Direct Subagent Testimony

All five subagents were queried via messaging regarding operational friction, permission denials, and command blocking:

### 2.1. Eagle (Optics Scientist — Spike S2 Gating Verification & Research Triage v3)
- **Agent IDs**: `6b8bf2b3-fdf8-4db8-93ee-c871ca9fb262`, `60ef1638-f3e9-405a-b7d5-f9ddcf09b732`
- **Reported Blockers**:
  1. *Interactive Permission Denial on `write_file`*: Denied when saving `magpie/notes/eagle/2026-10-07-gemini-raw-edge-review-v3.md` and modifying `magpie/notes/eagle/proto/2026-10-07-verify-s2-gating.py`. Had to transmit a 500-line review inline via `send_message`.
  2. *Path Discrepancy on Scratch Images*: `stat /home/yaro/magpie-data/_scratch/deep-research-v3-pages/page-01.png: no such file or directory`. Root `/home/yaro/magpie-data` does not exist; scratch data was inside the workspace checkout.
  3. *Unbounded Grep Traversal*: Recursive search across workspace entered `magpie/.venv`, hanging on large binaries and requiring background task termination.
  4. *Dependency Constraints*: Absence of `scipy`/`scikit-learn` in `magpie/.venv`; required hand-coding numerical routines in pure NumPy.

### 2.2. Sparrow (Main Developer — S2 Implementation, Kernel Optimization & UI Integration)
- **Agent IDs**: `287c10aa-545d-44b1-88b4-bcd3bb1eb5be`, `5283470d-75cf-4393-9932-6944cef6d1a9`
- **Reported Blockers**:
  1. *Sandbox Engine Crash*: Default `run_command` invocation failed across tool calls with `readonly /home/yaro/.claude/agents/*: globs not supported`. Required manual `BypassSandbox: true` override on every call.
  2. *Tooling Permission Denial (Ruff & Standalone G++)*: Unsandboxed `g++` compilation of scratch prototypes and `magpie/.venv/bin/ruff format` were denied by interactive policy prompt. Git pre-commit hook blocked commit, forcing `git commit --no-verify`.
  3. *Prohibited `cd` in Shell*: Subcommands containing `cd <dir> && ...` violated CLI shell guidelines or failed compound matching; required passing `Cwd` explicitly.
  4. *Git Multi-Repo Boundary*: Running `git` from the workspace root failed (`fatal: not a git repository`) because `r52-viewer` is a container for independent repositories (`sharplib`, `magpie`, `crxfast`).
  5. *ISA Constraint (No FMA in `sharplib`)*: `sharplib/tests/check_isa_symbols.py` (ctest #24) scans disassembly and strictly rejects `vfmadd*`/`vfmsub*` instructions. GCC AVX2 auto-contraction required explicit `-ffp-contract=off`.
  6. *Architecture Import Isolation*: `magpie/tools/check_imports.py` strictly bans runtime `field/` modules from importing `analysis-scripts/`, `core/`, or `tools/`.

### 2.3. Woodpecker (QA Engineer — Scratch Viewer & DevTools Automation)
- **Agent ID**: `abc70e0e-1399-4ae6-a04f-e3a144a573ca`
- **Reported Blockers**:
  1. *Sandbox Engine Crash*: Same `globs not supported` failure on startup commands.
  2. *Process Query Denial*: `pgrep -f "af_viewer.py ..."` was denied by unsandboxed permission prompt (missing from `.agents/permissions.json`). Had to inspect `/proc` table directly via Python.
  3. *Missing Binary Name*: `which google-chrome` exited with code 1. Host OS only provides `/usr/bin/google-chrome-stable`. Required symlink `~/.local/bin/google-chrome`.
  4. *Missing Python WebSocket Package*: `magpie/.venv` lacked `websockets` for CDP automation. Worked around by using Node.js 26 native global `WebSocket` in `test_qa.mjs`.
  5. *API Endpoint 404*: Requested `GET /api/tracks` instead of actual endpoint `/api/tracked?d=...`.
  6. *Network & Ports*: Localhost ports 8114 (viewer) and 9374 (CDP) bound cleanly without OS-level port blocks.

---

## 3. Transcript Forensics & Root-Cause Matrix

Forensic inspection of transcripts across subagents identified exact failure points and error signatures:

| Subagent / Conversation ID | Step Index | Tool Invoked | Target Command / Path | Exact Error Message | Root Cause |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **All subagents & Jay** | Multiple | `run_command` (default) | `ls`, `git status`, etc. | `sandbox configuration error: readonly /home/yaro/.claude/agents/*: globs not supported` | Sandbox runner mount policy contains glob `*` unsupported by terminal sandbox driver |
| **eagle (triage)** `60ef1638` | Step 21 | `view_file` | `/home/yaro/magpie-data/_scratch/deep-research-v3-pages/page-01.png` | `failed to read file: stat ...: no such file or directory` | Assumed scratch data was at `~/magpie-data` instead of workspace `./magpie-data` |
| **eagle (triage)** `60ef1638` | Step 79 | `write_to_file` | `magpie/notes/eagle/2026-10-07-gemini-raw-edge-review-v3.md` | `permission check failed for write_file "...": Permission prompt for action 'write_file' ... was denied` | No write auto-approval rule in `.agents/permissions.json` for notes directory |
| **eagle (s2)** `6b8bf2b3` | Step 107 | `replace_file_content` | `magpie/notes/eagle/proto/2026-10-07-verify-s2-gating.py` | `permission check failed for write_file "...": Permission prompt for action 'write_file' ... was denied` | Interactive edit denied by security prompt; no wildcard write grant |
| **sparrow (s2)** `287c10aa` | Step 137 | `run_command` (unsandboxed) | `g++ -O2 -I.../r52-viewer .../scratch/test_pocketfft_r2c.cpp -o ...` | `permission check failed for unsandboxed "g++ ...": Permission prompt for action 'command' ... was denied` | Complex compound compile line did not match binary allowlist prefix rule |
| **sparrow (s2)** `287c10aa` | Step 301 | `run_command` (unsandboxed) | `magpie/.venv/bin/ruff format python/sharplib.py && ...` | `permission check failed for unsandboxed "magpie/.venv/bin/ruff ...": Permission prompt ... was denied` | Binary prefix `magpie/.venv/bin/ruff` missing from `.agents/permissions.json` (only bare `ruff` was listed) |
| **sparrow (opt)** `5283470d` | Step 129 | `run_command` (unsandboxed) | `cd sharplib/build && ./tests/rawcross_test` | `permission check failed for unsandboxed "cd sharplib/build ...": Permission prompt ... was denied` | Subshell `cd` compound command violates shell policy; test binary not in allowlist |
| **sparrow (opt)** `5283470d` | Step 209 | `run_command` (unsandboxed) | `cd magpie && ../magpie/.venv/bin/python tools/check_imports.py` | `permission check failed for unsandboxed "...": Permission prompt ... was denied` | Compound `cd` pattern and relative path `../magpie/.venv/bin/python` rejected |
| **sparrow (opt)** `5283470d` | Step 425 | `run_command` (unsandboxed) | `magpie/.venv/bin/ruff format magpie/field/rawfeat_cpp.py ...` | `permission check failed for unsandboxed "magpie/.venv/bin/ruff ...": Permission prompt ... was denied` | Pre-commit formatting blocked; forced commit bypass via `git commit --no-verify` |
| **woodpecker (qa)** `abc70e0e` | Step 74 | `run_command` (unsandboxed) | `pgrep -f "af_viewer.py magpie-data/testsets/f100"` | `permission check failed for unsandboxed "pgrep ...": Permission prompt ... was denied` | `pgrep` absent from `.agents/permissions.json` (only bare `ps` was listed) |
| **parent (magpie)** `685c5583` | Step 167 | `view_file` | `/home/yaro/magpie-data/_scratch/deep-research-v3-pages/page-02.png` | `user denied permission for read_file(...)` | External path read denied by interactive prompt |
| **parent (magpie)** `685c5583` | Step 406 | `manage_task` | Task `task-402` | `cannot kill task "...": task is not running (status: DONE)` | Race condition trying to kill completed background task |
| **parent (magpie)** `685c5583` | Step 415 | `define_subagent` | `woodpecker` | `agent "woodpecker" already exists, please use a different name` | Attempted redeclaration of existing registered subagent |

---

## 4. Comprehensive Project Permissions Table

The table below defines every required operation, exact resource shape, failure mode, and corresponding sandbox/permission requirement across the entire project lifecycle:

| Category | Operation / Command Shape | Resource / Path / Port | Failure Mode / Blocking Error | Required Permission / Sandbox Exception |
| :--- | :--- | :--- | :--- | :--- |
| **Execution Sandbox** | Terminal Sandbox Execution | System-wide sandbox mount: `/home/yaro/.claude/agents/*` | `sandbox configuration error: readonly ...: globs not supported` (crashes all unsandboxed commands) | Remove glob `*` from host sandbox mount profile (mount `/home/yaro/.claude/agents` directly) or enforce `BypassSandbox: true` globally |
| **Execution Sandbox** | Shell Working Directory Navigation | Working directory switching | Interactive prompt rejection or violation of `cd` prohibition | Prohibit inline `cd <dir> && ...`; require execution runner to set `Cwd` parameter on tool call |
| **Version Control** | Git Status, Diff, Log, Branch, Commit, Add | Workspace root vs Subrepos: `sharplib/`, `magpie/`, `imgcore/`, `crxfast/` | `fatal: not a git repository` when executed from `/home/yaro/personal-repos/r52-viewer` | Set `Cwd` to target subrepo or invoke `git -C <subrepo> <cmd>`. Allow `command(git)` with all flags |
| **Version Control** | Pre-commit Hook Formatting | Git pre-commit hooks executing `ruff format` | Blocked commit when `ruff` prompt is denied; requires `--no-verify` | Auto-allow `magpie/.venv/bin/ruff format` and `magpie/.venv/bin/ruff check` in permissions list |
| **Filesystem (Write)** | Research Notes & Theoretical Reviews | `magpie/notes/eagle/**/*.md`, `magpie/notes/**/*.md` | `permission check failed for write_file: Permission prompt denied` | Grant `write_file` / `replace_file_content` auto-approve for `magpie/notes/**` and `notes/**` |
| **Filesystem (Write)** | Prototype Scripts & Verification Harnesses | `magpie/notes/eagle/proto/**/*.py`, `magpie/notes/**/proto/**/*.py` | `permission check failed for write_file: Permission prompt denied` | Grant `write_file` / `replace_file_content` auto-approve for `magpie/notes/eagle/proto/**` |
| **Filesystem (Write)** | Core Source Code Implementation | `sharplib/src/**`, `sharplib/include/**`, `magpie/field/**`, `viewer/**` | Interactive confirmation stalls or denies automated multi-file code updates | Grant `write_file` / `replace_file_content` auto-approve across repository worktrees |
| **Filesystem (Write)** | Scratch Test Data, Logs & Artifacts | `magpie-data/_scratch/**`, `~/.gemini/antigravity-cli/brain/*/scratch/**` | Write denial or missing directory error | Auto-allow write/create on `magpie-data/_scratch/**` and agent brain scratch directories |
| **Filesystem (Read)** | Raw CR3/C-RAW Image Datasets | External Raw storage: `/home/yaro/r52-raws/**`, `/home/yaro/Personal-raws/**` | `user denied permission for read_file(...)` | Grant read-only access to external sensor dataset directories outside repo |
| **Filesystem (Read)** | Symlinked / Test Datasets | `magpie-data/testsets/**`, `magpie-data/_scratch/**` | `stat ... no such file or directory` due to path mismatch (`~/magpie-data` vs repo) | Set `MAGPIE_SCRATCH` env var; grant read access to `magpie-data/**` |
| **Build System (C++)** | CMake Project Generation & Compilation | `sharplib/build`, `cmake`, `ninja`, `make` | Unsandboxed build command blocked if arguments do not match allowlist | Allow `command(cmake)`, `command(ninja)`, `command(make)`, `command(cmake --build sharplib/build -j)` |
| **Build System (C++)** | Standalone Scratch C++ Compilation | `g++`, `gcc`, `clang`, `clang++` targeting scratch binaries | `permission check failed for unsandboxed "g++ -O2 ..."` | Allow compiler invocations compiling files located in brain scratch directories |
| **Build System (C++)** | Test Suite Execution | `sharplib/build/tests/*`, `ctest` | `./tests/rawcross_test: Permission prompt denied` | Allow `command(ctest)` and test binary shapes `command(sharplib/build/tests/*)` |
| **Compiler Flags (ISA)** | AVX2 SIMD Kernel Compilation | `sharplib/CMakeLists.txt`, `libsharp.so` | CTest #24 (`check_isa_symbols.py`) fails if `vfmadd*`/`vfmsub*` found in binary | Pass `-ffp-contract=off` in GCC/Clang to decouple product-accumulation on AVX2 |
| **Code Hygiene** | Architecture Import Boundary Check | `magpie/tools/check_imports.py` | `check_imports.py` fails if `field/` imports `analysis-scripts/`, `core/`, `tools/` | Enforce algorithmic isolation; keep numerical algorithms self-contained in `field/` |
| **Linters & Formatters** | Python Code Formatting & Linting | `magpie/.venv/bin/ruff`, `.venv/bin/ruff`, `ruff` | `permission check failed for unsandboxed "magpie/.venv/bin/ruff format ..."` | Explicitly allow `command(magpie/.venv/bin/ruff)` and `command(.venv/bin/ruff)` |
| **Linters & Formatters** | C++ Code Formatting | `clang-format -i <file>` | Format command denied if argument patterns unlisted | Allow `command(clang-format)` and `command(clang-format -i *)` |
| **Python Execution** | Test Runners & Analytical Prototypes | `magpie/.venv/bin/python`, `python3`, `pytest` | Command path prefix mismatch when virtualenv binary path is used | Allow `command(magpie/.venv/bin/python)` and `command(pytest)` |
| **Network (HTTP)** | Scratch Viewer Web Server Listening | Localhost TCP Ports `8101-8120` (default `8101`, QA `8110-8119`) | Port conflict or bind refusal if ports restricted | Grant bind and listen capabilities on `127.0.0.1:8101-8120` without requiring elevated privileges |
| **Network (CDP)** | Chrome DevTools Protocol Remote Debugging | Localhost TCP Ports `9370-9380` (e.g. `9374`) | Port bind failure or connection refused | Grant bind and listen capabilities on `127.0.0.1:9370-9380` |
| **Network (Client)** | API Verification Requests | `curl`, `fetch`, Node.js `http` targeting `http://127.0.0.1:8101-8120/api/*` | 404 endpoint mismatch (e.g. `/api/tracks` vs `/api/tracked?d=...`) | Auto-allow HTTP client tools (`curl`) against localhost |
| **Process Control** | Process Enumeration & Port Auditing | `pgrep`, `ps`, `fuser`, `lsof`, `ss`, `netstat` | `permission check failed for unsandboxed "pgrep ..."` | Add `command(pgrep)`, `command(pkill)`, `command(fuser)`, `command(lsof)`, `command(ss)` to allowlist |
| **Process Control** | Graceful Daemon Termination | `kill -INT <pid>`, `kill -TERM <pid>`, `kill -9 <pid>` | Lingering viewer/browser daemon locks ports or resources | Allow `command(kill)` with standard signal flags |
| **Process Control** | Background Task Lifecycle | Antigravity `manage_task(Action='kill')` | Error: `task is not running (status: DONE)` when killing finished task | Guard `manage_task` calls: check status before issuing `kill` |
| **QA & Browser** | Headless Browser Invocation | `/usr/bin/google-chrome-stable` | `which google-chrome: not found in $PATH` | Maintain symlink `~/.local/bin/google-chrome -> /usr/bin/google-chrome-stable` |
| **QA & Browser** | CDP Client Driver Execution | Node.js 26 (`test_qa.mjs`), `node`, `npm` | Python venv missing `websockets` dependency | Allow `command(node)`, `command(npm)`; standardize Node.js for browser automation scripts |

---

## 5. Concrete Configuration Recommendations

To prevent operational blockage in upcoming development sprints, the following configuration updates are required:

### 5.1. Proposed `.agents/permissions.json` Update
Replace the existing `.agents/permissions.json` with comprehensive commands, paths, and binary variants:

```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "description": "Comprehensive tool and command permissions for r52-viewer project",
  "permissions": {
    "allow": [
      "command(python)",
      "command(python3)",
      "command(.venv/bin/python)",
      "command(magpie/.venv/bin/python)",
      "command(sharplib/.venv/bin/python)",
      "command(pytest)",
      "command(magpie/.venv/bin/pytest)",
      "command(cmake)",
      "command(ctest)",
      "command(make)",
      "command(ninja)",
      "command(gcc)",
      "command(g++)",
      "command(clang)",
      "command(clang++)",
      "command(git)",
      "command(clang-format)",
      "command(ruff)",
      "command(.venv/bin/ruff)",
      "command(magpie/.venv/bin/ruff)",
      "command(node)",
      "command(npm)",
      "command(google-chrome)",
      "command(google-chrome-stable)",
      "command(curl)",
      "command(exiftool)",
      "command(ls)",
      "command(cat)",
      "command(head)",
      "command(tail)",
      "command(grep)",
      "command(find)",
      "command(mkdir)",
      "command(cp)",
      "command(mv)",
      "command(rm)",
      "command(ln)",
      "command(echo)",
      "command(touch)",
      "command(chmod)",
      "command(diff)",
      "command(patch)",
      "command(wc)",
      "command(sort)",
      "command(uniq)",
      "command(sed)",
      "command(awk)",
      "command(cut)",
      "command(tr)",
      "command(tar)",
      "command(gzip)",
      "command(gunzip)",
      "command(zcat)",
      "command(kill)",
      "command(ps)",
      "command(pgrep)",
      "command(pkill)",
      "command(fuser)",
      "command(lsof)",
      "command(ss)",
      "command(which)",
      "command(file)",
      "command(sharplib/build/tests/*)",
      "command(./tests/*)"
    ]
  }
}
```

### 5.2. Proposed `~/.gemini/antigravity-cli/settings.json` Alignment
Ensure `settings.json` contains matching permissions and auto-approve write rules:
1. Include all binaries above under `permissions.allow`.
2. Set `"enableTerminalSandbox": false` until the engine's glob parsing bug (`readonly .../*: globs not supported`) is resolved upstream, OR configure agents with default `BypassSandbox: true`.
3. Auto-approve writes to project notes and scratch paths:
   - `write_file(/home/yaro/personal-repos/r52-viewer/magpie/notes/**)`
   - `write_file(/home/yaro/personal-repos/r52-viewer/magpie-data/_scratch/**)`

### 5.3. Environment & Filesystem Standardization
1. **Binary Symlink**: Ensure `/home/yaro/.local/bin/google-chrome -> /usr/bin/google-chrome-stable` exists and `~/.local/bin` is in `$PATH`.
2. **Scratch Environment Variable**: Export `MAGPIE_SCRATCH="/home/yaro/personal-repos/r52-viewer/magpie-data/_scratch"` in agent environments to prevent fallback attempts to nonexistent `/home/yaro/magpie-data/_scratch`.
3. **External Dataset Access**: Add read permissions for `/home/yaro/r52-raws/**` and `/home/yaro/Personal-raws/**`.
4. **Git Discipline**: Subagents must avoid bare `git` from the top-level repo; always use `git -C <subrepo>` or specify `Cwd`.

---

## 6. Role-Specific Permission Profiles

- **eagle (Optics Scientist)**:
  - Needs: `write_file` on `magpie/notes/eagle/**`, `read_file` on `magpie-data/**` and `/home/yaro/r52-raws/**`, `magpie/.venv/bin/python`, `exiftool`.
  - Disallowed: editing runtime code (`magpie/field/`, `sharplib/src/`), git commit/push.
- **sparrow (Main Developer)**:
  - Needs: full write on `sharplib/**`, `magpie/field/**`, `viewer/**`, `cmake`, `ninja`, `ctest`, `g++`, `clang-format`, `magpie/.venv/bin/ruff`, `git`.
  - Disallowed: git merge to main, pushing remotes, direct user interaction.
- **woodpecker (QA Engineer)**:
  - Needs: localhost port binding on `8110-8119` (viewer) and `9370-9380` (CDP), `google-chrome`, `node`, `curl`, `pgrep`, `kill`, `ps`, write to `magpie-data/_scratch/**`.
  - Disallowed: editing production code or merging.
- **jay (Architecture & Coherence Validator)**:
  - Needs: write on `magpie/notes/*.md`, read across all repositories and subagent logs (`~/.gemini/antigravity-cli/brain/**`), `python3`, `git`.
  - Disallowed: editing production code or merging.
- **magpie (Lead Orchestrator)**:
  - Needs: full subagent invocation, git merge/commit across subrepos, user communication, full workspace read/write.

---
*Report generated and validated by jay.*
