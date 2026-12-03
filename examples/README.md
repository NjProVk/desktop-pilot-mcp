# Примеры подключения

| Файл | Клиент |
|---|---|
| `claude_desktop_config.windows.json` | Claude Desktop на Windows: содержимое для `%APPDATA%\Claude\claude_desktop_config.json` |
| `claude_desktop_config.linux.json` | Claude Desktop / любой клиент на Linux: замените путь и `DISPLAY` (на Wayland добавьте `WAYLAND_DISPLAY`, `XDG_RUNTIME_DIR`) |
| `claude_code.mcp.json` | Claude Code: положите как `.mcp.json` в корень проекта или выполните `claude mcp add desktop-pilot -- <путь к desktop-pilot.exe>` |
| `uv_run.mcp.json` | Любой клиент, запуск через `uv run` (сам ставит зависимости; первый старт дольше) |

Формат `mcpServers` с `command`/`args`/`env` понимают также Cursor (`~/.cursor/mcp.json`), Windsurf,
Cline и большинство других MCP-клиентов.

Проверить подключение без клиента:

```powershell
cd mcp\desktop-pilot
uv run desktop-pilot diagnose
```
