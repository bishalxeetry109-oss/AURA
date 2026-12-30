# KALI Stage 08 — Native Kilo write review and ChangeSet safety hardening

Date: 2026-12-29
Branch: `feat/agent-chat-3d` at `768a53e3` (all Stage 01–08 changes uncommitted)

## 1. What was verified live

Kilo CLI 7.8.40 was driven through its ACP server on a throwaway workspace with
a deterministic local OpenAI-compatible stub (`~/.capy/work/stub_llm.py`) so the
exact payloads could be captured without waiting on CPU inference. Two real
Ollama runs (`qwen2.5-coder:3b`, `qwen2.5-coder:1.5b`) were also attempted but
the models answered with prose instead of tool calls, so they produced no
permission requests; the stub is what exercised the write path.

### Captured native write permission request (Kilo `write` tool)

```json
{
  "toolCallId": "call_stub_1",
  "title": "C:\\...\\notes.txt",
  "kind": "edit",
  "status": "pending",
  "locations": [{"path": "C:\\...\\notes.txt"}],
  "rawInput": {
    "filepath": "C:\\...\\notes.txt",
    "diff": "Index: ... +hello stage 08",
    "filediff": {"file": "C:\\...\\notes.txt", "additions": 1, "deletions": 0}
  },
  "content": [
    {
      "type": "diff",
      "path": "C:\\...\\notes.txt",
      "oldText": "",
      "newText": "hello stage 08"
    }
  ]
}
```

Options offered: `allow_once` ("once"), `allow_always` ("always"),
`reject_once` ("reject").

### Captured native edit permission request (Kilo `edit` tool)

`content[0]` carried the **entire** old and new file text (CRLF preserved) for
`app.py`, `kind = "edit"`, `title = <absolute path>`.

### Captured shell permission request (Kilo `bash` tool)

`kind = "execute"`, `title = "rm -f temp.txt"`, `content = null`,
`rawInput = {"command": "rm -f temp.txt"}` — no file diff.

### Kilo's native tool set announced to the model

`agent_manager_models, bash, board_post, board_read, edit, glob, goal_report,
grep, kilo_local_recall, question, read, skill, suggest, task, todowrite,
webfetch, write`. There is no dedicated delete or rename tool; those go through
`bash`.

### Deferral proof

- Decision **reject**: `notes.txt` was not created, the prompt ended with
  `end_turn`, and the workspace was unchanged.
- Decision **allow**: the same run created `notes.txt` with
  `hello stage 08` exactly as proposed.

Kilo blocks the tool call until `session/request_permission` is answered, so
KALI's answer is a genuine pre-write gate.

## 2. Supported interception capability

| Question | Answer |
| --- | --- |
| Is there a documented pre-write hook? | Yes — ACP `session/request_permission`, already the Stage 06 boundary. |
| Does it carry proposed content? | Yes for `write`/`edit`: `toolCall.content[].{path, oldText, newText}` and `rawInput.filediff`. |
| Does it carry proposed content for `bash`? | No, only the command text. |
| Can execution be deferred? | Yes, Kilo waits for the response (proved above). |
| Does Kilo enforce workspace containment? | No — a Stage 06 finding, still true; Kilo will ask about a path outside the workspace. |
| Are delete/rename reviewable? | Not individually: Kilo has no delete/rename tool; those are `bash`, which is command-only. |

Conclusion: native `write`/`edit` changes **are** reviewable before they reach
disk through the supported ACP permission request. KALI does not need a custom
tool, MCP server or replacement runtime to review them.

## 3. Permission-flow architecture after this stage

```mermaid
flowchart TD
    K[Kilo native write/edit tool] --> P[session/request_permission<br/>toolCall + diff content]
    P --> W[KiloWorker._request_permission]
    W --> R[review_permission_request<br/>extract path/old/new + containment]
    R -->|outside workspace| D[deny immediately]
    R -->|inside workspace| M{approval mode / auto-approve}
    M -->|ask user| U[Approval card: path, +/-, file diff]
    U --> C[create_native_change_set<br/>ChangeSet ready_for_review]
    U -->|approve| AN[review_all + approve<br/>then resolve_permission allow]
    U -->|reject| RJ[reject change set<br/>resolve_permission reject]
    M -->|auto-allow setting| AL[resolve_permission allow]
    AN --> K2[Kilo writes the file]
    AL --> K2
    K2 --> T[post-turn change tracking + checkpoint]
```

