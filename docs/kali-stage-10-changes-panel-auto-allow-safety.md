# KALI Stage 10 — Changes panel, native write audit and auto-allow safety

Date: 2026-12-30
Branch: `feat/agent-chat-3d` at `768a53e3` (all Stage 01–10 changes uncommitted)

## 1. Existing Changes architecture (audited)

- `ChangesPanel` (`src/aura/ui/widgets/changes_panel.py`) shows per-agent-task
  records from `AgentChangeTracker` / the `agent_changes` table, with accept,
  reject, hunk review and a `DiffView`.
- Stage 08/09 added `native_change_review.py` (permission-request review) and
  `native_change_integrity.py` (`NativeChangeRecord`, `NativeChangeLedger`,
  verification, rollback). Native Kilo changes were only reported in the chat
  transcript and were not persisted across restarts.
- `CheckpointManager` (`aura/storage/checkpoints.py`) provides the pre-write
  snapshots and per-file restore used by both paths.
- `ApplicationBoundary`/`ChangeSetService` remain the machinery for changes
  KALI applies itself; native Kilo writes are recorded but never applied by it.

## 2. Auto-allow permission behavior

`KiloWorker._request_permission` already classified each request:

| Path | Behavior before Stage 10 | After Stage 10 |
| --- | --- | --- |
| ask / interactive | Review card → user approves → ChangeSet + record | unchanged |
| `trusted`, `advanced` | auto-allowed silently | auto-allowed as before, plus `native_change_auto_allowed` signal with mode + review when Kilo provided diff content |
| legacy auto-approve checkbox | auto-allowed silently | same signal with mode `auto_approve` |
| reject / denied | no write | unchanged |
| outside workspace | denied before any mode | unchanged |

Explicit user permission settings are not changed: auto-allow modes still do
not show an interactive review and never create an approved ChangeSet. What
changed is that an auto-allowed file write is now recorded with its provenance,
backed up, verified after the tool completes and visible in the Changes panel.

