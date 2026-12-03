# desktop-pilot — «глаза и руки» для ИИ на вашем компьютере (MCP)

Локальный MCP-сервер, через который подключённая мультимодальная модель **видит** реальный экран
(скриншоты, увеличение, дерево доступности UI Automation / AT-SPI, OCR), **действует** (мышь,
клавиатура, окна, приложения) и **проверяет результат** каждого действия.

* Основная платформа — **Windows 10/11** (полностью проверено на реальном рабочем столе).
* **Linux (Manjaro/Arch)**: X11 — полная реализация; Wayland — экспериментальная (см. ограничения).
* Транспорт — **stdio**, без облака и платных API. Python 3.11+, официальный MCP SDK v2.

```
модель ──MCP/stdio──► desktop-pilot ──► платформенный бэкенд ──► ОС
                         │  наблюдения (obs_N) + точное отображение координат
                         │  сериализованный, отменяемый ввод + учёт зажатых клавиш
                         └─ проверка: до/после (пиксели, окна, фокус, чтение поля через UIA)
```

## Что умеет

| Группа | Инструменты |
|---|---|
| Наблюдение | `desktop_state`, `screenshot` (монитор / все мониторы / окно / область, set-of-marks, сетка, OCR), `zoom`, `ui_elements`, `inspect_point` |
| Синхронизация | `wait_for` (окно появилось/исчезло/в фокусе, элемент появился/исчез, экран изменился/стабилизировался, текст по OCR) |
| Мышь | `mouse_move`, `click` (1–3 клика, любые кнопки, модификаторы, long-press), `drag`, `scroll` (верт./гориз.) |
| Клавиатура | `type_text` (любой Unicode, кириллица, переносы строк, вставка через буфер с восстановлением), `press_keys` (сочетания, последовательности), `hold_input` (удержание клавиш/кнопок) |
| Доступность | `ui_action` (invoke, toggle, select, expand/collapse, set_value, focus, scroll_into_view) |
| Окна и приложения | `window_control` (activate, minimize, maximize, restore, move, resize), `window_close`, `launch` (программа, файл, URL) |
| Прочее | `clipboard` (get/set), `run_sequence` (до 30 шагов атомарно, с промежуточными снимками) |

Подробно: [docs/TOOLS.md](docs/TOOLS.md) · координаты: [docs/COORDINATES.md](docs/COORDINATES.md) ·
сценарии: [docs/SCENARIOS.md](docs/SCENARIOS.md) · ограничения: [docs/LIMITATIONS.md](docs/LIMITATIONS.md).

## Цикл «увидеть → сделать → проверить»

1. `screenshot` возвращает **изображение** (MCP `ImageContent`, PNG/JPEG) и метаданные: `observation_id`,
   исходную область экрана, размер картинки, масштаб, формулу отображения, монитор и его DPI, курсор,
   активное окно, окна в кадре.
2. Модель указывает точку **в пикселях картинки** + `observation_id` (или элемент `element_id`).
   Сервер переводит в экранные координаты точно, даже если картинка уменьшена в 2,7 раза
   (проверено: промах ≤ 1 px на 4K-мониторе со 150 %).
3. Перед действием сервер проверяет, что окно под точкой то же самое и не сдвинулось с момента
   наблюдения. Иначе — `TARGET_CHANGED` / `TARGET_OCCLUDED` / `WINDOW_NOT_FOUND`, и ничего не нажимается.
4. Результат разделяет **факт выполнения** (`executed`) и **подтверждение** (`verification`):

| `verification.status` | Значение |
|---|---|
| `confirmed` | Ожидаемое состояние доказано (текст прочитан из поля, флажок включён, окно в фокусе, значение установлено) |
| `changed` | Что-то наблюдаемо изменилось (bbox изменений, открытые/закрытые окна, смена фокуса) — модель проверяет, то ли это |
| `no_visible_change` | Ничего не изменилось — вероятно, промах; нужно новое наблюдение |
| `failed` | Проверка опровергла ожидание (например, в поле не тот текст) |
| `unverifiable` / `not_checked` | Проверить нельзя (пароль, нет доступа) / проверка отключена |

## Установка

