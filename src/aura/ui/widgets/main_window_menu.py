"""Menu construction for the main window."""
from __future__ import annotations

from aura.branding import APP_DISPLAY_NAME
from aura.ui.qt import QAction, QActionGroup, QKeySequence, QMenu, Qt, QWidget, QWidgetAction
from aura.ui.widgets.brand_mark import GlowLogo
from aura.ui.widgets.explorer_panel import TAB_SEARCH
from aura.ui.widgets.living_chrome import ChromeSweep


class MainWindowMenuMixin:
    def _make_editor_action(self, menu, label: str, method: str, shortcut: str = "", args: tuple = ()) -> QAction:
        """Menu action that calls ``method`` on the active editor."""
        action = QAction(label, self)
        if shortcut:
            action.setShortcut(QKeySequence(shortcut))
        action.triggered.connect(
            lambda _checked=False, m=method, a=args: self._run_editor_op(m, *a)
        )
        menu.addAction(action)
        return action

    def _build_menu(self) -> None:
        """VS Code-style menu bar: File, Edit, Selection, View, Go, Run,
        Terminal, Tools, Help."""
        menubar = self.menuBar()
        menubar.setFixedHeight(32)

        # Living Chrome: a click-through specular sweep over the title strip.
        self.chrome_sweep = ChromeSweep(self, getattr(self, "_tokens", None))
        self.chrome_sweep.follow_host()

        # Single brand mark, at the far top-left just before the File menu:
        # the logo pixmap inside an animated aurora halo ring.
        logo_pixmap = self._brand_logo_pixmap(16)
        self.brand_logo = GlowLogo(logo_pixmap)
        self.brand_logo.setToolTip(f"{APP_DISPLAY_NAME} — click for About")
        self.brand_logo.setAccessibleName(f"{APP_DISPLAY_NAME} logo")
        self.brand_logo.clicked.connect(self.show_about)
        if logo_pixmap is None or logo_pixmap.isNull():
            self.brand_logo.setText("K")
        menubar.setCornerWidget(self.brand_logo, Qt.Corner.TopLeftCorner)
        menubar.setCornerWidget(self.titlebar, Qt.Corner.TopRightCorner)
        self._mount_command_center()

        # Reserve the corner-widget slot so the first menu never sits under
        # the brand mark (TopLeftCorner widgets do not offset menu items).
        brand_spacer = QWidget(menubar)
        brand_spacer.setObjectName("menuBrandSpacer")
        brand_spacer.setFixedWidth(20)
        brand_spacer.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        brand_action = QWidgetAction(menubar)
        brand_action.setDefaultWidget(brand_spacer)
        menubar.addAction(brand_action)

        # -- File -----------------------------------------------------------
        file_menu = menubar.addMenu("&File")
        new_action = QAction("New File", self)
        new_action.setShortcut(QKeySequence.StandardKey.New)
        new_action.triggered.connect(self.editor_tabs.new_untitled)
        file_menu.addAction(new_action)

        open_file_action = QAction("Open File...", self)
        open_file_action.setShortcut(QKeySequence.StandardKey.Open)
        open_file_action.triggered.connect(self.open_file_dialog)
        file_menu.addAction(open_file_action)

        open_folder_action = QAction("Open Folder...", self)
        open_folder_action.setShortcut(QKeySequence("Ctrl+K, Ctrl+O"))
        open_folder_action.triggered.connect(self.open_folder_dialog)
        file_menu.addAction(open_folder_action)

        add_folder_action = QAction("Add Folder to Workspace...", self)
        add_folder_action.triggered.connect(self._add_folder_dialog)
        file_menu.addAction(add_folder_action)

        self._open_recent_menu = QMenu("Open Recent", self)
        file_menu.addMenu(self._open_recent_menu)
        self._rebuild_recent_menu()

        close_folder_action = QAction("Close Folder", self)
        close_folder_action.triggered.connect(self._close_workspace)
        file_menu.addAction(close_folder_action)

        file_menu.addSeparator()
        save_action = QAction("Save", self)
        save_action.setShortcut(QKeySequence.StandardKey.Save)
        save_action.triggered.connect(self._save_active_editor)
        file_menu.addAction(save_action)

        save_without_action = QAction("Save Without Formatting", self)
        save_without_action.setShortcut(QKeySequence("Ctrl+K, S"))
        save_without_action.triggered.connect(self._save_without_formatting)
        file_menu.addAction(save_without_action)

        save_all_action = QAction("Save All", self)
        save_all_action.setShortcut(QKeySequence("Ctrl+Shift+S"))
        save_all_action.triggered.connect(self._save_all_editors)
        file_menu.addAction(save_all_action)

        save_as_action = QAction("Save As...", self)
        save_as_action.setShortcut(QKeySequence("Ctrl+Shift+Alt+S"))
        save_as_action.triggered.connect(self._save_active_editor_as)
        file_menu.addAction(save_as_action)

        auto_save_action = QAction("Auto Save", self)
        auto_save_action.setCheckable(True)
        auto_save_action.setChecked(bool(getattr(self.state.config_service.config.editor, "auto_save", False)))
        auto_save_action.triggered.connect(self._set_auto_save)
        file_menu.addAction(auto_save_action)
        self._auto_save_action = auto_save_action

        file_menu.addSeparator()
        reopen_action = QAction("Reopen Closed Editor", self)
        reopen_action.setShortcut(QKeySequence("Ctrl+Shift+T"))
        reopen_action.triggered.connect(self._reopen_closed_editor)
        file_menu.addAction(reopen_action)

        close_editor_action = QAction("Close Editor", self)
        close_editor_action.setShortcut(QKeySequence("Ctrl+W"))
        close_editor_action.triggered.connect(self._close_active_editor)
        file_menu.addAction(close_editor_action)

        close_others_action = QAction("Close Other Editors", self)
        close_others_action.triggered.connect(self._close_other_editors)
        file_menu.addAction(close_others_action)

        close_right_action = QAction("Close Editors to the Right", self)
        close_right_action.triggered.connect(self._close_editors_to_the_right)
        file_menu.addAction(close_right_action)

        close_left_action = QAction("Close Editors to the Left", self)
        close_left_action.triggered.connect(self._close_editors_to_the_left)
        file_menu.addAction(close_left_action)

        close_saved_action = QAction("Close Saved Editors", self)
        close_saved_action.triggered.connect(self._close_saved_editors)
        file_menu.addAction(close_saved_action)

        close_all_action = QAction("Close All Editors", self)
        close_all_action.triggered.connect(self._close_all_editors)
        file_menu.addAction(close_all_action)

        revert_action = QAction("Revert File", self)
        revert_action.triggered.connect(self._revert_active_file)
        file_menu.addAction(revert_action)

        compare_action = QAction("Compare with Saved", self)
        compare_action.triggered.connect(self._compare_active_file)
        file_menu.addAction(compare_action)

        compare_clipboard_action = QAction("Compare with Clipboard", self)
        compare_clipboard_action.triggered.connect(self._compare_active_with_clipboard)
        file_menu.addAction(compare_clipboard_action)

        compare_file_action = QAction("Compare with File...", self)
        compare_file_action.triggered.connect(self._compare_active_with_file)
        file_menu.addAction(compare_file_action)

        file_menu.addSeparator()
        keybindings_action = QAction("Keyboard Shortcuts...", self)
        keybindings_action.setShortcut(QKeySequence("Ctrl+K, Ctrl+S"))
        keybindings_action.triggered.connect(self.show_keybindings_dialog)
        file_menu.addAction(keybindings_action)

        file_menu.addSeparator()
        exit_action = QAction("Exit", self)
        exit_action.setShortcut(QKeySequence.StandardKey.Quit)
        exit_action.triggered.connect(self.close)
        file_menu.addAction(exit_action)

        # -- Edit -----------------------------------------------------------
        edit_menu = menubar.addMenu("&Edit")
        self._make_editor_action(edit_menu, "Undo", "undo", "Ctrl+Z")
        self._make_editor_action(edit_menu, "Redo", "redo", "Ctrl+Y")
        edit_menu.addSeparator()
        self._make_editor_action(edit_menu, "Cut", "cut", "Ctrl+X")
        self._make_editor_action(edit_menu, "Copy", "copy", "Ctrl+C")
        self._make_editor_action(edit_menu, "Paste", "paste", "Ctrl+V")
        edit_menu.addSeparator()
        find_action = QAction("Find / Replace", self)
        find_action.setShortcut(QKeySequence("Ctrl+F"))
        find_action.triggered.connect(self._toggle_find)
        edit_menu.addAction(find_action)

        replace_action = QAction("Replace...", self)
        replace_action.setShortcut(QKeySequence("Ctrl+H"))
        replace_action.triggered.connect(lambda: self._run_editor_op("toggle_replace"))
        edit_menu.addAction(replace_action)

        find_in_files = QAction("Find in Files", self)
        find_in_files.setShortcut(QKeySequence("Ctrl+Shift+F"))
        find_in_files.triggered.connect(self._find_selection_in_files)
        edit_menu.addAction(find_in_files)

        replace_in_files = QAction("Replace in Files", self)
        replace_in_files.setShortcut(QKeySequence("Ctrl+Shift+H"))
        replace_in_files.triggered.connect(self._replace_in_files)
        edit_menu.addAction(replace_in_files)
        self._make_editor_action(edit_menu, "Find Next", "find_next", "F3")
        self._make_editor_action(edit_menu, "Find Previous", "find_prev", "Shift+F3")
        self._make_editor_action(edit_menu, "Select All Find Matches", "select_all_find_matches")
        self._make_editor_action(edit_menu, "Duplicate Selection", "duplicate_selection")
        self._make_editor_action(edit_menu, "Transpose Characters", "transpose_characters")
        self._make_editor_action(edit_menu, "Delete All Left", "delete_all_left")
        self._make_editor_action(edit_menu, "Delete All Right", "delete_all_right")
        edit_menu.addSeparator()
        self._make_editor_action(edit_menu, "Format Document", "format_document", "Shift+Alt+F")
        self._make_editor_action(edit_menu, "Format Selection", "format_selection", "Ctrl+K, Ctrl+F")
        self._make_editor_action(edit_menu, "Trim Trailing Whitespace", "trim_trailing_whitespace")
        quick_fix_action = QAction("Quick Fix…", self)
        quick_fix_action.setShortcut(QKeySequence("Ctrl+."))
        quick_fix_action.triggered.connect(self._show_quick_fix)
        edit_menu.addAction(quick_fix_action)
        self._make_editor_action(edit_menu, "Rename Symbol", "rename_symbol", "F2")
        rename_ws_action = QAction("Rename Symbol in Workspace...", self)
        rename_ws_action.triggered.connect(self.rename_symbol_in_workspace)
        edit_menu.addAction(rename_ws_action)

        # -- Selection ------------------------------------------------------
        selection_menu = menubar.addMenu("&Selection")
        self._make_editor_action(selection_menu, "Select All", "select_all", "Ctrl+A")
        self._make_editor_action(selection_menu, "Select Line", "select_line", "Ctrl+L")
        selection_menu.addSeparator()
        self._make_editor_action(selection_menu, "Move Line Up", "move_line", "Alt+Up", args=(True,))
        self._make_editor_action(selection_menu, "Move Line Down", "move_line", "Alt+Down", args=(False,))
        self._make_editor_action(selection_menu, "Copy Line Up", "copy_line_up", "Shift+Alt+Up")
        self._make_editor_action(selection_menu, "Copy Line Down", "duplicate_line", "Shift+Alt+Down")
        self._make_editor_action(selection_menu, "Delete Line", "delete_line", "Ctrl+Shift+K")
        self._make_editor_action(selection_menu, "Insert Line Above", "insert_line_above", "Ctrl+Shift+Enter")
        self._make_editor_action(selection_menu, "Insert Line Below", "insert_line_below", "Ctrl+Enter")
        self._make_editor_action(selection_menu, "Join Lines", "join_lines")
        selection_menu.addSeparator()
        self._make_editor_action(selection_menu, "Expand Selection", "expand_selection", "Shift+Alt+Right")
        self._make_editor_action(selection_menu, "Shrink Selection", "shrink_selection", "Shift+Alt+Left")
        self._make_editor_action(selection_menu, "Select to Bracket", "select_to_bracket")
        selection_menu.addSeparator()
        self._make_editor_action(selection_menu, "Toggle Line Comment", "toggle_line_comment", "Ctrl+/")
        self._make_editor_action(selection_menu, "Toggle Block Comment", "toggle_block_comment", "Shift+Alt+A")
        self._make_editor_action(selection_menu, "Indent Line", "indent_lines", "Ctrl+]")
        self._make_editor_action(selection_menu, "Outdent Line", "outdent_lines", "Ctrl+[")
        selection_menu.addSeparator()
        self._make_editor_action(
            selection_menu, "Add Cursors to Line Ends", "add_cursors_to_line_ends", "Shift+Alt+I"
        )
        self._make_editor_action(selection_menu, "Add Cursor Above", "add_cursor_above", "Ctrl+Alt+Up")
        self._make_editor_action(selection_menu, "Add Cursor Below", "add_cursor_below", "Ctrl+Alt+Down")
        self._make_editor_action(
            selection_menu, "Add Next Occurrence", "add_next_occurrence", "Ctrl+D"
        )
        self._make_editor_action(
            selection_menu, "Select All Occurrences", "select_all_occurrences", "Ctrl+Shift+L"
        )
        selection_menu.addSeparator()
        self._make_editor_action(selection_menu, "Transform to Uppercase", "transform_uppercase")
        self._make_editor_action(selection_menu, "Transform to Lowercase", "transform_lowercase")
        self._make_editor_action(selection_menu, "Transform to Title Case", "transform_titlecase")
        self._make_editor_action(selection_menu, "Transform to Snake Case", "transform_snake_case")
        self._make_editor_action(selection_menu, "Transform to Kebab Case", "transform_kebab_case")
        self._make_editor_action(selection_menu, "Transform to Camel Case", "transform_camel_case")
        self._make_editor_action(selection_menu, "Transform to Pascal Case", "transform_pascal_case")
        self._make_editor_action(selection_menu, "Sort Lines Ascending", "sort_lines_ascending")
        self._make_editor_action(selection_menu, "Sort Lines Descending", "sort_lines_descending")

        # -- View -----------------------------------------------------------
        view_menu = menubar.addMenu("&View")

        command_palette_action = QAction("Command Palette...", self)
        command_palette_action.setShortcuts(
            [QKeySequence("Ctrl+Shift+P"), QKeySequence("F1")]
        )
        command_palette_action.triggered.connect(self.show_command_palette)
        view_menu.addAction(command_palette_action)

        agent_action = QAction("Agent Workspace", self)
        agent_action.setShortcut(QKeySequence("Ctrl+Shift+A"))
        agent_action.triggered.connect(lambda: self._select_workspace("agent"))
        view_menu.addAction(agent_action)

        editor_action = QAction("Editor", self)
        editor_action.setShortcut(QKeySequence("Ctrl+E"))
        editor_action.triggered.connect(lambda: self._select_workspace("editor"))
        view_menu.addAction(editor_action)

        repo_action = QAction("Repository", self)
        repo_action.setShortcut(QKeySequence("Ctrl+Shift+Alt+R"))
        repo_action.triggered.connect(lambda: self._select_workspace("repository"))
        view_menu.addAction(repo_action)

        models_action = QAction("Ollama & Kilo Models", self)
        models_action.triggered.connect(lambda: self._select_workspace("models"))
        view_menu.addAction(models_action)

        history_action = QAction("Session History", self)
        history_action.triggered.connect(lambda: self._select_workspace("history"))
        view_menu.addAction(history_action)

        view_menu.addSeparator()
        sidebar_action = QAction("Toggle Primary Side Bar", self)
        sidebar_action.setShortcut(QKeySequence("Ctrl+B"))
        sidebar_action.setCheckable(True)
        sidebar_action.setChecked(True)
        sidebar_action.triggered.connect(self._toggle_context)
        view_menu.addAction(sidebar_action)
        self._view_sidebar_action = sidebar_action

        chat_panel_action = QAction("Toggle Agent Side Bar", self)
        chat_panel_action.setShortcut(QKeySequence("Ctrl+Alt+B"))
        chat_panel_action.setCheckable(True)
        chat_panel_action.setChecked(True)
        chat_panel_action.triggered.connect(self._toggle_chat_dock)
        view_menu.addAction(chat_panel_action)
        self._view_agent_action = chat_panel_action

        agent_chats_action = QAction("Toggle Agent Chats Side Bar", self)
        agent_chats_action.setShortcut(QKeySequence("Ctrl+Alt+S"))
        agent_chats_action.triggered.connect(self.chat_panel.toggle_agent_chats)
        view_menu.addAction(agent_chats_action)

        agent_plan_action = QAction("Toggle Agent Plan Side Bar", self)
        agent_plan_action.setShortcut(QKeySequence("Ctrl+Alt+P"))
        agent_plan_action.triggered.connect(self.chat_panel.toggle_agent_plan)
        view_menu.addAction(agent_plan_action)

        panel_action = QAction("Toggle Panel", self)
        panel_action.setShortcut(QKeySequence("Ctrl+J"))
        panel_action.setCheckable(True)
        panel_action.setChecked(False)
        panel_action.triggered.connect(self._toggle_panel)
        view_menu.addAction(panel_action)

        problems_action = QAction("Problems", self)
        problems_action.setShortcut(QKeySequence("Ctrl+Shift+M"))
        problems_action.triggered.connect(self._focus_diagnostics)
        view_menu.addAction(problems_action)

        output_action = QAction("Output", self)
        output_action.setShortcut(QKeySequence("Ctrl+Shift+U"))
        output_action.triggered.connect(lambda: self._show_panel_tab("Output"))
        view_menu.addAction(output_action)

        debug_console_action = QAction("Debug Console", self)
        debug_console_action.setShortcut(QKeySequence("Ctrl+Shift+Y"))
        debug_console_action.triggered.connect(lambda: self._show_panel_tab("Debug Console"))
        view_menu.addAction(debug_console_action)

        next_problem_action = QAction("Next Problem", self)
        next_problem_action.setShortcut(QKeySequence("F8"))
        next_problem_action.triggered.connect(lambda: self._navigate_problem(1))
        view_menu.addAction(next_problem_action)

        prev_problem_action = QAction("Previous Problem", self)
        prev_problem_action.setShortcut(QKeySequence("Shift+F8"))
        prev_problem_action.triggered.connect(lambda: self._navigate_problem(-1))
        view_menu.addAction(prev_problem_action)

        minimap_action = QAction("Show Minimap", self)
        minimap_action.setCheckable(True)
        minimap_action.setChecked(True)
        minimap_action.triggered.connect(self._toggle_minimap)
        view_menu.addAction(minimap_action)

        line_numbers_action = QAction("Show Line Numbers", self)
        line_numbers_action.setCheckable(True)
        line_numbers_action.setChecked(True)
        line_numbers_action.triggered.connect(self._toggle_line_numbers)
        view_menu.addAction(line_numbers_action)
        self._line_numbers_action = line_numbers_action

        markdown_preview_action = QAction("Open Markdown Preview", self)
        markdown_preview_action.setShortcut(QKeySequence("Ctrl+Shift+V"))
        markdown_preview_action.triggered.connect(self._open_markdown_preview)
        view_menu.addAction(markdown_preview_action)

        markdown_side_action = QAction("Open Markdown Preview to the Side", self)
        markdown_side_action.setShortcut(QKeySequence("Ctrl+K, V"))
        markdown_side_action.triggered.connect(self._open_markdown_preview_to_side)
        view_menu.addAction(markdown_side_action)

        breadcrumbs_action = QAction("Show Breadcrumbs", self)
        breadcrumbs_action.setCheckable(True)
        breadcrumbs_action.setChecked(True)
        breadcrumbs_action.toggled.connect(self._toggle_breadcrumbs)
        self._breadcrumbs_action = breadcrumbs_action
        view_menu.addAction(breadcrumbs_action)

        auto_reveal_action = QAction("Auto Reveal Active File in Explorer", self)
        auto_reveal_action.setCheckable(True)
        auto_reveal_action.setChecked(True)
        auto_reveal_action.toggled.connect(self._toggle_auto_reveal)
        view_menu.addAction(auto_reveal_action)

        whitespace_action = QAction("Render Whitespace", self)
        whitespace_action.setCheckable(True)
        whitespace_action.setChecked(
            bool(getattr(self.state.config_service.config.editor, "render_whitespace", False))
        )
        whitespace_action.triggered.connect(self._toggle_render_whitespace)
        view_menu.addAction(whitespace_action)

        rulers_action = QAction("Show Column Rulers", self)
        rulers_action.setCheckable(True)
        rulers_action.setChecked(
            bool(getattr(self.state.config_service.config.editor, "rulers", False))
        )
        rulers_action.triggered.connect(self._toggle_rulers)
        view_menu.addAction(rulers_action)

        indent_guides_action = QAction("Show Indent Guides", self)
        indent_guides_action.setCheckable(True)
        indent_guides_action.setChecked(
            bool(getattr(self.state.config_service.config.editor, "indent_guides", True))
        )
        indent_guides_action.triggered.connect(self._toggle_indent_guides)
        self._indent_guides_action = indent_guides_action
        view_menu.addAction(indent_guides_action)

        bracket_colors_action = QAction("Colorize Bracket Pairs", self)
        bracket_colors_action.setCheckable(True)
        bracket_colors_action.setChecked(
            bool(getattr(self.state.config_service.config.editor, "bracket_colorization", True))
        )
        bracket_colors_action.triggered.connect(self._toggle_bracket_colorization)
        self._bracket_colors_action = bracket_colors_action
        view_menu.addAction(bracket_colors_action)

        self._make_editor_action(view_menu, "Fold at Cursor", "fold_at_cursor", "Ctrl+Shift+[")
        self._make_editor_action(view_menu, "Unfold at Cursor", "unfold_at_cursor", "Ctrl+Shift+]")
        fold_all_action = QAction("Fold All", self)
        fold_all_action.setShortcut(QKeySequence("Ctrl+K, Ctrl+0"))
        fold_all_action.triggered.connect(lambda: self._run_editor_op("fold_all"))
        view_menu.addAction(fold_all_action)

        unfold_all_action = QAction("Unfold All", self)
        unfold_all_action.setShortcut(QKeySequence("Ctrl+K, Ctrl+J"))
        unfold_all_action.triggered.connect(lambda: self._run_editor_op("unfold_all"))
        view_menu.addAction(unfold_all_action)

        word_wrap_action = QAction("Toggle Word Wrap", self)
        word_wrap_action.setShortcut(QKeySequence("Alt+Z"))
        word_wrap_action.triggered.connect(self._toggle_word_wrap)
        view_menu.addAction(word_wrap_action)

        sticky_action = QAction("Sticky Scroll", self)
        sticky_action.setCheckable(True)
        sticky_action.setChecked(bool(getattr(self.state.config_service.config.editor, "sticky_scroll", True)))
        sticky_action.triggered.connect(self._toggle_sticky_scroll)
        view_menu.addAction(sticky_action)

        zoom_in_action = QAction("Zoom In", self)
        zoom_in_action.setShortcut(QKeySequence("Ctrl+="))
        zoom_in_action.triggered.connect(lambda: self._zoom_editor(1))
        view_menu.addAction(zoom_in_action)

        zoom_out_action = QAction("Zoom Out", self)
        zoom_out_action.setShortcut(QKeySequence("Ctrl+-"))
        zoom_out_action.triggered.connect(lambda: self._zoom_editor(-1))
        view_menu.addAction(zoom_out_action)

        zoom_reset_action = QAction("Reset Zoom", self)
        zoom_reset_action.setShortcut(QKeySequence("Ctrl+0"))
        zoom_reset_action.triggered.connect(self._reset_zoom)
        view_menu.addAction(zoom_reset_action)

        view_menu.addSeparator()
        appearance_menu = view_menu.addMenu("Appearance")
        fullscreen_action = QAction("Toggle Full Screen", self)
        fullscreen_action.setShortcut(QKeySequence("F11"))
        fullscreen_action.triggered.connect(self._toggle_fullscreen)
        appearance_menu.addAction(fullscreen_action)

        zen_action = QAction("Toggle Zen Mode", self)
        zen_action.setShortcut(QKeySequence("Ctrl+K, Z"))
        zen_action.triggered.connect(self._toggle_zen_mode)
        appearance_menu.addAction(zen_action)

        self._status_bar_action = QAction("Status Bar", self)
        self._status_bar_action.setCheckable(True)
        self._status_bar_action.setChecked(
            bool(getattr(self.state.config_service.config.sidebar, "status_bar_visible", True))
        )
        self._status_bar_action.toggled.connect(
            lambda checked: self._apply_status_bar_visibility(checked, announce=True)
        )
        appearance_menu.addAction(self._status_bar_action)

        # Depth Level: control how cinematic the 3D room feels.
        depth_menu = appearance_menu.addMenu("Depth Level")
        self._depth_level_group = QActionGroup(self)
        self._depth_level_group.setExclusive(True)
        current_depth = str(
            getattr(self.state.config_service.config, "depth_level", "balanced") or "balanced"
        )
        for key, label in (("subtle", "Subtle"), ("balanced", "Balanced"), ("cinematic", "Cinematic")):
            depth_action = QAction(label, self, checkable=True)
            depth_action.setData(key)
            depth_action.setChecked(current_depth == key)
            depth_action.triggered.connect(lambda _checked=False, k=key: self._set_depth_level(k))
            self._depth_level_group.addAction(depth_action)
            depth_menu.addAction(depth_action)

        # VS Code parity: move the primary side bar to the right.
        side_menu = appearance_menu.addMenu("Side Bar Position")
        self._sidebar_position_group = QActionGroup(self)
        self._sidebar_position_group.setExclusive(True)
        current_side = str(getattr(self.state.config_service.config.sidebar, "position", "left") or "left")
        for key, label in (("left", "Left"), ("right", "Right")):
            side_action = QAction(label, self, checkable=True)
            side_action.setData(key)
            side_action.setChecked(current_side == key)
            side_action.triggered.connect(lambda _checked=False, k=key: self._set_sidebar_position(k))
            self._sidebar_position_group.addAction(side_action)
            side_menu.addAction(side_action)

        # VS Code parity: move the bottom panel (Terminal / Output / Problems).
        panel_pos_menu = appearance_menu.addMenu("Panel Position")
        self._panel_position_group = QActionGroup(self)
        self._panel_position_group.setExclusive(True)
        current_panel_side = str(
            getattr(self.state.config_service.config.sidebar, "panel_position", "bottom") or "bottom"
        )
        for key, label in (("bottom", "Bottom"), ("right", "Right"), ("top", "Top")):
            panel_pos_action = QAction(label, self, checkable=True)
            panel_pos_action.setData(key)
            panel_pos_action.setChecked(current_panel_side == key)
            panel_pos_action.triggered.connect(lambda _checked=False, k=key: self._set_panel_position(k))
            self._panel_position_group.addAction(panel_pos_action)
            panel_pos_menu.addAction(panel_pos_action)

        # VS Code parity: dock the activity rail on either edge or hide it.
        activity_menu = appearance_menu.addMenu("Activity Bar Position")
        self._activity_bar_position_group = QActionGroup(self)
        self._activity_bar_position_group.setExclusive(True)
        current_activity = str(
            getattr(self.state.config_service.config.sidebar, "activity_bar_position", "left") or "left"
        )
        for key, label in (("left", "Left"), ("right", "Right"), ("hidden", "Hidden")):
            activity_action = QAction(label, self, checkable=True)
            activity_action.setData(key)
            activity_action.setChecked(current_activity == key)
            activity_action.triggered.connect(
                lambda _checked=False, k=key: self._set_activity_bar_position(k)
            )
            self._activity_bar_position_group.addAction(activity_action)
            activity_menu.addAction(activity_action)

        # VS Code parity: comfortable / compact interface density.
        density_menu = appearance_menu.addMenu("UI Density")
        self._density_group = QActionGroup(self)
        self._density_group.setExclusive(True)
        current_density = str(getattr(self.state.config_service.config, "ui_density", "comfortable") or "comfortable")
        for key, label in (("comfortable", "Comfortable"), ("compact", "Compact")):
            density_action = QAction(label, self, checkable=True)
            density_action.setData(key)
            density_action.setChecked(current_density == key)
            density_action.triggered.connect(lambda _checked=False, k=key: self._set_ui_density(k))
            self._density_group.addAction(density_action)
            density_menu.addAction(density_action)

        theme_menu = appearance_menu.addMenu("Theme")
        self.theme_group = QActionGroup(self)
        self.theme_group.setExclusive(True)
        current_theme = self.state.config_service.config.theme
        for key, label in (
            ("dark", "Dark"),
            ("light", "Light"),
            ("cyber", "Cyber"),
            ("system", "System"),
            ("cursor", "Cursor"),
            ("aurora", "Aurora"),
            ("kali", "KALI"),
            ("nord", "Nord"),
            ("solar", "Solar"),
            ("sakura", "Sakura"),
            ("obsidian", "Obsidian"),
        ):
            action = QAction(label, self, checkable=True)
            action.setChecked(current_theme == key)
            action.triggered.connect(lambda _checked, k=key: self.set_theme(k))
            self.theme_group.addAction(action)
            theme_menu.addAction(action)

        view_menu.addSeparator()
        split_action = QAction("Split Editor Right", self)
        split_action.setShortcut(QKeySequence("Ctrl+\\"))
        split_action.triggered.connect(self._toggle_split_editor)
        view_menu.addAction(split_action)

        third_split_action = QAction("Split Editor into Three Groups", self)
        third_split_action.setShortcut(QKeySequence("Ctrl+Alt+\\"))
        third_split_action.triggered.connect(self._toggle_third_editor_group)
        view_menu.addAction(third_split_action)

        fourth_split_action = QAction("Split Editor into Four Groups", self)
        fourth_split_action.setShortcut(QKeySequence("Ctrl+Alt+Shift+\\"))
        fourth_split_action.triggered.connect(self._toggle_fourth_editor_group)
        view_menu.addAction(fourth_split_action)

        vertical_split_action = QAction("Split Editor Down", self)
        vertical_split_action.setShortcut(QKeySequence("Ctrl+K, Ctrl+\\"))
        vertical_split_action.triggered.connect(self._toggle_vertical_split_editor)
        view_menu.addAction(vertical_split_action)

        self._maximize_group_action = QAction("Maximize Editor Group", self)
        self._maximize_group_action.setShortcut(QKeySequence("Ctrl+Alt+E"))
        self._maximize_group_action.setCheckable(True)
        self._maximize_group_action.triggered.connect(self._toggle_maximize_editor_group)
        view_menu.addAction(self._maximize_group_action)

        next_editor_action = QAction("Open Next Editor", self)
        next_editor_action.setShortcut(QKeySequence("Ctrl+PageDown"))
        next_editor_action.triggered.connect(lambda: self._cycle_editor_tab(1))
        view_menu.addAction(next_editor_action)

        prev_editor_action = QAction("Open Previous Editor", self)
        prev_editor_action.setShortcut(QKeySequence("Ctrl+PageUp"))
        prev_editor_action.triggered.connect(lambda: self._cycle_editor_tab(-1))
        view_menu.addAction(prev_editor_action)

        focus_next_group = QAction("Focus Next Editor Group", self)
        focus_next_group.triggered.connect(lambda: self._focus_adjacent_editor_group(1))
        view_menu.addAction(focus_next_group)

        focus_prev_group = QAction("Focus Previous Editor Group", self)
        focus_prev_group.triggered.connect(lambda: self._focus_adjacent_editor_group(-1))
        view_menu.addAction(focus_prev_group)

        layout_presets_menu = view_menu.addMenu("Layout Presets")
        for preset_key, preset_label in self._LAYOUT_PRESETS:
            preset_action = layout_presets_menu.addAction(preset_label)
            preset_action.triggered.connect(
                lambda _checked=False, k=preset_key: self._apply_layout_preset(k)
            )

        # -- Go -------------------------------------------------------------
        go_menu = menubar.addMenu("&Go")
        back_action = QAction("Back", self)
        back_action.setShortcut(QKeySequence("Alt+Left"))
        back_action.triggered.connect(self._go_back)
        go_menu.addAction(back_action)

        forward_action = QAction("Forward", self)
        forward_action.setShortcut(QKeySequence("Alt+Right"))
        forward_action.triggered.connect(self._go_forward)
        go_menu.addAction(forward_action)

        go_menu.addSeparator()
        quick_open_action = QAction("Go to File...", self)
        quick_open_action.setShortcut(QKeySequence("Ctrl+P"))
        quick_open_action.triggered.connect(self.show_quick_open)
        go_menu.addAction(quick_open_action)

        goto_line_action = QAction("Go to Line/Column...", self)
        goto_line_action.setShortcut(QKeySequence("Ctrl+G"))
        goto_line_action.triggered.connect(self._go_to_line)
        go_menu.addAction(goto_line_action)

        definition_action = QAction("Go to Definition", self)
        definition_action.setShortcut(QKeySequence("F12"))
        definition_action.triggered.connect(self._go_to_definition)
        go_menu.addAction(definition_action)

        definition_side_action = QAction("Go to Definition to the Side", self)
        definition_side_action.setShortcut(QKeySequence("Ctrl+K, F12"))
        definition_side_action.triggered.connect(self._go_to_definition_to_side)
        go_menu.addAction(definition_side_action)

        peek_action = QAction("Peek Definition", self)
        peek_action.setShortcut(QKeySequence("Alt+F12"))
        peek_action.triggered.connect(self._peek_definition)
        go_menu.addAction(peek_action)

        implementation_action = QAction("Go to Implementation", self)
        implementation_action.setShortcut(QKeySequence("Ctrl+F12"))
        implementation_action.triggered.connect(self._go_to_implementation)
        go_menu.addAction(implementation_action)

        references_action = QAction("Find All References", self)
        references_action.setShortcut(QKeySequence("Shift+F12"))
        references_action.triggered.connect(self._find_all_references)
        go_menu.addAction(references_action)

        bracket_action = QAction("Go to Bracket", self)
        bracket_action.setShortcut(QKeySequence("Ctrl+Shift+\\"))
        bracket_action.triggered.connect(self._go_to_bracket)
        go_menu.addAction(bracket_action)

        symbol_action = QAction("Go to Symbol in Editor...", self)
        symbol_action.setShortcut(QKeySequence("Ctrl+Shift+O"))
        symbol_action.triggered.connect(self._go_to_symbol)
        go_menu.addAction(symbol_action)

        workspace_symbol_action = QAction("Go to Symbol in Workspace...", self)
        workspace_symbol_action.setShortcut(QKeySequence("Ctrl+T"))
        workspace_symbol_action.triggered.connect(self._go_to_workspace_symbol)
        go_menu.addAction(workspace_symbol_action)

        last_edit_action = QAction("Go to Last Edit Location", self)
        last_edit_action.setShortcut(QKeySequence("Ctrl+K, Ctrl+Q"))
        last_edit_action.triggered.connect(self._go_to_last_edit_location)
        go_menu.addAction(last_edit_action)

        go_menu.addSeparator()
        search_view_action = QAction("Search", self)
        search_view_action.triggered.connect(lambda: self._focus_explorer_tab(TAB_SEARCH))
        go_menu.addAction(search_view_action)

        # -- Run ------------------------------------------------------------
        run_menu = menubar.addMenu("&Run")
        run_file_action = QAction("Run Active File in Terminal", self)
        run_file_action.setShortcut(QKeySequence("Ctrl+F5"))
        run_file_action.triggered.connect(self._run_active_file_in_terminal)
        run_menu.addAction(run_file_action)

        run_selection_action = QAction("Run Selected Text in Terminal", self)
        run_selection_action.triggered.connect(self._run_selected_text_in_terminal)
        run_menu.addAction(run_selection_action)

        start_debug_action = QAction("Start Debugging", self)
        start_debug_action.setShortcut(QKeySequence("F5"))
        start_debug_action.triggered.connect(self._start_debugging)
        run_menu.addAction(start_debug_action)

        stop_debug_action = QAction("Stop", self)
        stop_debug_action.setShortcut(QKeySequence("Shift+F5"))
        stop_debug_action.triggered.connect(self._stop_debugging)
        run_menu.addAction(stop_debug_action)

        restart_debug_action = QAction("Restart", self)
        restart_debug_action.setShortcut(QKeySequence("Ctrl+Shift+F5"))
        restart_debug_action.triggered.connect(self._restart_debugging)
        run_menu.addAction(restart_debug_action)

        step_over_action = QAction("Step Over", self)
        step_over_action.setShortcut(QKeySequence("F10"))
        step_over_action.triggered.connect(lambda _checked=False: self._debug_step_over())
        run_menu.addAction(step_over_action)

        step_into_action = QAction("Step Into", self)
        step_into_action.setShortcut(QKeySequence("F11"))
        step_into_action.triggered.connect(lambda _checked=False: self._debug_step_into())
        run_menu.addAction(step_into_action)

        step_out_action = QAction("Step Out", self)
        step_out_action.setShortcut(QKeySequence("Shift+F11"))
        step_out_action.triggered.connect(lambda _checked=False: self._debug_step_out())
        run_menu.addAction(step_out_action)

        toggle_bp_action = QAction("Toggle Breakpoint", self)
        toggle_bp_action.setShortcut(QKeySequence("F9"))
        toggle_bp_action.triggered.connect(self._toggle_breakpoint)
        run_menu.addAction(toggle_bp_action)
        run_menu.addSeparator()

        checks_action = QAction("Run Checks", self)
        checks_action.setShortcut(QKeySequence("Ctrl+Shift+R"))
        checks_action.triggered.connect(self._on_chat_run_checks)
        run_menu.addAction(checks_action)

        run_menu.addSeparator()
        review_action = QAction("Agent: Review Active File", self)
        review_action.triggered.connect(lambda: self._trigger_editor_action("review"))
        run_menu.addAction(review_action)

        explain_action = QAction("Agent: Explain Selection or File", self)
        explain_action.triggered.connect(lambda: self._trigger_editor_action("explain"))
        run_menu.addAction(explain_action)

        docs_action = QAction("Agent: Generate Docstrings", self)
        docs_action.triggered.connect(lambda: self._trigger_editor_action("docs"))
        run_menu.addAction(docs_action)

        # -- Terminal -------------------------------------------------------
        terminal_menu = menubar.addMenu("&Terminal")
        new_terminal_action = QAction("New Terminal", self)
        new_terminal_action.setShortcut(QKeySequence("Ctrl+Shift+`"))
        new_terminal_action.triggered.connect(self._new_terminal)
        terminal_menu.addAction(new_terminal_action)

        toggle_terminal_action = QAction("Toggle Terminal", self)
        toggle_terminal_action.setShortcut(QKeySequence("Ctrl+`"))
        toggle_terminal_action.triggered.connect(self._toggle_terminal)
        terminal_menu.addAction(toggle_terminal_action)

        split_terminal_action = QAction("Split Terminal", self)
        split_terminal_action.setShortcut(QKeySequence("Ctrl+Shift+5"))
        split_terminal_action.triggered.connect(self._toggle_terminal_split)
        terminal_menu.addAction(split_terminal_action)

        clear_terminal_action = QAction("Clear Terminal", self)
        clear_terminal_action.triggered.connect(self._clear_terminal)
        terminal_menu.addAction(clear_terminal_action)

        kill_terminal_action = QAction("Kill Terminal", self)
        kill_terminal_action.triggered.connect(self._kill_terminal)
        terminal_menu.addAction(kill_terminal_action)

        terminal_menu.addSeparator()
        terminal_menu.addAction(self.terminal_dock.toggleViewAction())
        terminal_menu.addAction(self.explorer_dock.toggleViewAction())
        terminal_menu.addAction(self.chat_dock.toggleViewAction())

        # -- Tools (AI-native extras) --------------------------------------
        tools_menu = menubar.addMenu("&Tools")
        palette_k_action = QAction("Command Palette (Ctrl+K)", self)
        palette_k_action.setShortcut(QKeySequence("Ctrl+K"))
        palette_k_action.triggered.connect(self.show_command_palette)
        tools_menu.addAction(palette_k_action)

        model_action = QAction("AI Model...", self)
        model_action.setShortcut(QKeySequence("Ctrl+Alt+M"))
        model_action.triggered.connect(self.open_model_dialog)
        tools_menu.addAction(model_action)

        history_tool_action = QAction("Session History...", self)
        history_tool_action.triggered.connect(self.open_history)
        tools_menu.addAction(history_tool_action)

        settings_action = QAction("Settings...", self)
        settings_action.setShortcut(QKeySequence("Ctrl+,"))
        settings_action.triggered.connect(self.open_settings)
        tools_menu.addAction(settings_action)

        settings_json_action = QAction("Settings (JSON)...", self)
        settings_json_action.triggered.connect(self.open_settings_json)
        tools_menu.addAction(settings_json_action)

        export_settings_action = QAction("Export Settings...", self)
        export_settings_action.triggered.connect(self.export_settings_sync)
        tools_menu.addAction(export_settings_action)

        import_settings_action = QAction("Import Settings...", self)
        import_settings_action.triggered.connect(self.import_settings_sync)
        tools_menu.addAction(import_settings_action)

        # -- Help -----------------------------------------------------------
        help_menu = menubar.addMenu("&Help")
        help_palette_action = QAction("Keyboard Shortcuts / Command Palette", self)
        help_palette_action.triggered.connect(self.show_command_palette)
        help_menu.addAction(help_palette_action)
        help_menu.addSeparator()
        about_action = QAction(f"About {APP_DISPLAY_NAME}", self)
        about_action.triggered.connect(self.show_about)
        help_menu.addAction(about_action)
