"""Signal wiring for the main window."""
from __future__ import annotations

from pathlib import Path


class MainWindowEventsMixin:
    def _connect_events(self) -> None:
        self.explorer.file_open_requested.connect(self.editor_tabs.open_file)
        self.explorer.file_open_requested.connect(lambda path: self.explorer.reveal_path(path))
        self.explorer.file_preview_requested.connect(
            lambda path: self.editor_tabs.open_file(path, preview=True)
        )
        self.explorer.file_split_requested.connect(self._open_in_split_group)
        self.explorer.find_in_folder_requested.connect(self._find_in_folder)
        self.explorer.file_renamed.connect(self._on_file_renamed)
        self.explorer.file_deleted.connect(self._sync_external_delete)
        self.explorer.project_open_requested.connect(self.open_folder_dialog)
        self.explorer.workspace_folder_removed.connect(self._remove_workspace_folder)
        self.explorer.project_create_requested.connect(self._create_project_dialog)
        self.explorer.file_context_requested.connect(self._attach_file_to_agent_chat)
        self.explorer.compare_select_requested.connect(self._select_for_compare)
        self.explorer.compare_with_requested.connect(self._compare_with_selected)
        self.explorer.sort_order_changed.connect(self._on_explorer_sort_order)
        self.explorer.open_in_terminal_requested.connect(self._open_terminal_at)
        self.explorer_panel.project_open_requested.connect(self.open_folder_dialog)
        git_count_signal = getattr(self.explorer_panel, "git_count_changed", None)
        if git_count_signal is not None:
            git_count_signal.connect(self._on_rail_git_count)
        self.search_panel.file_open_requested.connect(self._open_file_at_line)
        self.run_debug_panel.start_requested.connect(self._start_debugging)
        self.run_debug_panel.stop_requested.connect(self._stop_debugging)
        self.run_debug_panel.restart_requested.connect(self._restart_debugging)
        self.run_debug_panel.frame_activated.connect(self._on_debug_frame_activated)
        self.run_debug_panel.pause_on_exceptions_changed.connect(
            self._on_pause_on_exceptions_changed
        )
        self.run_debug_panel.breakpoint_removed.connect(self._remove_breakpoint)
        self.run_debug_panel.continue_requested.connect(self._debug_continue)
        self.run_debug_panel.step_over_requested.connect(self._debug_step_over)
        self.run_debug_panel.step_into_requested.connect(self._debug_step_into)
        self.run_debug_panel.step_out_requested.connect(self._debug_step_out)
        self.run_debug_panel.watch_added.connect(self._on_debug_watch_added)
        self.run_debug_panel.breakpoint_condition_changed.connect(
            self._on_breakpoint_condition_changed
        )
        self.run_debug_panel.breakpoint_enabled_changed.connect(
            self._on_breakpoint_enabled_changed
        )
        self.debug_console.evaluate_requested.connect(self._on_debug_console_evaluate)
        for session in (self.debug_session, self.node_debug_session):
            session.stopped.connect(self._on_debug_stopped)
            session.evaluated.connect(self._on_debug_evaluated)
            session.output.connect(self._on_debug_output)
            session.finished.connect(self._on_debug_finished)
        self.editor_tabs.breakpoint_toggled.connect(self._on_breakpoint_toggled)
        for extra_group in (
            getattr(self, "editor_tabs_b", None),
            getattr(self, "editor_tabs_c", None),
            getattr(self, "editor_tabs_d", None),
        ):
            if extra_group is not None:
                extra_group.breakpoint_toggled.connect(self._on_breakpoint_toggled)
        self.editor_tabs.current_file_changed.connect(self._sync_editor_breakpoints)
        for group in self._editor_groups():
            group.file_opened.connect(self._record_recent_file)
            group.current_file_changed.connect(self._auto_reveal_active_file)
            group.current_file_changed.connect(self._remember_editor_path)
            group.current_file_changed.connect(lambda _p: self._sync_editor_context())
            group.tabs_changed.connect(self._sync_editor_context)
            group.definition_side_requested.connect(self._open_in_split_group)
        self._refresh_extensions()
        self.editor_tabs.cursor_position_changed.connect(self._update_cursor_status)
        self.editor_tabs.diff_file_open_requested.connect(self.editor_tabs.open_file)
        self.open_editors.editor_activated.connect(self.editor_tabs.setCurrentIndex)
        self.open_editors.editor_close_requested.connect(self.editor_tabs.close_tab)
        self.editor_tabs.tabs_changed.connect(self._refresh_open_editors_view)
        self.editor_tabs.tabs_changed.connect(self._refresh_outline)
        for group in self._editor_groups():
            group.reveal_requested.connect(self._reveal_in_explorer)
        self.editor_tabs.editor_text_changed.connect(self._outline_timer.start)
        self.editor_tabs.editor_text_changed.connect(self._queue_auto_save)
        self.editor_tabs.current_file_changed.connect(lambda _p: self._refresh_outline())
        self.outline_view.symbol_activated.connect(self._goto_outline_symbol)
        self.timeline_view.entry_activated.connect(self._on_timeline_entry_activated)
        for group in self._editor_groups():
            group.current_file_changed.connect(lambda _p: self._refresh_timeline())
            group.file_saved.connect(self._on_file_saved_timeline)
        self._refresh_timeline()
        self.problems_panel.problem_activated.connect(self._show_problem)
        self.editor_tabs.file_saved.connect(lambda _p: self._refresh_problems())
        self.editor_tabs.file_saved.connect(lambda _p: self._blame_cache.clear())
        self.editor_tabs.file_saved.connect(lambda p: self.statusBar().showMessage(f"Saved: {p}", 3000))
        self.editor_tabs.file_saved.connect(lambda p: self.notify("File saved", Path(p).name, "success", 2500))
        self.checks_panel.check_finished.connect(self._on_checks_finished_notify)
        self.chat_panel.run_finished.connect(
            lambda: self.notify("Agent run finished", "Review the changes in the editor.", "success", 4000)
        )
        self.state.events.output_message.connect(self.output_panel.log)
        self.state.events.status_message.connect(self.statusBar().showMessage)
        self.chat_panel.run_finished.connect(self.git_panel.refresh)
        self.chat_panel.open_git_requested.connect(
            lambda _=None: self._select_workspace("git")
        )
        self.chat_panel.run_finished.connect(self.explorer_panel.refresh_git)
        self.chat_panel.run_finished.connect(self._refresh_open_editors)
        self.chat_panel.activity.connect(self._on_agent_activity)
        self.chat_panel.status_changed.connect(self._set_agent_status)
        self.chat_panel.status_changed.connect(lambda _text: self._refresh_context())
        self.chat_panel.run_finished.connect(self._refresh_context)
        self.chat_panel.run_finished.connect(self._refresh_sessions_sidebar)
        self.chat_panel.run_finished.connect(self._update_branch_label)
        self.sessions_sidebar.sessions_changed.connect(self._refresh_sessions_sidebar)
        self.chat_panel.agent_changes_updated.connect(self.changes_panel.refresh)
        self.chat_panel.agent_changes_updated.connect(self._show_changes_dock)
        self.chat_panel.agent_files_changed.connect(self._refresh_agent_files)
        self.chat_panel.change_set_review_requested.connect(self.open_change_set_review)
        self.changes_panel.file_open_requested.connect(self.editor_tabs.open_file)
        self.preview_panel.file_open_requested.connect(self.editor_tabs.open_file)
        self.spatial_widget.file_open_requested.connect(self.editor_tabs.open_file)
        self.editor_tabs.current_file_changed.connect(lambda _path: self._refresh_context())
        self.editor_tabs.current_file_changed.connect(self._update_lang_status)
        self.editor_tabs.split_requested.connect(self._open_in_split_group)
        self.editor_tabs.editor_fallback.connect(
            lambda msg: self.statusBar().showMessage(f"Editor fallback: {msg}", 5000)
        )
        editor_b = self.editor_tabs_b
        editor_b.split_requested.connect(self._open_in_split_group)
        editor_b.editor_fallback.connect(
            lambda msg: self.statusBar().showMessage(f"Editor fallback: {msg}", 5000)
        )
        editor_b.cursor_position_changed.connect(self._update_cursor_status)
        editor_b.diff_file_open_requested.connect(editor_b.open_file)
        editor_b.file_saved.connect(lambda p: self.statusBar().showMessage(f"Saved: {p}", 3000))
        editor_b.current_file_changed.connect(lambda _path: self._refresh_context())
        editor_b.current_file_changed.connect(self._update_lang_status)
        self.explorer.file_deleted.connect(editor_b.handle_external_delete)
        editor_c = self.editor_tabs_c
        editor_c.split_requested.connect(self._open_in_split_group)
        editor_c.editor_fallback.connect(
            lambda msg: self.statusBar().showMessage(f"Editor fallback: {msg}", 5000)
        )
        editor_c.cursor_position_changed.connect(self._update_cursor_status)
        editor_c.diff_file_open_requested.connect(editor_c.open_file)
        editor_c.file_saved.connect(lambda p: self.statusBar().showMessage(f"Saved: {p}", 3000))
        editor_c.current_file_changed.connect(lambda _path: self._refresh_context())
        editor_c.current_file_changed.connect(self._update_lang_status)
        self.explorer.file_deleted.connect(editor_c.handle_external_delete)
        editor_d = self.editor_tabs_d
        editor_d.split_requested.connect(self._open_in_split_group)
        editor_d.editor_fallback.connect(
            lambda msg: self.statusBar().showMessage(f"Editor fallback: {msg}", 5000)
        )
        editor_d.cursor_position_changed.connect(self._update_cursor_status)
        editor_d.diff_file_open_requested.connect(editor_d.open_file)
        editor_d.file_saved.connect(lambda p: self.statusBar().showMessage(f"Saved: {p}", 3000))
        editor_d.current_file_changed.connect(lambda _path: self._refresh_context())
        editor_d.current_file_changed.connect(self._update_lang_status)
        self.explorer.file_deleted.connect(editor_d.handle_external_delete)
        self.chat_panel.code_insert_requested.connect(self._insert_code_into_editor)
        self.chat_panel.context_requested.connect(self._attach_workspace_context)
        self.chat_panel.fullscreen_toggled.connect(self._on_chat_fullscreen)
        self.chat_panel.sidebar_view_changed.connect(lambda _v: self._sync_dock_rail())
        self.chat_panel.sidebar_visibility_changed.connect(self._on_agent_rail_visibility)
        self.explorer_panel.tab_changed.connect(self._on_explorer_tab_changed)
        self._on_explorer_tab_changed(self.explorer_panel.current_tab())
        self.chat_panel.open_workspace_requested.connect(self._open_agent_worktree)
        self.chat_panel.file_open_requested.connect(self.editor_tabs.open_file)
        self.chat_panel.model_selected.connect(self._on_local_model_selected)
        self.chat_panel.run_checks_requested.connect(self._on_chat_run_checks)
        self.chat_panel.spatial_map_requested.connect(self._show_spatial_map_dialog)
        self.context_sidebar.action_requested.connect(self._on_context_action)
        self.context_sidebar.file_activated.connect(self.editor_tabs.open_file)
        self.git_panel.review_requested_signal.connect(self._on_git_ai_review)
        self.git_panel.worktree_open_requested.connect(self.open_workspace)
        self.git_panel.open_diff_requested.connect(self._open_git_diff_tab)
        self.git_panel.file_open_requested.connect(self._open_git_file)
        self.checks_panel.file_open_requested.connect(self._open_file_at_line)
        self.checks_panel.fix_requested.connect(self._on_checks_fix_requested)