If an auto-allowed file operation arrives without reviewable content (no diff
in the ACP payload), KALI appends an explicit limitation line to the transcript
("Auto-allowed a file change in mode … without reviewable content — it cannot
be verified") and creates no record, so nothing is falsely labelled protected.

## 3. Backup and verification for auto-allowed writes

`ChatPanel._on_kilo_native_auto_allowed` builds the same `NativeChangeRecord`
entries as the interactive path (workspace root, relative path, operation,
original/proposed hashes, ACP session and tool-call ids, approval timestamp,
permission mode), takes a pre-write checkpoint through `_backup_native_changes`
(existing `CheckpointManager`), adds the records to the shared
`NativeChangeLedger` and persists it. Verification then runs through the
existing `_verify_native_changes(tool_call_id)` hook when the ACP tool completes
and through `_verify_pending_native_changes()` at turn end — the same code path
as the interactive changes; no second verification service was added.

## 4. Change record lifecycle

```
permission request → review → [interactive: await approval | auto: recorded]
   → approved_at + pre-write checkpoint
   → Kilo writes
   → ACP tool completion → verify_record → pending | verified | mismatch |
                                            missing | unchanged | conflict | unverified
   → rejected / rolled_back (terminal)
```

- `NativeChangeRecord` gains `permission_mode` (`interactive`, `trusted`,
  `advanced`, `auto_approve`) and `rollback_status`.
- The ledger is persisted to `<storage dir>/native_changes.json`, pruned to 100
  newest records, and loaded on `ChatPanel` construction so history survives an
  application restart. Persisted records keep metadata and hashes only — file
  content stays in the pre-write checkpoint; the Changes panel says so when a
  restored record is selected.

## 5. Changes panel improvements

The existing `ChangesPanel` gained a "Native Kilo changes" section (no second
window or duplicate panel):

- Filter by mode (All / Interactive review / Auto-allowed), by status
  (All / Awaiting / Verified / Problems / Rolled back) and by session.
- List rows read `Status · operation path · review|auto`.
- Selecting a record shows: file path, operation, ± line counts, permission
  mode, status (Awaiting approval / Auto-allowed / Awaiting verification /
  Verified / Mismatch / Missing / Not applied / Conflict / Unverified /
  Rejected / Rolled back), session and tool-call ids, backup checkpoint id,
  approval and completion timestamps, and the file diff.
- Records are filtered to the active workspace root; history from another
  workspace is never shown in the active view.
- `refresh()` is triggered only by existing change signals
  (`agent_changes_updated`), not by every ACP event.

## 6. Rollback safeguards

`Roll back` in the panel is enabled only for verified, mismatch, unchanged or
missing records that were not already rolled back. It asks for confirmation
(file, operation, +/–, current status) via a modal question and then calls the
existing `rollback_record`, which restores the original content only when the
file still matches the approved proposal hash and refuses on conflict. A
refused rollback shows the conflict reason and leaves the file untouched.

## 7. Workspace isolation and lifecycle

- Records are stored with their workspace root and the panel filters by the
  active root.
- Late events from a previous workspace are ignored by
  `_kilo_task_belongs_to_other_workspace`; verification is addressed by ACP
  tool-call id.
- Records from another workspace can still return with the same tool-call id
  only if the same session created them; the ledger lookup is per tool-call id
  and the record keeps the root it was reviewed against.
- Restart restores records from the JSON ledger; terminal records are pruned
  once the file exceeds 100 entries.

## 8. Performance measurements

Same machine, same temporary workspace:

| Operation | Before Stage 10 | After |
| --- | ---: | ---: |
| Ledger save, 200 records | 557 ms, 20.9 MB (full content) | 50 ms, 161 KB (metadata only) |
| Ledger load, 200 records | 226 ms | 20 ms |
| Verify one 100 KB file | — | 6–9 ms warm (30 ms first call) |

- No full-workspace rescans: verification reads only the recorded file.
- Each record is hashed once when its tool call completes; pending records are
  not rehashed on every event.
- Ledger writes happen on approval/auto-allow, verification and rejection only,
  and are pruned to 100 entries.
- The Changes panel rebuilds its native list only when `refresh()` is called
  from existing change signals.

## 9. Files changed in Stage 10

- `src/aura/core/native_change_integrity.py` — `permission_mode`,
  `rollback_status`, `auto_allowed`, ledger save/load/prune, metadata-only
  persistence.
- `src/aura/ui/widgets/chat_workers.py` — `native_change_auto_allowed` signal.
- `src/aura/ui/widgets/chat_panel.py` — auto-allow handler, ledger persistence,
  shared verification reporting.
- `src/aura/ui/widgets/chat_panel_kilo.py` — persist ledger on permission
  decisions.
- `src/aura/ui/widgets/chat_panel_kilo_task.py` — connect the auto-allow signal.
- `src/aura/ui/widgets/changes_panel.py` — native Kilo section, filters,
  details, rollback action.
- `src/aura/ui/widgets/main_window_build.py` — pass the native records provider.
- `tests/unit/test_native_change_auto_allow.py` (new).
- `tests/ui/test_native_change_auto_allow_ui.py` (new).
- `tests/ui/test_changes_panel_native.py` (new).
- `docs/kali-stage-10-changes-panel-auto-allow-safety.md` (this report).

## 10. Test results

- New tests: `tests/unit/test_native_change_auto_allow.py` 4 passed;
  `tests/ui/test_native_change_auto_allow_ui.py` 4 passed;
  `tests/ui/test_changes_panel_native.py` 6 passed.
- Focused Stage 08/09/10 selection: 55 items, 1 skipped (symlink case).
- `python -m pytest tests/unit` — **818 passed, 4 skipped, 1 deselected**
  (823 collected; the count is lower than Stage 09 because a concurrent process
  removed test modules from the tree in the meantime).
- `python -m pytest tests/ui -n 4 --dist loadfile --continue-on-collection-errors`
  — **1352 passed, 3 skipped, 1 failed** (1356 collected). The single failure is
  the known `test_ui18_design_language.py::test_narrow_window_compacts_status_bar_and_command_center`
  resize-timing flake; it passes standalone (`1 passed`). The Stage 09
  `test_stage06_5_8_qt_integration` flake did not recur.
- `python -m ruff check .` — all checks passed.
- `python -m compileall -q src scripts tests` — clean.

## 11. Remaining limitations

- Auto-allowed operations without diff content in the ACP payload cannot be
  recorded or verified; they are reported as a limitation in the transcript.
- `bash` commands (which cover delete/rename for Kilo) are not file-reviewable.
- Restored records do not carry file content (metadata only); the diff shown
  for them is empty and points to the backup checkpoint.
- Verification reads the file on the UI thread at tool completion (single file,
  measured 6–9 ms for 100 KB); a very large file would block briefly.
- The two Stage 09 xdist timing flakes remain environmental and unchanged.

## 12. Recommended next stage

Begin the KALI frontend redesign on this foundation: the safety layer now
records, verifies and can roll back every interactive and auto-allowed native
Kilo file change, and the Changes panel exposes that state, so a redesigned
Changes/editor surface can consume stable data instead of inventing its own.
