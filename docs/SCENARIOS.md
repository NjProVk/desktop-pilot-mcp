# Примеры сценариев

Вызовы показаны как `инструмент {аргументы}`; ответы сокращены.

## 1. Нажать кнопку, найденную на скриншоте

```
screenshot {}
→ observation_id "obs_4", image 1430×804, scale 0.3724, foreground "Параметры"
   (модель видит кнопку «Применить» около пикселя (1210, 742))
click {"x": 1210, "y": 742, "observation_id": "obs_4"}
→ executed, target.screen [3250, 1993], clicked_on {role: "button", name: "Применить"},
  verification {status: "changed", screen.changed_bbox {...}}
```

Если `clicked_on` показывает не то, что ожидалось, или `no_visible_change` — посмотрите заново:
`zoom {"observation_id": "obs_4", "x": 1150, "y": 710, "width": 120, "height": 60}`.

## 2. Через дерево доступности (надёжнее координат)

```
ui_elements {"window_id": "win:0x2a0c4", "role": "button", "name": "сохран"}
→ elements [{id: "e31", role: "button", name: "Сохранить", center: [1880, 1290], actions: ["invoke", ...]}]
click {"element_id": "e31"}                 # физический клик по центру живого элемента
# или без мыши, даже если окно в фоне:
ui_action {"element_id": "e31", "action": "invoke"}
```

`screenshot {"window_id": "...", "marks": true}` рисует номера на всех интерактивных элементах и
возвращает `marks: [{mark: 7, element_id: "e44", role, name}]` — удобно сопоставить картинку и id.

## 3. Ввести многострочный текст в нужное поле

```
desktop_state {"title_contains": "Блокнот"}            → window id "win:0x5b0a2"
ui_elements {"window_id": "win:0x5b0a2", "role": "document"} → e12
type_text {"element_id": "e12", "window_id": "win:0x5b0a2",
           "text": "Привет, мир!\nВторая строка — ёЁ ✓"}
→ typed_chars 33, target.focused_element {role: "document"},
  verification {status: "confirmed", confirmed_checks: ["the focused field now contains the typed text"]}
```

Для чатов, где Enter отправляет сообщение: `"newline": "shift_enter"`. Длинный текст быстрее:
`"method": "paste"` (буфер пользователя будет восстановлен).

## 4. Сочетания клавиш и проверка результата

```
press_keys {"keys": "ctrl+s", "window_id": "win:0x5b0a2"}
wait_for {"condition": "window_exists", "title": "Сохранение", "timeout_ms": 5000}
→ satisfied, window {...}
```

## 5. Прокрутка до элемента

```
scroll {"x": 700, "y": 400, "observation_id": "obs_9", "dy": 5}
→ verification {status: "confirmed", scroll_percent: {before: [-1, 0], after: [-1, 18.4]}}
# или
ui_action {"element_id": "e88", "action": "scroll_into_view"}
```

## 6. Перетаскивание

```
screenshot {"window_id": "win:0x3c1"}                  → obs_12
drag {"start_x": 140, "start_y": 520, "end_x": 610, "end_y": 300, "observation_id": "obs_12"}
→ verification {status: "changed", screen.changed_bbox {...}}
```

Выделение нескольких файлов: `hold_input {"action":"down","keys":["ctrl"]}` → несколько `click` →
`hold_input {"action":"up","keys":["ctrl"]}`.

## 7. Запустить приложение и дождаться окна

```
launch {"target": "calc"}
→ new_windows [{id: "win:0x1e0f2", title: "Калькулятор"}], verification confirmed
ui_elements {"window_id": "win:0x1e0f2", "automation_id": "num7Button"}
```

## 8. Атомарная короткая последовательность

```json
run_sequence {"steps": [
  {"tool": "window_control", "args": {"window_id": "win:0x5b0a2", "action": "activate"}},
  {"tool": "press_keys",     "args": {"keys": "ctrl+home"}},
  {"tool": "type_text",      "args": {"text": "# Заголовок\n", "window_id": "win:0x5b0a2"}},
  {"tool": "screenshot",     "args": {"window_id": "win:0x5b0a2"}}
]}
→ completed_steps 4, results [...], 1 изображение
```

Все шаги проверяются до начала; при ошибке выполнение останавливается, ничего не остаётся зажатым.

## 9. Обработка изменившегося экрана

```
click {"x": 300, "y": 200, "observation_id": "obs_3"}
→ error TARGET_CHANGED: "window 'Проводник' moved or resized since the observation"
screenshot {}   → obs_5 ... повторить с новыми координатами
```

## 10. Пользователь вмешался

```
type_text {...}
→ error USER_INTERRUPTED (пользователь двинул мышь)  или  EMERGENCY_STOP (нажат Ctrl+Alt+End)
```

Модель должна остановиться и спросить пользователя. После `EMERGENCY_STOP` ввод заблокирован, пока
пользователь сам не нажмёт хоткей ещё раз; снимки при этом доступны.
