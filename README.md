# Plevel

A native Ubuntu desktop app for chatting with your local [Ollama](https://ollama.com) models, built for coding help. Everything runs on your own machine: no cloud, no accounts, works offline.

![The performance page, with sample readings](docs/performance.png)

![A chat in the dark theme](docs/chat-dark.png)

## Features

- Model dropdown that reads your installed Ollama models, with `Ctrl+R` to refresh
- Streaming replies (text appears as it is generated) and a **Stop** button
- Markdown rendering with syntax-highlighted code blocks and a **Copy** button on each one
- Saved chat history (SQLite), search across all chats, rename and delete
- System prompt box with presets (coding assistant, code reviewer, debugger, Git helper, Python tutor)
- Temperature and context-length sliders
- **Attach file**: send source files with your message (up to 200 KB each)
- **Project folder**: point Plevel at a code folder; for each question it picks the most relevant snippets and sends them to the model (see below)
- **Performance page** with live CPU, GPU, RAM and VRAM graphs, temperatures, tokens per second and the apps using the most RAM
- **Command palette** (`Ctrl+K`): jump to any chat, model or action
- Light and dark themes
- Regenerate the last answer, export a chat to Markdown, text zoom
- Optional auto-titling of chats with the model (in the menu)

## Install (Ubuntu 22.04 / 24.04)

Ollama must already be installed with at least one model:

```bash
ollama list          # should show your models
```

Then:

```bash
git clone https://github.com/pankqx/plevel.git
cd plevel
sudo apt install -y python3-venv libxcb-cursor0
./install.sh
./run.sh
```

`install.sh` creates a `.venv`, installs the dependencies and adds **Plevel** to your application menu, so afterwards you can just search for it in Activities.

## Using it

| Do this | How |
|---|---|
| New chat | `Ctrl+N` or the **New chat** button |
| Send | `Enter` (`Shift+Enter` for a new line) |
| Stop a reply | `Esc` or the **Stop** button |
| Attach code | The paperclip or `Ctrl+O`, then send |
| Copy code | Click **Copy** above the code block |
| Export chat | `Ctrl+E` |
| Find a chat, model or action | `Ctrl+K` |
| Performance | `Ctrl+P` |
| Settings | `Ctrl+,` |
| Try the last question again | `Ctrl+Shift+R` |
| Text size | `Ctrl+=` / `Ctrl+-` |

### Project folder context

Click **Project** (in the message box) or `Ctrl+Shift+O` and choose a folder. Plevel then:

1. Scans it in the background (uses `git ls-files`, so `.gitignore` is respected; skips `node_modules`, `.venv`, build output, lock files, binaries and files over 300 KB).
2. For every question, scores ~40-line chunks of code by how well they match the words in your question (file names you mention count a lot, e.g. *"what does main_window.py do"*), and picks the best ones that fit.
3. Adds a file list and the snippets to the system prompt, and trims the oldest chat messages if needed so everything fits the context window.

The line above the input box shows what was used for your last question; hover it to see the files.

What to expect:

- **It does not read the whole project.** It sees a few thousand tokens of the most relevant code per question. Mention file or function names for better results.
- **It re-reads your files from disk on every question**, so edits you make are picked up immediately. Nothing is "learned" or remembered between questions beyond the chat history.
- **The context length slider matters.** At 8192 tokens roughly 3,500 tokens (about 12 KB of code) go to project snippets; at 16384 about 8,000. Bigger windows use more VRAM/RAM and make the first reply slower.
- Each chat remembers its project folder, and the last project is reopened at startup.
- Matching is keyword-based, not semantic: if your question shares no words with the code, the right file can be missed. Name the file or function.

### Performance page

The sidebar always shows CPU, GPU, RAM and VRAM. Click it, or press `Ctrl+P`, for the full page:

- a one-line verdict: is the model fully on the GPU, is RAM nearly full, is the laptop too hot
- two minutes of CPU, GPU, RAM and VRAM history (point at a graph to read exact values)
- tokens per second while the model answers
- load on every CPU thread, disk and network traffic, GPU power
- the apps using the most RAM (processes of one app are added together, so shared memory is counted more than once)

If it says *"Too big for the GPU"*, the model did not fit in VRAM; use a smaller model or a smaller context length. GPU numbers come from `nvidia-smi` (installed with the NVIDIA driver); CPU temperature needs the `coretemp` sensor, which Ubuntu provides on Intel laptops. The extra readings are taken only while the page is open. Turn **Live system monitor** off in the menu if you don't want it (polling `nvidia-smi` can keep a hybrid-graphics GPU awake, which costs a little battery).

### Test drive (Ctrl+T)

Eight short graded tasks: arithmetic, writing a function, fixing a bug, explaining code,
following a format, a made-up-API honesty trap, writing a document and finding code in your
project. Code answers are really executed. When it finishes, **Export report** saves a
Markdown file with the score, speed, strengths, weaknesses and every answer. Send that file to
Claude for a full reading. Open the plevel folder as a project first to include the project question.

### Answer formatting

Replies wrap to the window (no sideways scrolling), keep paragraphs and lists, and code gets a
card with Copy and Save. A reply fenced as ```markdown (for example a `design.md`) is shown as a
readable document card with Copy/Save instead of raw code.

### Picking a model and settings

- `qwen2.5-coder:1.5b` is fast and fits a 4 GB GPU entirely. Use it for quick questions and small snippets.
- `qwen2.5-coder:7b` gives noticeably better code but needs more memory; on a 4 GB GPU part of it runs on the CPU, so it is slower.
- **Temperature** 0.2 for code, 0.7 to 0.8 for brainstorming.
- **Context length** is how much of the conversation and attached code the model can see. 8192 is a good default; raise it for big files, but it uses more RAM.
- Put the project context in the system prompt, for example: *"I'm building a Flask app with SQLite; answer with Python 3.12 code."*

### The deep brain (optional, 35B)

Plevel can also talk to a bigger model served by `llama-server` on `127.0.0.1:8090`: for example **Qwen3.6-35B-A3B**, a mixture-of-experts model that only uses about 3B parameters per word, so it runs on a GTX 1650 + 16 GB laptop with its experts kept in system RAM (about 8 to 15 words a second). While it is running it appears in the model dropdown as **deep · Qwen3.6-35B-A3B…**; pick it for hard questions, switch back to the small model for quick ones. It is still local: Plevel refuses any deep-brain address that isn't this machine. Point it elsewhere with `PLEVEL_DEEP_HOST=http://127.0.0.1:PORT`, or turn it off with `PLEVEL_DEEP_HOST=off`.

### Looks

Light, dark, or following Ubuntu's own setting: choose in **Settings**, or press `Ctrl+K` and type "dark". `PLEVEL_THEME=light` (or `dark`, `system`) overrides it for one run. If you prefer stillness, turn on **Reduce motion** in the menu. [docs/DESIGN.md](docs/DESIGN.md) explains how the interface is built.

## Troubleshooting

- **"Can't reach Ollama"**: run `sudo systemctl start ollama`, then press `Ctrl+R`. If Ollama listens elsewhere, start Plevel with `OLLAMA_HOST=http://host:11434 ./run.sh`.
- **Window does not open, mentions `xcb`**: `sudo apt install libxcb-cursor0`.
- **Slow replies**: check the performance page (or `ollama ps`) to see whether the model runs on GPU or CPU, and try the 1.5b model. Large project context makes the first token slower because the model must read all of it first.
- **Out of memory**: lower the context length or switch to a smaller model.

Chats are stored in `~/.local/share/plevel/chats.db`. Delete that file to wipe all history.

## Development

```bash
.venv/bin/python -m plevel                                          # run
QT_QPA_PLATFORM=offscreen .venv/bin/python tests/test_smoke.py      # headless UI test with a fake Ollama server
.venv/bin/python tests/test_context.py                              # project indexing and retrieval
QT_QPA_PLATFORM=offscreen .venv/bin/python tests/test_monitor.py    # system monitor with a fake nvidia-smi
QT_QPA_PLATFORM=offscreen .venv/bin/python tests/test_deep.py       # deep brain (fake llama-server)
QT_QPA_PLATFORM=offscreen .venv/bin/python tests/test_ui.py         # themes, animation, performance page, shortcuts
```

Layout:

```
plevel/
  main_window.py   the window and all app logic
  chat_view.py     messages, code cards, welcome page
  perf_page.py     performance page and sidebar monitor
  gauges.py        painted instruments: level mark, tiles, graphs
  palette.py       Ctrl+K command palette
  controls.py      icon buttons, segmented switch
  motion.py        every animation
  icons.py         tinted SVG icons
  context.py       project scan, keyword retrieval, token budgeting
  monitor.py       RAM / CPU / GPU / temperature sampling
  ollama_client.py streaming worker threads (Ollama + optional llama-server deep brain)
  render.py        markdown + code highlighting -> HTML
  db.py            SQLite chat storage
  theme.py         colours, fonts and stylesheet, light and dark
tests/             fake Ollama server, smoke test, context and monitor tests
```

## Fonts and icons

Bundled in `plevel/assets/fonts`: Hanken Grotesk, Bricolage Grotesque, JetBrains Mono and Inter, all under the SIL Open Font License 1.1. Icons are from [Lucide](https://lucide.dev) (ISC licence).
