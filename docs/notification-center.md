# Notification center

The status-bar **Notifications** entry and the palette command
`View: Show Notifications` now open a VS Code-style notification center
instead of a flat menu.

- `NotificationCenter` (`widgets/notifications.py`) is a modal dialog with a
  header count, a scrollable list of cards (kind icon, title, body,
  `Kind · HH:MM` stamp) and a footer **Clear All** button.
- Newest notifications appear first; every notification is recorded with its
  arrival time by `MainWindow.notify`.
- Each card has a dismiss button that removes just that notification from the
  history and refreshes the status-bar counter; **Clear All** empties the
  history and the dialog shows its `No notifications` empty state.
- Opening the center marks notifications as read (the unread counter resets).
- Toasts above the status bar are unchanged.

Tests: `tests/ui/test_notification_center.py` (3 passed) plus the existing
`tests/ui/test_outline_notifications.py` (3 passed).