- **ACP permission approval is separate from ChangeSet approval.** The
  ChangeSet is only approved when the user clicks approve on the review card.
  An auto-allow approval mode resolves the permission without creating or
  approving any ChangeSet — that remains an explicit user setting.
- **Outside-workspace targets are refused before any approval mode runs**,
  including `trusted`, `advanced` and the auto-approve switch. The request is
  answered with the reject option and a status message.
- **Stale targets are surfaced.** The review card warns when the file on disk
  no longer matches Kilo's `oldText`; the ChangeSet record is refused to be
  created in that case (staleness validation inside `ChangeSetService`).

## 4. New module and wiring

`src/aura/core/native_change_review.py`:

- `review_permission_request(tool_call, workspace_root)` → `NativeChangeReview`
  with `NativeFileChange` entries (relative path, operation
  create/modify/delete, old/new text, +/-, unified patch, inside-workspace flag).
  Only Kilo's own payload is used; when no content is present the review is
  reported as not reviewable (nothing is fabricated).
- `stale_changes(review, workspace_root)` — on-disk drift check that normalises
  CRLF/LF so Windows payloads match.
- `create_native_change_set` / `approve_native_change_set` /
  `reject_native_change_set` — record the reviewed change in the existing
  `ChangeSetService` (path validation, hash/staleness check, audit trail, file
  locks). Applying stays with Kilo; the ChangeSet is the review record and NOT
  applied by `ApplicationBoundary`.

Wiring:

- `KiloWorker._request_permission` computes the review, denies outside-workspace
  targets through the new `_deny_permission`, and stores `last_permission_review`.
- `ChatPanel._on_kilo_permission` renders the file-level diff from the review
  (instead of only `rawInput.old_text/new_text`), shows the workspace warning,
  and records the ChangeSet.
- `ChatPanel._resolve_kilo_permission_inline` approves or rejects that ChangeSet
  together with the permission answer and clears the pending id on every reset
  path.

## 5. Workspace and path safety tests

`tests/unit/test_native_change_review.py` (12 passed, 1 skipped — the symlink
case skips on a Windows account that cannot create symlinks):

- Kilo write payload → reviewable, `create notes.txt`, +1/-0.
- Kilo edit payload → `modify app.py`, +1/-1 with full old/new text.
- Absolute path outside the workspace → flagged outside.
- `../escape.txt` traversal → flagged outside.
- Symlink inside the workspace pointing outside → flagged outside.
- Request without content → not reviewable.
- `bash` request → not reviewable, command extracted.
- Disk drift → `stale_changes` reports the file.
- Recording an approved ChangeSet → state `approved`.
- Recording a rejected ChangeSet → state `rejected`.
- Outside-workspace and stale proposals → no ChangeSet is created.

`tests/ui/test_native_change_review_ui.py` (4 passed):

- Outside-workspace write is denied even in `trusted` mode, with no prompt shown.
- Inside-workspace write in ask mode prompts the user with a reviewable change.
- Approval card renders `notes.txt` and the proposed content.
- Clicking approve reaches the worker with the `allow_once` option id.

## 6. Backup, rollback, recovery, cancellation

No new apply path was added, so the existing backup/journal/recovery machinery
is untouched and still applies to ChangeSet-applied changes. For native Kilo
writes the safety net remains: approval gate + approved review record +
`AgentChangeTracker` turn diff + checkpoint created at turn end (existing
`_finalize_kilo_changes` / `_create_turn_checkpoint`), so rollback is available
via the checkpoint bar. Rejecting the permission leaves the workspace
untouched; cancelling the turn does not partially apply an approved change set.

## 7. Files changed in Stage 08

