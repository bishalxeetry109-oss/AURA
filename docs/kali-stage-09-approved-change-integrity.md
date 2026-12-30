# KALI Stage 09 — Approved native change integrity, post-write verification & recovery

Date: 2026-12-30
Branch: `feat/agent-chat-3d` at `768a53e3` (all Stage 01–09 changes uncommitted)

## 1. Complete execution flow traced

```
Kilo proposed diff (toolCall.content[].{path, oldText, newText})
  → ACP session/request_permission
  → KiloWorker._request_permission  (workspace containment check; deny outside)
  → ChatPanel._on_kilo_permission
        review_permission_request      → NativeChangeReview
        create_native_change_set       → ChangeSet (ready_for_review)
        records_from_review            → NativeChangeLedger (pending records)
  → User review card (path, operation, +/-, diff, stale warning)
  → ChatPanel._resolve_kilo_permission_inline
        check_baseline on every record (stale → reject, nothing written)
        _backup_native_changes         → CheckpointManager snapshot
        approve / reject ChangeSet
        KiloWorker.resolve_permission  → ACP response (allow_once / reject)
  → Kilo native write (Kilo applies it itself)
  → ACP ToolCallComplete / ToolFailure
        ChatPanel._on_kilo_event → _verify_native_changes(tool_call_id)
  → Turn end fallback: _finalize_kilo_changes → _verify_pending_native_changes()
  → Verification report in transcript/status; non-verified change sets invalidated
```

## 2. Hash and provenance model

`src/aura/core/native_change_integrity.py` records one `NativeChangeRecord` per
reviewed file with:

| Field | Meaning |
| --- | --- |
| `change_set_id` | ChangeSet recorded in Stage 08 (review record) |
| `workspace_root` | workspace the review was validated against |
| `path` / `absolute_path` | workspace-relative and resolved target |
| `operation` | `create` / `modify` / `delete` |
| `original_hash` | SHA-256 of Kilo's `oldText` (newlines normalised) |
| `proposed_hash` | SHA-256 of Kilo's `newText` — the expected post-write hash |
| `session_id` / `tool_call_id` / `task_id` | ACP provenance binding |
| `approved_at` / `completed_at` | approval timestamp / verification timestamp |
| `backup_checkpoint_id` | pre-write checkpoint (when the file existed) |
| `verification_status` | `pending` / `verified` / `mismatch` / `unchanged` / `missing` / `conflict` / `unverified` / `rejected` |
| `actual_hash` / `verification_detail` | observed content hash and human-readable reason |

Hashes use the same newline normalisation as `ChangeSetService` (`\r\n` and
`\r` fold to `\n`), so Windows payloads from Kilo compare correctly with the
files read back from disk.

Verification is addressed by ACP `toolCallId`, not by path: a completion event
only verifies the records created for that tool call.

## 3. Exact-content verification

`verify_record()` compares the file on disk with the approved `proposed_hash`:

- equal → `verified`
- equal to `original_hash` → `unchanged` ("the write did not land")
- missing file for a non-delete change → `missing`
- anything else → `mismatch` with the short approved/actual hashes

A `ToolCallComplete` event never marks anything verified on its own: the
verification reads the disk. A `ToolFailure` after a partial modification is
verified the same way, so a partially written file is reported as `mismatch`.

Any non-`verified` outcome appends a `[change review] WARNING: …` line to the
transcript, updates the status line, and invalidates the recorded ChangeSet —
an unverified change is never left in the `approved` state.

## 4. Stale proposal protection

Immediately before the ACP permission answer is sent, every ledger record for
that tool call is re-checked with `check_baseline()`:

- modify/delete: the current on-disk hash must equal `original_hash`
- create: the target must still not exist

If the check fails, the approval is turned into a rejection (`outcome:
cancelled`), the ChangeSet is invalidated, the transcript states
"Stale proposal rejected: … Nothing was written; re-run the request to review
fresh content", and the records are marked `rejected`. External changes are
never overwritten by a stale approval.

## 5. External modification handling

- File changed **before** approval → blocked by the baseline check above.
- File changed **after** the write (or Kilo wrote something else) → the
  verification reads a hash that matches neither original nor proposed and
  reports `mismatch`; the ChangeSet is invalidated.
- File deleted externally after approval → `missing` (or `unchanged` if the
  delete removed the original before any write).
- File replaced by another file → its hash differs from the proposal → `mismatch`.
- Target path changes are out of scope for the same tool call: verification is
  bound to the recorded workspace-relative path, so a write elsewhere stays
  invisible to that record and is reported by the turn's change tracker
  instead (documented limitation).

## 6. Backup and rollback

Before an approved write, `_backup_native_changes()` snapshots every existing
target with `CheckpointManager.create()` (the same checkpoint store the
checkpoint bar and `restore_file`/`restore_all` use) and stores the checkpoint
id on the record. Verified in tests: the snapshot hash matches the original
bytes and `restore_file` restores the original content after a write.

