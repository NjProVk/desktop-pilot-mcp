# Connection examples

| File | Client |
|---|---|
| `claude_desktop_config.windows.json` | Claude Desktop on Windows. Use this as the contents of `%APPDATA%\Claude\claude_desktop_config.json`. |
| `claude_desktop_config.linux.json` | Claude Desktop or any client on Linux. Replace the path and `DISPLAY`. On Wayland, add `WAYLAND_DISPLAY` and `XDG_RUNTIME_DIR`. |
| `claude_code.mcp.json` | Claude Code. Save as `.mcp.json` in the project root or run `claude mcp add desktop-pilot -- <path to desktop-pilot.exe>`. |
| `uv_run.mcp.json` | Any client. Starts the server through `uv run`, which installs dependencies automatically. The first launch takes longer. |

Cursor (`~/.cursor/mcp.json`), Windsurf, Cline, and most other MCP clients also support the `mcpServers` format with `command`/`args`/`env`.

To test the connection without a client:

```powershell
cd desktop-pilot-mcp
uv run desktop-pilot diagnose
```
