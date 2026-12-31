# AGENTS.md: guide for AI assistants working on Plevel

Plevel is a native desktop app (PySide6, Qt 6) for Ubuntu and Windows that works with local Ollama models: answers on a
map of cards, documents in and out, several models on one question, and optional web search. Everything runs on the user's machine. Owner: Pank (GitHub `pankqx`).

## Hard rules
- Commit with identity `pankqx <pankqx@gmail.com>` only. No `Co-Authored-By` trailers, no AI names in commits.
- Commit small and often. Push to `origin main` only after the tests pass.
- Keep it offline-first: no telemetry, no cloud calls, no cloud models. `web.py` is the only file that may contact anything outside this machine, and only for a question sent while the **Web** switch is on (off at every start). Never send file contents, documents or model answers out. Every other network target is on this machine: the local Ollama (`127.0.0.1:11434`) and, optionally, the local llama-server "deep brain" (`127.0.0.1:8090`, `PLEVEL_DEEP_HOST`). Non-local deep-brain hosts are refused.
- Never block the UI thread. Anything slow (Ollama, project scan, nvidia-smi) runs in a `QThread` and reports by signal.
- Target hardware: GTX 1650 (4 GB), 16 GB RAM. Defaults must work with `qwen2.5-coder:1.5b`.

## Run and test
```
python -m venv .venv && .venv/bin/pip install -r requirements.txt
./run.sh --here                            # start the app and see its messages
python tests/run_all.py                    # every test, each in its own process
QT_QPA_PLATFORM=offscreen python tests/test_map.py      # one of them
```
All must print `ALL OK`, on Ubuntu and on Windows (GitHub checks both). They use `tests/fake_ollama.py`, so no model or GPU is needed.
Every test imports `tests/sandbox.py` first, which points settings, chats and Documents at throwaway folders. Keep that line.
For visual changes, render a screenshot with `widget.grab().save(...)` under the offscreen platform and look at it.

