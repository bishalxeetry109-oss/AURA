# Extensions View

A VS Code-style Extensions sidebar view listing what this installation can do,
backed by real state rather than a remote marketplace API.

## View (`src/aura/ui/widgets/extensions_view.py`)

- **Activity rail** — new `Extensions` entry (grid icon) between Run and Debug
  and Plan; opens the `extensions` view in the Explorer sidebar.
- **Search + Refresh** — search filters cards by name, description, or badge;
  refresh re-reads the MCP manager.
- **Cards** — each `ExtensionCard` shows an icon, name, badge, description and
  an optional action button:
  - **MCP tool servers** (from `state.mcp_manager.servers()`) appear with an
    `MCP` badge and an `Enable` / `Disable` button wired to the real
    `MCPManager.set_enabled()` call; disabled servers get a `Disabled` badge.
  - **Built-in capabilities** carry a `Built-in` badge: Python language
    support, Git, KALI Agent, Local Models, Integrated Terminal, and Run and
    Debug.
- Empty state and live count label (`N extensions`).

## Wiring

`MainWindow` creates the view, passes it to `ExplorerPanel`, connects
`extension_toggled` → `_on_extension_toggled` (persists the MCP enabled flag,
refreshes, raises a toast) and `refresh_requested` → `_refresh_extensions`.
The view refreshes once during startup.

## Marketplace installs (local curated catalog)

`src/aura/core/extension_catalog.py` holds a curated offline catalog of MCP
servers (Filesystem, Web Fetch, Memory, Sequential Thinking, Time) with their
`command` / `args`. The Extensions view lists any catalog entry that is not
already configured with an **Install** button; installing writes a real
`MCPServerConfig` through `MCPManager.add_server` (substituting `{workspace}`
for the open folder) and refreshes the view so the entry switches to the normal
Enable/Disable MCP card. No package is downloaded until the server connects.

Scope note: the catalog is local and curated; it is not a remote marketplace
and never fetches extension listings over the network. Custom MCP servers
remain in Settings → MCP Servers.

## Tests

`tests/ui/test_extensions_view.py` covers listing + search filtering, toggle
signal and manager state response, and the view hosted inside `ExplorerPanel`.
