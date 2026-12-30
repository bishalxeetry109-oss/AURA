# Custom terminal profiles

Terminal profiles can now be defined in Settings → Terminal and appear at the
top of the New Terminal dropdown.

## Behaviour

- `terminal.profiles` stores a list of `{name, command}` objects in the
  configuration.
- Settings accepts a compact `Name=command; Name2=command` string (newlines
  are also accepted as separators).
- Custom profiles are listed before the built-in PowerShell, Command Prompt,
  PowerShell 7, Git Bash and Default entries, and duplicate built-in labels
  are skipped.
- Changing profiles rebuilds the dropdown menu immediately.

## API

- `TerminalPanel.available_profiles()`
- `TerminalPanel.set_preferences(shell, font_family, font_size, profiles=None)`
- `SettingsWorkspace._parse_terminal_profiles(text)`
