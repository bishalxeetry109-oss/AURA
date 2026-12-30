# Explorer Keyboard Open

Pressing Enter on a file or folder in the Explorer file tree now activates the
item exactly like a double-click: files open in the editor and folders expand.

Implementation: wired `QTreeView.activated` to the existing double-click handler
in `src/aura/ui/widgets/project_explorer.py`.
