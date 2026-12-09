# Changelog

## 0.2.0

Safety changes. Some behaviour is stricter than before.

- **Focus check during input.** `type_text` and `press_keys` check before each chunk of text and each key
  that the target window, or a dialog it opened, is still in front. When another program's window comes to
  the front, the rest is not sent and the action fails with the new error code `FOCUS_LOST`. Its details say
  how much went out (`typed_chars` or `presses_sent`). `clear_first` and paste do the same check.
  `press_keys` also stops when the user moves the mouse (`USER_INTERRUPTED`), as typing already did.
- **Protected programs.** The new `DESKTOP_PILOT_PROTECTED_PIDS` setting lists process IDs (comma-separated)
  whose windows are never clicked, typed into, dragged onto, moved, or closed. The server's own process is
  always protected. A client passes its own process, so the model cannot approve its own requests or change
  the client's settings. Screenshots still show those windows.
- **Emergency stop covers observation.** While the stop is active, screenshots, UI elements, and OCR are refused
  with `EMERGENCY_STOP` too. Only `desktop_state` answers, to report the stop, and it lists no windows until
  the user releases it.
- **Program lookup in `launch`.** A bare program name is looked up only in absolute `PATH` folders outside the
  project (the current folder and `MCP_FILES_BASE_DIR`), on Windows and on Linux. Before, Windows and
  `shutil.which` also looked in the current folder, so a `notepad.bat` in a cloned repository could run instead
  of Notepad. On Windows, a program of that name in the project is now refused with `LAUNCH_FAILED` instead of
  being passed to the shell. A path written out is taken as given.
- **Environment of launched programs.** Variables set only for the server (`PYTHONPATH`, `PYTHONNOUSERSITE`,
  a client's `AGENT_SIM_*` settings) are not passed on. On Windows, the user's default variables that an MCP
  client left out (`ProgramFiles`, `ProgramData`, `ComSpec`...) are restored from the user's environment
  block.
