# Plevel

A native Ubuntu desktop app for working with your local [Ollama](https://ollama.com) models: chat, read documents, write Word files and presentations, and let several models work on one question. Everything runs on your own machine, with no accounts. It works offline; web search is a switch that is off until you turn it on.

![Three models working together, with sample answers and times](docs/team-dark.png)

![Editing a model, with sample data](docs/models-light.png)

## Features

- **Chats** that are saved, searchable, and easy to rename or delete (the three dots on a chat, the buttons beside its title, `F2`, `Del`)
- **Read documents**: PDF, Word, PowerPoint, text, and scans or photos (with OCR). Ask questions, summarise, list key points with page numbers, or save the exact text
- **Write files**: ask for a Word document or a presentation and get a real `.docx` or `.pptx`. Any answer can also be saved as Word, PowerPoint, PDF or Markdown
- **Several models together**: *Compare* (all answer, the lead picks the best and fixes it) and *Team* (the lead splits the work, each model does a part, the lead checks and combines)
- **Web switch**: search online and get answers with numbered, clickable sources
- **Models page**: make your own version of a model, edit it, delete it, download new ones
- Streaming answers, a **Stop** button that works at once, code cards with **Copy** and **Save**
- Short, normal or detailed answers; presets and your own instructions; temperature and context length
- **Project folder**: point Plevel at a code folder and it sends the relevant snippets with each question
- **Performance page** with live CPU, GPU, RAM and VRAM graphs, temperatures and tokens per second
- **Command palette** (`Ctrl+K`), light and dark themes, text zoom

## Install (Ubuntu 22.04 or newer)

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

To read scanned PDFs and photos of text as well: `sudo apt install tesseract-ocr`

**Updating:** `git pull && ./run.sh`. The first start after an update installs anything new (needs internet once).

## Using it

| Do this | How |
|---|---|
| New chat | `Ctrl+N` or the **New chat** button |
| Send | `Enter` (`Shift+Enter` for a new line) |
| Stop a reply | `Esc` or the **Stop** button |
| Rename or delete a chat | The three dots on the chat, the buttons beside its title, double-click, `F2`, `Del` |
| Attach a file | The paperclip, `Ctrl+O`, or drop it on the window |
| Search the web | The **Web** switch or `Ctrl+Shift+W` |
| Make a Word file or slides | The **Answer** button in the message box |
| Use several models | The **One model** button in the message box |
| Make or edit a model | `Ctrl+M` |
| Copy code | Click **Copy** above the code block |
| Export chat | `Ctrl+E` |
| Find a chat, model or action | `Ctrl+K` |
| Performance | `Ctrl+P` |
| Settings | `Ctrl+,` |
| Try the last question again | `Ctrl+Shift+R` |
| Text size | `Ctrl+=` / `Ctrl+-` |

### Documents

Attach a file and ask. It stays with the chat, so later questions can use it too.

- **Short documents** are given to the model whole.
- **Long ones, one fact** ("how long is the warranty?"): Plevel finds the passages that share words with your question and sends those, with their page numbers.
- **Long ones, the whole thing** ("summarise this"): the model reads it part by part, takes notes, and answers from the notes. This is how a small model gets through a 100-page PDF. It is slower, and you can watch it work.
- **Save its text** needs no model at all: it is the exact text of the file.

Old `.doc`, `.ppt` and Excel files are not read; save them as `.docx`, `.pptx` or `.csv` first.

### Word files and presentations

Choose **Word** or **Slides** in the message box, say what it is about, and send. The model writes an outline, Plevel turns it into the file and saves it in `Documents/Plevel`. Slides come with speaker notes. Attach a document first to turn a PDF into slides.

### Several models together

| | What happens | Good for |
|---|---|---|
| **One model** | The chosen model answers | Most questions |
| **Compare** | Every model answers the same question. The lead reads the answers without knowing who wrote them, picks the best, and corrects it if the others show a mistake | Facts, code, anything you want checked |
| **Team** | The lead splits the request, each model does one part, the lead compares the parts and writes the final answer. For Word files and slides, every section gets its own author | Bigger requests with separate parts |

*Choose who works together* (in the same menu) sets who takes part and who leads. Make your best all-round model the lead. Every step is kept with the answer under **How this was made**: open it to read what each model wrote.

What to expect: the models take turns, because one at a time fits on a 4 GB graphics card, so it takes as long as all of them added together plus loading each one. Three small models are not one big model. Comparing catches slips and fills gaps; it can't add knowledge none of them has, and a small lead sometimes picks the wrong answer.

### Internet

Models can't go online by themselves, so Plevel does it for them. With **Web** on, it searches, opens the best few pages, and gives the useful passages to the model, which answers with numbered sources. Put an address in your question to have that page read instead.

- It is **off at every start**, and nothing goes online while it is off.
- What leaves the laptop: the search words, made only from what you typed, and normal page requests. Your files, documents and the model's answers are not sent.
- No account or key is needed. The price of that is that search engines sometimes refuse for a while after many searches; Wikipedia is then used instead.
- Pages behind a login, and pages that only work with JavaScript, can't be read.
- Small models can still misread a page. Open the source for anything that matters.

### Making a model your own

On the **Models** page (`Ctrl+M`), choose **Make a new model**, pick the model it is built on, and write instructions: how it should answer, and what it should always know about you and your work. Add one example answer if you can; small models copy an example better than they follow a rule. It takes seconds and almost no disk space.

This changes how a model *behaves*. It does not train it: the model gets no smarter and learns no new facts. Real training (fine-tuning) needs far more than a 4 GB graphics card. To work with knowledge a model doesn't have, attach a document, open a project folder or switch Web on.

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

- **"does not support" or "unknown field" errors**: update Ollama (`curl -fsSL https://ollama.com/install.sh | sh`). Making models needs version 0.5.5 or newer.
- **A scanned PDF has no text**: `sudo apt install tesseract-ocr`, then attach it again.

Chats and the text of attached documents are stored in `~/.local/share/plevel/chats.db`. Delete that file to wipe all history. The files Plevel makes are in `Documents/Plevel`.

## Development

```bash
.venv/bin/python -m plevel                                          # run
QT_QPA_PLATFORM=offscreen .venv/bin/python tests/test_smoke.py      # headless UI test with a fake Ollama server
.venv/bin/python tests/test_context.py                              # project indexing and retrieval
QT_QPA_PLATFORM=offscreen .venv/bin/python tests/test_monitor.py    # system monitor with a fake nvidia-smi
QT_QPA_PLATFORM=offscreen .venv/bin/python tests/test_deep.py       # deep brain (fake llama-server)
QT_QPA_PLATFORM=offscreen .venv/bin/python tests/test_ui.py         # themes, animation, performance page, shortcuts
QT_QPA_PLATFORM=offscreen .venv/bin/python tests/test_documents.py  # PDF, Word, PowerPoint and scans, in and out
QT_QPA_PLATFORM=offscreen .venv/bin/python tests/test_jobs.py       # compare, team, long documents, web (local fake site)
QT_QPA_PLATFORM=offscreen .venv/bin/python tests/test_workflow.py   # the window, used like a person would
```

Layout:

```
plevel/
  main_window.py   the window and all app logic
  chat_view.py     messages, code cards, welcome page
  chat_list.py     the chats in the sidebar, with rename and delete
  jobs.py          several models, long documents, web: every job of more than one step
  job_view.py      steps, sources, file card, document chips
  documents.py     PDF, Word, PowerPoint, pictures -> text
  export.py        Markdown -> Word, PowerPoint, PDF
  web.py           search and page reading; the only file that goes online
  studio.py        the Models page and the team dialog
  task.py          run one slow function off the UI thread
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