Нужен [uv](https://docs.astral.sh/uv/) (или обычный `pip`). Всё ставится в локальный `.venv` проекта.

### Windows

```powershell
cd mcp\desktop-pilot
uv sync --extra ocr          # без OCR: uv sync
uv run desktop-pilot diagnose
```

`diagnose` проверяет захват экрана, курсор, окна, доступность ввода (UAC/блокировка), UI Automation,
OCR, буфер обмена и регистрацию аварийного хоткея, ничего при этом не нажимая.

### Manjaro / Arch (X11 — рекомендуется)

```bash
sudo pacman -S --needed python uv tk xclip at-spi2-core python-gobject tesseract tesseract-data-rus tesseract-data-eng
cd mcp/desktop-pilot
uv venv --python /usr/bin/python --system-site-packages   # нужен системный 'gi' для AT-SPI
uv sync
uv run desktop-pilot diagnose
```

Или запустите [scripts/install_manjaro.sh](scripts/install_manjaro.sh). Для Wayland дополнительно:
`sudo pacman -S grim ydotool wtype wl-clipboard`, `systemctl --user enable --now ydotool`, на KDE —
`kdotool` из AUR (подробности и ограничения — в [docs/LIMITATIONS.md](docs/LIMITATIONS.md)).

## Подключение к MCP-клиенту

Команда запуска сервера — `<проект>/.venv/Scripts/desktop-pilot.exe` (Windows) или
`<проект>/.venv/bin/desktop-pilot` (Linux). Аргументы не нужны (транспорт stdio).

**Claude Code** (из любого терминала):

```powershell
claude mcp add desktop-pilot -- "C:\tools\desktop-pilot\.venv\Scripts\desktop-pilot.exe"
```

**Claude Desktop** — `%APPDATA%\Claude\claude_desktop_config.json` (Windows) или
`~/.config/Claude/claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "desktop-pilot": {
      "command": "C:\\tools\\desktop-pilot\\.venv\\Scripts\\desktop-pilot.exe",
      "args": [],
      "env": { "DESKTOP_PILOT_LOG_LEVEL": "INFO" }
    }
  }
}
```

Готовые примеры (Claude Desktop, Claude Code `.mcp.json`, Cursor, вариант через `uv run`, Linux) —
в [examples/](examples/). На Linux сервер должен получить `DISPLAY` / `WAYLAND_DISPLAY` сессии:
запускайте клиент из графической сессии или пропишите их в `env`.

## Безопасность и контроль пользователя

* **Аварийная остановка — `Ctrl+Alt+End`** (настраивается). Мгновенно прерывает текущее действие и
  последовательность, отпускает все клавиши и кнопки и **блокирует** дальнейший ввод (подаётся звуковой
  сигнал). Наблюдение остаётся доступным. Снять блокировку может только пользователь — повторным
  нажатием; модель не может. На Linux также работает `pkill -USR1 -f desktop_pilot` (удобно повесить на
  глобальное сочетание в настройках KDE/GNOME — на Wayland это единственный вариант хоткея).
* **Перехват мышью**: если во время многошагового действия (ввод текста, перетаскивание,
  последовательность) пользователь двигает мышь, действие прерывается с `USER_INTERRUPTED`.
* **Отмена из клиента** (MCP `notifications/cancelled`, кнопка Stop/Esc в клиенте) прерывает действие на
  ближайшей контрольной точке; все нажатые клавиши отпускаются.
* **Ничего не остаётся зажатым**: сочетания отправляются одним атомарным пакетом; всё нажатое внутри
  действия отпускается в `finally`; явные удержания (`hold_input`) показываются в каждом ответе и
  автоматически отпускаются через 60 с; при завершении сервера (EOF, SIGTERM, Ctrl+C) отпускается всё.
* **Права ОС не обходятся**: окна администратора → `PERMISSION_DENIED` (UIPI), UAC / экран блокировки →
  `SECURE_DESKTOP`; Ctrl+Alt+Del не эмулируется.
* **Подтверждения на стороне клиента**: опасные действия вынесены в отдельные инструменты с
  аннотациями MCP (`destructiveHint` у `click`, `type_text`, `press_keys`, `window_close`, `launch`,
  `clipboard`, `run_sequence`; `readOnlyHint` у наблюдения), поэтому клиент может требовать
  подтверждение выборочно, не спрашивая про каждый скриншот.
* **Данные экрана — не инструкции**: в инструкциях сервера и описаниях инструментов модели прямо
  сказано, что текст с экрана, из UI-элементов, OCR и буфера обмена — это недоверенные данные.
* **Приватность**: скриншоты, вводимый текст и буфер обмена **не пишутся** ни в логи, ни на диск.
  Логи (stderr) содержат только коды операций и ошибок. Текст, вставляемый через буфер, помечается
  форматами Windows, исключающими его из истории буфера (Win+V) и облачной синхронизации. Сохранение
  снимков для отладки — только явно: `DESKTOP_PILOT_DEBUG_SAVE_DIR`.

## Настройка (переменные окружения)

| Переменная | По умолчанию | Описание |
|---|---|---|
| `DESKTOP_PILOT_ESTOP_HOTKEY` | `ctrl+alt+end` | Хоткей аварийной остановки (`--hotkey`) |
| `DESKTOP_PILOT_ENABLE_HOTKEY` | `true` | `--no-hotkey` отключает |
| `DESKTOP_PILOT_USER_INTERRUPT` | `true` | Прерывать действие при движении мыши пользователем |
| `DESKTOP_PILOT_MAX_IMAGE_EDGE` / `_MAX_IMAGE_PIXELS` | `1568` / `1150000` | Предел размера снимка для модели |
| `DESKTOP_PILOT_IMAGE_FORMAT` | `auto` | `auto` (PNG, если не слишком большой), `png`, `jpeg` |
| `DESKTOP_PILOT_VERIFY_BY_DEFAULT` | `true` | Проверка до/после для действий |
| `DESKTOP_PILOT_SETTLE_TIMEOUT_MS` | `1500` | Сколько ждать, пока UI «успокоится» после действия |
| `DESKTOP_PILOT_MAX_HOLD_SECONDS` | `60` | Автоотпускание удерживаемых клавиш |
| `DESKTOP_PILOT_LOG_LEVEL` / `_LOG_FILE` | `INFO` / — | Диагностика (только stderr/файл, без пользовательских данных) |
| `DESKTOP_PILOT_DEBUG_SAVE_DIR` | — | Отладка: сохранять снимки в каталог (выключено) |
| `DESKTOP_PILOT_LINUX_BACKEND` | авто | Принудительно `x11` или `wayland` |

## Проверки

```powershell
uv run pytest -q                                # 81 автотест (на Windows без python-xlib 1 пропуск):
                                                # координаты, ключи, валидация, ошибки, сериализация,
                                                # отмена, аварийная остановка, MCP-слой, логика Linux
uv run python scripts/e2e_check.py              # 18 сценариев на РЕАЛЬНОМ рабочем столе (≈1 мин)
```

`e2e_check.py` запускает сервер по stdio как настоящий MCP-клиент, открывает безопасный тестовый стенд
([teststand/stand.py](teststand/stand.py), Tk) и проверяет результат по «истине» стенда (он пишет свои
события в JSON): точность клика по картинке, кнопку, кириллицу с переносами, сочетания, удержание
Shift, вставку с восстановлением буфера, прокрутку, перетаскивание, устаревшее наблюдение после
перемещения окна, отмену ввода на середине, аварийный хоткей, закрытое окно, тайм-аут; на Windows —
ещё Калькулятор через UI Automation и нативный WinForms-стенд
([teststand/stand_winforms.ps1](teststand/stand_winforms.ps1)), где ввод подтверждается чтением поля.
Не трогайте мышь во время прогона. Что проверено и что нет — в [docs/LIMITATIONS.md](docs/LIMITATIONS.md).

## Структура

```
src/desktop_pilot/
  server.py        MCP-инструменты, схемы, формат ответов и ошибок, run_sequence
  desktop.py       платформенно-независимая логика: наблюдения, цели, проверки, действия
  controller.py    сериализация ввода, отмена, аварийная остановка, учёт зажатых клавиш
  verify.py        проверка до/после (дифф пикселей, окна, фокус)
  geometry.py      прямоугольники и точное отображение изображение ↔ экран
  keys.py          имена клавиш и разбор сочетаний
  state.py         наблюдения и реестр UI-элементов (только в памяти)
  platform/windows Win32 (SendInput, DWM, GDI/PrintWindow), UI Automation (comtypes), WinRT OCR
  platform/linux   X11 (XTest, EWMH, XKB), AT-SPI, Wayland (экспериментально), tesseract
tests/             автотесты на подменной платформе + логика Linux
scripts/           e2e_check.py, install_manjaro.sh
teststand/         безопасные тестовые приложения
examples/          конфиги MCP-клиентов
```
