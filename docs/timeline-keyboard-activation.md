# Timeline Keyboard Activation

Pressing Enter on an Explorer Timeline entry now opens its version diff,
matching a mouse click (`itemActivated` is wired alongside `itemClicked`).

Implementation: `TimelineView` in `src/aura/ui/widgets/timeline_view.py`.
Tests: `tests/ui/test_timeline.py`.
