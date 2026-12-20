# AGENTS.md: guide for AI assistants working on Plevel

Plevel is a native Ubuntu desktop chat app (PySide6, Qt 6) for local Ollama models, built for
coding help on the owner's own projects. Everything runs on the user's machine. Owner: Pank (GitHub `pankqx`).

## Hard rules
- Commit with identity `pankqx <pankqx@gmail.com>` only. No `Co-Authored-By` trailers, no AI names in commits.
- Commit small and often. Push to `origin main` only after the tests pass.
- Keep it offline-first: no telemetry, no cloud calls. The only network targets are on this machine: the local Ollama (`127.0.0.1:11434`) and, optionally, the local llama-server "deep brain" (`127.0.0.1:8090`, `PLEVEL_DEEP_HOST`). Non-local deep-brain hosts are refused.
- Never block the UI thread. Anything slow (Ollama, project scan, nvidia-smi) runs in a `QThread` and reports by signal.
- Target hardware: GTX 1650 (4 GB), 16 GB RAM. Defaults must work with `qwen2.5-coder:1.5b`.

## Run and test
```
python -m venv .venv && .venv/bin/pip install -r requirements.txt
./run.sh                                   # start the app
QT_QPA_PLATFORM=offscreen python tests/test_smoke.py
QT_QPA_PLATFORM=offscreen python tests/test_context.py
QT_QPA_PLATFORM=offscreen python tests/test_monitor.py
QT_QPA_PLATFORM=offscreen python tests/test_testdrive.py
QT_QPA_PLATFORM=offscreen python tests/test_deep.py
QT_QPA_PLATFORM=offscreen python tests/test_ui.py
```
All six must print `ALL OK`. Tests use `tests/fake_ollama.py` (a fake server), so no model or GPU is needed.
Tests set `XDG_CONFIG_HOME` to a temp dir so they never touch real settings; keep that line.
For visual changes, render a screenshot with `widget.grab().save(...)` under the offscreen platform and look at it.

## Map of the code (`plevel/`)
| File | Job |
|---|---|
| `__main__.py` | Entry point: loads fonts, applies the stylesheet, opens the window. |
| `main_window.py` | `MainWindow`: sidebar, header, chat page, settings panel, menu, and all app logic (send, regenerate, stop, projects, attachments, export). Workers: `PrepareWorker`, `IndexWorker`. |
| `chat_view.py` | `ChatView`: per-message widgets (user bubble, assistant message, code card, document card, welcome page). Single entry point: `ChatView.sync(messages, streaming, model, error)`. |
| `render.py` | `split_segments` (prose / code / ```markdown doc), `md_to_html`, `normalize_lists`, `highlight_html`, `suggest_filename`. |
| `theme.py` | Design tokens for light and dark, `load_fonts()`, `font()`, `stylesheet()`, `document_css()`. `install(app, mode)` switches a running app. Read colours as `theme.X` at use time (never copy them at import). Add a colour to both palettes. |
| `motion.py` | Every animation: `Glide` (eased value), `crossfade`, `fade_in`, `SmoothScrollArea`. Nothing may loop while idle. |
| `gauges.py`, `perf_page.py` | Painted instruments; the performance page and the sidebar monitor. |
| `controls.py`, `icons.py`, `palette.py` | Icon buttons and segmented switch; tinted SVG icons; the Ctrl+K palette. |
| `context.py` | Project-as-context: `git ls-files` scan, 40-line chunks, keyword scoring, token budget, `build_messages`. |
| `ollama_client.py` | `ModelListWorker`, `ChatWorker` (streaming), `TitleWorker`. Models named `deep · …` go to the local llama-server (`deep_model()`, `deep_stream()`), everything else to Ollama. |
| `monitor.py` | `SystemMonitor`: RAM, CPU, GPU via `nvidia-smi`, temperatures, Ollama model placement; `set_detailed()` adds cores, disk, network and top apps. `History`, `verdict()`. |
| `db.py` | SQLite chat history (chats, messages; `project` column). |
| `testdrive.py` | Test Drive: 8 graded prompts, auto-graders, Markdown report export. |
| `assets/` | Bundled fonts (SIL OFL) and Lucide icons (ISC). |

## Conventions and gotchas
- UI is native Qt widgets, not a web view (avoids Chromium sandbox issues on Ubuntu 24.04). Do not add QtWebEngine.
- Call `ChatView.sync(...)` to update the conversation; do not poke message widgets directly.
- Streaming re-renders on a 70 ms timer in `MainWindow`; keep per-token work cheap.
- Widgets are transparent by default; only `QMainWindow, QDialog` get the background colour. Give any new panel an `objectName` and style it in `theme.py`.
- Qt rich text supports only a CSS subset. Wrapping code uses `white-space: pre-wrap`; avoid `overflow`, flexbox, etc.
- Context budget: about 3.5 characters per token; answer reserve is `min(1200, num_ctx // 4)`; the project gets at most 55% of the window.
- Hanken Grotesk ships in 400, 500, 600 and 700; Bricolage Grotesque only in 700.
- Read `docs/DESIGN.md` before changing how anything looks. No glass, blur, glow or gradients.
- Keep `README.md` in step with user-visible changes, and add or extend a test for each fix.

## Good first changes
- New system-prompt presets (`SYSTEM_PRESETS` in `main_window.py`).
- New Test Drive cases (add a grader and a `Test(...)` entry in `testdrive.py`, extend `tests/test_testdrive.py`).
- Better context ranking in `context.py` (extend `tests/test_context.py`).

## Owner rules (same in every one of Pankaj's repos)

### Git identity: hard rule
- Author every commit as the owner only:
  ```bash
  git config user.name "pankqx"
  git config user.email "pankqx@gmail.com"
  ```
- Never commit with `17rhytms@gmail.com` or any other email.
- No `Co-Authored-By` lines, no "Generated with ..." lines, no AI or tool names and no session links in commit messages, PR titles or PR descriptions.
- Small commits with plain messages that say what changed. Never push a broken build to `main`.

### Safety
- Never commit secrets: `.env` files, API keys, tokens, service-role keys, passwords. Keep `.env.example` (if any) up to date with the names only.
- Do not commit `node_modules/`, build output, caches or editor junk.
- Do not add a dependency without saying what it does and why it is needed.

### Working with Pankaj
- Pankaj rebuilds and extends these projects himself with his private build guides. When he asks how something works or asks for help with a step, explain it in plain English and give a hint first. Write the full solution only when he asks for it.
- Prefer readable code over clever code. Add a short comment where the reason is not obvious.
- Update the README when setup or behaviour changes.