`rollback_record()` restores the original text only when the current content
equals the approved `proposed_hash` (an atomic replace, then hash-checked), and
removes a created file. When the file holds anything else it refuses with a
`conflict` message, so an independent modification is never overwritten. With
multiple files, each record is rolled back or flagged individually, so a
conflict on one file never silently changes another.

## 7. Permission-mode behavior (unchanged semantics)

| Mode | Behavior for a native `write`/`edit` |
| --- | --- |
| Default / ask | Review card with file diff; user approval → ChangeSet approved + record created + backup + ACP allow; verification follows the write. |
| `trusted` / `advanced` / auto-approve | Kilo's request is auto-allowed as before; **no review card and no ChangeSet record are created**, so no post-write verification record exists for that turn. This is an explicit user setting and is documented, not silently changed. |
| Reject / cancel | ACP answer is `cancelled`; records marked `rejected`; file untouched. |
| Outside workspace | Denied in `KiloWorker._request_permission` before any mode can allow it. |

Only the interactive path performs ChangeSet review; the report does not claim
that auto-allow modes require it.

## 8. Workspace isolation and cancellation

- Records are bound to the workspace root resolved at review time; both the
  baseline check and verification resolve the target through that root and
  refuse anything outside it.
- `_on_kilo_event` ignores events for a retired/other-workspace task
  (`_kilo_task_belongs_to_other_workspace`), so a late completion event from a
  previous workspace cannot verify the current workspace's records; the
  pending-verification fallback also filters by the current session id.
- Cancellation before approval leaves records `pending` and no permission is
  answered — nothing is verified as written; cancellation after approval still
  verifies whatever Kilo actually wrote on tool completion (`unchanged` if none).
- Multiple simultaneous permission requests keep separate tool-call ids; the
  ledger verifies each by id.

## 9. UI verification status

The approval card now shows the real path, operation and +/– counts from the
Stage 08 review summary; the transcript reports `Verified <path> matches the
approved content (<hash>)` or `WARNING: <status> for <path> — <detail>`; the
status bar mirrors the last verification result. Rollback is available through
the pre-write checkpoint in the existing checkpoint bar. No visual redesign.

## 10. Files changed in Stage 09

- `src/aura/core/native_change_integrity.py` (new).
- `src/aura/ui/widgets/chat_panel.py` — ledger, verification hooks, stale
  check, pre-write backup, verification reporting.
- `src/aura/ui/widgets/chat_panel_kilo.py` — baseline check and backup before
  resolving the permission; rejection/record state updates.
- `src/aura/ui/widgets/chat_panel_kilo_completion.py` — end-of-turn pending
  verification fallback.
- `tests/unit/test_native_change_integrity.py` (new).
- `tests/ui/test_native_change_integrity_ui.py` (new).
- `docs/kali-stage-09-approved-change-integrity.md` (this report).

The concurrent `docs/kali-stage-08-mcp-schema-compaction.md` was inspected as a
separate change and left untouched.

## 11. Test results

- `tests/unit/test_native_change_integrity.py` — 16 passed.
- `tests/ui/test_native_change_integrity_ui.py` + `tests/ui/test_native_change_review_ui.py` — 9 passed.
- `python -m pytest tests/unit` — **856 passed, 4 skipped, 1 deselected**
  (861 collected).
- `python -m pytest tests/ui -n 4 --dist loadfile --continue-on-collection-errors`
  — **1360 passed, 3 skipped, 2 failed** (1365 collected). Both failures pass
  standalone (`2 passed` in 46.8 s) and are load-sensitive timing tests:
  - `test_ui18_design_language.py::test_narrow_window_compacts_status_bar_and_command_center`
    — resize-event delivery inside a fixed 20 ms wait (documented in Stage 07/08).
  - `test_stage06_5_8_qt_integration.py::test_closing_application_while_proposal_awaits_review_does_not_apply`
    — expects the coding task to be `CANCELLED` after `win.close()` +
    `processEvents()`; under a loaded xdist worker the deferred cancellation had
    not run when the assertion executed. No assertion was changed.
- Stage 08 command-palette animation failure did not recur in this run; it
  remains the same documented animation-timing flake.
- `python -m ruff check .` — all checks passed.
- `python -m compileall -q src scripts tests` — clean.

## 12. Remaining limitations

- Auto-allow permission modes (`trusted`, `advanced`, auto-approve) do not
  create review records, so nothing is verified after those writes.
- Kilo has no delete/rename tool; those actions are `bash` and are not reviewed
  or verified.
- Verification happens on tool completion and at turn end; a change written
  after the turn ends (or a long-running shell command) is only seen by the
  turn change tracker, not by this ledger.
- The rollback offered here is the pre-write checkpoint plus
  `rollback_record()`; it is not wired to a dedicated UI button in this stage.
- The Stage 08 command-palette animation flake is environmental and unchanged.

## 13. Recommended next stage

**Stage 10 — native-change recovery UI and auto-allow telemetry.** Surface the
pre-write backup checkpoint and verification status (verified / mismatch /
conflict) in the Changes panel with an explicit one-click rollback that refuses
conflicting files, and record an audit entry when an auto-allow mode writes a
file without a review record so those writes are still visible and reversible.