- `src/aura/core/native_change_review.py` (new).
- `src/aura/ui/widgets/chat_workers.py` — review + outside-workspace denial.
- `src/aura/ui/widgets/chat_panel.py` — review-driven approval card, ChangeSet
  recording, pending-id resets, and restoring the prompt context blocks.
- `src/aura/ui/widgets/chat_panel_kilo.py` — approve/reject the recorded
  ChangeSet with the permission answer.
- `src/aura/ui/widgets/chat_panel_ui.py` — pending-id reset.
- `tests/unit/test_native_change_review.py` (new).
- `tests/ui/test_native_change_review_ui.py` (new).
- `docs/kali-stage-08-native-write-review-hardening.md` (this report).

### Pre-existing tree regression found and repaired

The first Stage 08 UI run failed five prompt-composition tests
(`test_auto_context_blocks.py`, `test_stream_batching.py`,
`test_stage02_incremental_context.py`): `_compose_prompt_with_attachments` in
the working tree had lost the `repo-map`, `semantic-chunks`, `git-context` and
`diagnostics` blocks that Stage 07's run still passed, and the helpers
`_git_context_for_prompt` / `_auto_diagnostics_context` were orphaned. The
composition was restored on the current helper signatures (per-session
auto-context marker, `clip_block` budgets, static blocks first, git/diagnostics
as dynamic blocks). All five tests pass again.

## 8. Test results

- `python -m pytest tests/unit` — **842 passed, 4 skipped, 1 deselected**.
- `tests/ui/test_native_change_review_ui.py` — 4 passed.
- `tests/unit/test_native_change_review.py` — 12 passed, 1 skipped (symlink
  case skipped on this Windows account).
- Focused suites: `test_kilo_permissions.py`, `test_kilo_permissions_verify.py`,
  `test_permissions.py`, `test_native_permissions.py` — 22 passed.
- `python -m ruff check .` — all checks passed.
- `python -m compileall -q src scripts tests` — clean.
- Full UI suite (`python -m pytest tests/ui -n 4 --dist loadfile
  --continue-on-collection-errors`): **1356 passed, 3 skipped, 1 failed** of
  1360 collected. The failure,
  `tests/ui/test_command_palette.py::test_palette_selected_row_catches_a_sheen`,
  passes standalone (`7 passed` in 7.6 s) and is an animation-timing flake: the
  row's sheen is a 380 ms `QVariantAnimation` whose `finished` signal clears
  `_sheen`, so on a loaded xdist worker the animation can end before
  `assert row.is_sheening()`. The assertion was not weakened or removed.

### Stage 07 xdist failure investigation

`tests/ui/test_ui18_design_language.py::test_narrow_window_compacts_status_bar_and_command_center`
failed once in Stage 07 under `-n 4` and passed standalone. The assertion checks
`notification_button.isVisible()` after `win.resize(1000, 640)` +
`processEvents()` + `QTest.qWait(20)`. Visibility is toggled in `resizeEvent`
(`MainWindowShellMixin._sync_statusbar_compact`, `width >= 1560`), so the only
variable is whether the resize event has been delivered and processed within
the fixed 20 ms wait. On a loaded parallel worker it can lag; it is a test
timing flake, not an application defect. The assertion was not weakened and the
test was not removed.


## 9. Known limitations

- `bash` has no reviewable diff; only the command text is available, and
  `bash: ask` + the blocked-command policy remain the guard.
- Kilo has no delete/rename tool, so those operations appear only as shell
  commands.
- Approval modes that auto-allow edits (`trusted`, `advanced`, auto-approve)
  bypass the review card by design; no ChangeSet is recorded for those turns.
- Kilo writes the file itself after approval, so `ApplicationBoundary` does not
  apply the change; the ChangeSet is a review/approval record only. Verification
  compares the proposed content against disk only at review time; there is no
  automatic post-write verification step yet.

## 10. Recommended next stage

**Stage 09 — post-write verification for approved native changes.** After an
approved native change set is recorded, verify on the next event-loop turn that
the on-disk content matches the approved `proposed_content`, and report/flag a
mismatch (a different write happened). This closes the last gap between the
review record and what actually reached disk without adding a new runtime.