## Map of the code (`plevel/`)
| File | Job |
|---|---|
| `__main__.py` | Entry point: loads fonts, applies the stylesheet, opens the window. |
| `main_window.py` | `MainWindow`: sidebar, header, chat page, settings panel, menu, and all app logic (send, regenerate, stop, projects, attachments, export). `rows` is the whole tree of messages, `messages` the path that ends at `at`; `_follow()` changes it, `_history()` is what the model gets. Workers: `PrepareWorker`, `IndexWorker`. |
| `tree.py` | `build(rows, live)` turns messages into `Node`s, `arrange(roots, folded, shape)` gives each card its place in columns, a tree or both sides. No Qt. |
| `arrangement.py` | `Arrangement`: everything a person changed on a map (folded, moved per shape, names, inks, sizes, notes, links), with undo. Saved in `chats.layout`. `paint_all()` puts it on the nodes. No Qt. |
| `map_view.py` | `MapView` (camera, picking, dragging, resizing, colouring, notes, links). `show_tree()` is the only way in; it moves what is there instead of rebuilding. After a change to `state` call `relayout()`. |
| `map_cards.py`, `map_tools.py` | `Card`, `Stem`, `Link`, `MapName`; `Swatches`, `LookPanel`, `Editor` (writing on the map itself). |
| `mark.py`, `art.py`, `scenes.py` | The logo, the plant on the welcome page, the drawings while you wait. All painted, on a 100 x 100 grid. After a change run `tools/make_art.py`. |
| `progress.py`, `work_view.py` | `Pace` learns each model's speed, `Progress` turns expected work into a percentage; the worker calls `expect/start/word/finish`, the window reads `percent()`. |
| `system.py` | Everything that differs between Linux, Windows, snap and packaged builds: folders, settings, `run()`, `find_program()`, `run_python()`. Put new differences here, nowhere else. |
| `single.py`, `selftest.py` | One window per user; `--self-test FILE` checks that a packaged build is complete. |
| `chat_view.py` | `ChatView`: per-message widgets (user bubble, assistant message, code card, document card, welcome page). Single entry point: `ChatView.sync(messages, streaming, model, error)`. |
| `chat_list.py` | `ChatList`: sidebar rows with a "more" button, rename and delete. |
| `jobs.py` | `Job` (what was asked), `Runner` (does it), `Material` (picks what fits the window), `Board` (the visible steps). Solo with documents or web, compare, team. No Qt. |
| `job_view.py` | `StepList`, `FileCard`, `DocBar`. |
| `documents.py` | `read_document(path)` -> `Document` with pages. PDF through QtPdf, OCR through the `tesseract` program. |
| `export.py` | `save(kind, markdown, path)`; `parse_deck` is forgiving on purpose, because small models improvise. |
| `web.py` | `search`, `fetch`, `readable`. `check_public` refuses localhost and private networks on every redirect. |
| `studio.py`, `task.py` | `ModelsPage`, `TeamDialog`, `default_team`; `Task` runs one function in a thread. |
| `render.py` | `split_segments` (prose / code / ```markdown doc), `md_to_html`, `normalize_lists`, `highlight_html`, `suggest_filename`. |
| `theme.py` | Design tokens for light and dark, `load_fonts()`, `font()`, `stylesheet()`, `document_css()`. `install(app, mode)` switches a running app. Read colours as `theme.X` at use time (never copy them at import). Add a colour to both palettes. |
| `motion.py` | Every animation: `Glide` (eased value), `crossfade`, `fade_in`, `SmoothScrollArea`. Nothing may loop while idle. |
| `gauges.py`, `perf_page.py` | Painted instruments; the performance page and the sidebar monitor. |
| `controls.py`, `icons.py`, `palette.py` | Icon buttons and segmented switch; tinted SVG icons; the Ctrl+K palette. |
| `context.py` | Project-as-context: `git ls-files` scan, 40-line chunks, keyword scoring, token budget, `build_messages`. |
| `ollama_client.py` | `Call` (one streaming request, `cancel()` from any thread), `ModelInfo`, create/pull/delete, `ModelListWorker`, `ChatWorker`, `JobWorker`, `TitleWorker`. Models named `deep · …` go to the local llama-server (`deep_model()`, `deep_stream()`), everything else to Ollama. |
| `monitor.py` | `SystemMonitor`: RAM, CPU, GPU via `nvidia-smi`, temperatures, Ollama model placement; `set_detailed()` adds cores, disk, network and top apps. `History`, `verdict()`. |
| `db.py` | SQLite: chats, messages (`meta` = JSON about how an answer was made), documents (text per page). |
| `testdrive.py` | Test Drive: 8 graded prompts, auto-graders, Markdown report export. |
| `assets/` | Bundled fonts (SIL OFL) and Lucide icons (ISC). |

## Conventions and gotchas
- UI is native Qt widgets, not a web view (avoids Chromium sandbox issues on Ubuntu 24.04). Do not add QtWebEngine.
- Call `ChatView.sync(...)` to update the conversation; do not poke message widgets directly.
- A message has a `parent`; 0 starts a new stem. Never assume that messages are one line. Deleting a message deletes what grew from it.
- Before a change to the map call `state.remember()`, after it emit `arranged`. Otherwise Ctrl+Z skips it or it is not saved.
- Notes and connected cards reach the model through `_history()`, inside the *previous assistant* message. Never put them into the user's text: search words are made from that, and they would leave the machine.
- New work of more than a second needs `progress.expect(...)` before it and `finish(...)` after it, or the percentage stands still.
- Colours have one job each (see DESIGN.md): `LIVE` red only while a model works.
- The version is in `plevel/__init__.py` and `snap/snapcraft.yaml`; a test compares them. The Microsoft Store refuses 0.x.
- Streaming re-renders on a 70 ms timer in `MainWindow`; keep per-token work cheap.
- Widgets are transparent by default; only `QMainWindow, QDialog` get the background colour. Give any new panel an `objectName` and style it in `theme.py`.
- Qt rich text supports only a CSS subset. Wrapping code uses `white-space: pre-wrap`; avoid `overflow`, flexbox, etc.
- Context budget: about 3.5 characters per token; answer reserve is `min(1200, num_ctx // 4)`; the project gets at most 55% of the window.
- A plain question goes `PrepareWorker` -> `ChatWorker`. Documents, web, files to make or several models go through `JobWorker` -> `jobs.Runner`.
- `num_ctx` must be the same in every call to a model, or Ollama reloads it. Order calls by model: each swap reads gigabytes from disk.
- Ask models for JSON with `Runner.ask_json` (schema plus the shape in words) and always have a plan B for `None`.
- Small models write good Markdown and bad file formats: let them write Markdown and convert it in `export.py`.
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
