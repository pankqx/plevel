# Plevel

A desktop app for working with the AI models on your own computer, through [Ollama](https://ollama.com). For Ubuntu and Windows. Everything runs on your machine, with no accounts. It works offline; web search is a switch that is off until you turn it on.

![A whole subject as a map of cards, with sample answers](docs/map-dark.png)

*Plevel* is Czech for weed: the plant that comes up wherever it finds a crack.

## What it does

- **Answers on a map.** Every question becomes a card. Click any card and the next question grows from it: down for a follow-up, to the side for a new thought. Zoom out and forty cards fit in one look. **Go deeper**, **Simpler** and **Example** are one click.
- **A map you arrange yourself**: move, resize, rename and colour the cards, name the map, write notes on it, connect cards, and choose between three shapes
- **Explore a topic**: a map of short cards instead of one long answer
- **Reads documents**: PDF, Word, PowerPoint, text, scans and photos (with OCR). Long ones are read part by part
- **Writes files**: ask for a Word document or a presentation and get a real `.docx` or `.pptx`. Any answer can also be saved as Word, PowerPoint, PDF or Markdown
- **Several models together**: *Compare* (all answer, the lead picks the best and fixes it) and *Team* (the lead splits the work, each model does a part, the lead checks and combines)
- **Web switch**: search online and get answers with numbered, clickable sources
- **Shows how far it is**: a line drawing of what is happening, a percentage and the time left
- **Models page**: make your own version of a model, edit it, delete it, download new ones
- **Project folder**: point it at your code, and it answers from your files and follows your `AGENTS.md`. The [VS Code extension](https://github.com/pankqx/plevel-watcher) reads a whole project part by part; Plevel uses its notes
- **Performance page** with live CPU, GPU, RAM and VRAM graphs, temperatures and tokens per second
- Chats that are saved, searchable, easy to rename or delete; a command palette (`Ctrl+K`); light and dark themes

![Exploring a topic: finished cards, one being written, three waiting](docs/exploring-light.png)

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

`./run.sh` starts Plevel on its own, so you can close the terminal. Starting it a second time brings the open window to the front. `./run.sh --here` keeps it attached to the terminal and shows its messages, for development.

To read scanned PDFs and photos of text as well: `sudo apt install tesseract-ocr`

**Updating:** `git pull && ./run.sh`. The first start after an update installs anything new (needs internet once).

## Install (Windows 10 or 11)

1. Install [Ollama](https://ollama.com/download) and get a model: `ollama pull qwen2.5-coder:1.5b`
2. Open the newest run on the [Actions page](https://github.com/pankqx/plevel/actions/workflows/build.yml), download **plevel-windows** under *Artifacts* (you need to be signed in to GitHub), and unzip it.
3. Unzip `Plevel-…-windows.zip` from inside it and start `Plevel.exe`. Windows warns about unknown apps once: *More info*, then *Run anyway*. That warning goes away with the version from the Microsoft Store.

To build it yourself: `py -m pip install -r requirements.txt pyinstaller`, then `py packaging/windows/build.py`. How to put it in the Microsoft Store and in Ubuntu's App Center: [docs/STORE.md](docs/STORE.md).

## Using it

| Do this | How |
|---|---|
| New chat | `Ctrl+N` or the **New chat** button |
| Send | `Enter` (`Shift+Enter` for a new line) |
| Ask about a card | Click it, then type. Above the message box you see what the question grows from |
| Ask something unrelated on the same map | Click the empty ground, or **New stem** |
| Read a card at full size | Double-click its text, or the arrows on its corner |
| See the whole map | `F`, or the frame in the corner. `Ctrl`+scroll zooms, dragging moves |
| Walk from card to card | `Alt`+arrows |
| Map, side by side, reading | `Ctrl+1`, `Ctrl+2`, `Ctrl+3` |
| Move a card | Drag it; what grew from it follows. `Alt`+drag moves the card alone |
| Resize a card | Drag its lower right corner. Double-click that corner for the usual size |
| Rename a card | Double-click its headline |
| Colour a card | The palette on its corner |
| Name the map | Right-click the empty ground, **Name this map**. Later, double-click the name to change it |
| Write a note | Double-click the empty ground, or `Ctrl+Shift+N` |
| Connect two cards | The dots on a card, **Connect with another card**, then click the other one |
| Choose several cards | `Ctrl`+click, or `Shift`+drag across them |
| Shape, colours, background | The palette in the lower right corner of the map |
| Undo or redo a change to the map | `Ctrl+Z`, `Ctrl+Shift+Z` |
| Fold what grew from a card | The knob on its right edge, or `Space` |
| Delete a card | `Del`, or the dots on its corner |
| Save the map as a picture | `Ctrl+Shift+E` |
| Hide the list of chats | `Ctrl+B` |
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

### The map

A chat is one long line, and long lines are hard to hold in your head. On the map, a subject keeps its shape.

- An answer with several headings opens into one card per heading. Ask about one of them, and only that card is sent to the model, not the whole answer. Small models do much better with less to look at.
- Every branch has its own memory: a question sees the cards it grew from, never the branches beside it. So you can follow a side thought and come back.
- **Read** shows the same path as an ordinary chat, from top to bottom.
- Try again on an answer that others grew from makes a second card beside it and keeps the first.

![A map with its own name, colours, a note and connections, with sample answers](docs/arranged-light.png)

**Make it yours.** Everything is saved with the chat.

- **Shapes.** *Columns* reads best, *Tree* shows what came from what, *Both sides* spreads around the first card. Each shape remembers where you put the cards in it.
- **Colours.** Six, made for both themes. A colour runs down the whole branch unless you say otherwise. *One per branch* colours the map by itself.
- **Notes** are your own words. Ask from a note, and the model reads it. That is a quick way to give it a fact it doesn't know.
- **Connections are more than lines.** A question from a card also gives the model every card it is connected with, so an idea on one branch can use what another branch found out.
- **Tidy up**, behind the palette, puts the cards back in their places and keeps names, sizes, colours and notes.

What you choose for shape, colours and background becomes the start for new maps.

**Explore** (the **Answer** button in the message box) is made for the map: the model plans the subject first, then writes it as short cards, one after another. With several models chosen, each writes some of the cards.

### The percentage

A model can't know how far it is, so this is an estimate: Plevel measures how fast each model loads, reads and writes on your computer, and how long its answers usually are. The first few are rough. It never goes backwards, and it says 100% only when the answer is there.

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

- **It does not hold the whole project at once.** It sees a few thousand tokens of the most relevant code per question. Mention file or function names for better results.
- **The rules in `AGENTS.md`** (or `CLAUDE.md`, `.cursorrules`, `CONTRIBUTING.md`) are sent along with every question.
- **To have every file read**, use the side bar of the [VS Code extension](https://github.com/pankqx/plevel-watcher) once: it goes through the project part by part and keeps notes in `.plevel/`. Plevel then knows what the project is and what each file is for, so it finds files even when your question uses other words than the code.
- **It re-reads your files from disk on every question**, so edits you make are picked up immediately. Nothing is "learned" or remembered between questions beyond the chat history.
- **The context length slider matters.** At 8192 tokens roughly 3,500 tokens (about 12 KB of code) go to project snippets; at 16384 about 8,000. Bigger windows use more VRAM/RAM and make the first reply slower.
- Each chat remembers its project folder, and the last project is reopened at startup.
- Matching is by words, not by meaning: if your question shares no words with the code or the notes, the right file can be missed. Name the file or function.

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

![Making your own version of a model, with sample data](docs/models-light.png)

## Troubleshooting

- **"Can't reach Ollama"**: on Ubuntu run `sudo systemctl start ollama`, on Windows start Ollama from the Start menu; then press `Ctrl+R`. If Ollama listens elsewhere, start Plevel with `OLLAMA_HOST=http://host:11434 ./run.sh`.
- **Nothing opens**: `./run.sh --here` shows why. The messages of the last start are in `~/.local/state/plevel/plevel.log`.
- **Window does not open, mentions `xcb`**: `sudo apt install libxcb-cursor0`.
- **Slow replies**: check the performance page (or `ollama ps`) to see whether the model runs on GPU or CPU, and try the 1.5b model. Large project context makes the first token slower because the model must read all of it first.
- **Out of memory**: lower the context length or switch to a smaller model.

- **"does not support" or "unknown field" errors**: update Ollama (`curl -fsSL https://ollama.com/install.sh | sh`). Making models needs version 0.5.5 or newer.
- **A scanned PDF has no text**: `sudo apt install tesseract-ocr`, then attach it again.

Chats and the text of attached documents are stored in `~/.local/share/plevel/chats.db` (Windows: `%LOCALAPPDATA%\Plevel`; the App Center version: `~/snap/plevel/common/plevel`). Delete that file to wipe all history. The files Plevel makes are in `Documents/Plevel`.

## Development

```bash
./run.sh --here                          # run it and see its messages
.venv/bin/python tests/run_all.py        # every test, no screen, model or graphics card needed
```

On every push, GitHub runs the tests on Ubuntu and Windows and builds the packages ([build.yml](.github/workflows/build.yml)).

Layout:

```
plevel/
  main_window.py   the window and all app logic
  tree.py          a chat as cards: what continues, what branches off, where each card stands
  arrangement.py   what you changed on a map: places, sizes, names, colours, notes, connections, undo
  map_view.py      the canvas: camera, dragging, layout on the screen
  map_cards.py     what is drawn on it: cards, notes, stems, connections, the name
  map_tools.py     the colour picker, the shape panel, writing on the map
  chat_view.py     reading view: messages, code cards, welcome page
  mark.py, art.py  the logo and the plant, drawn in code; tools/make_art.py makes every picture from them
  scenes.py        the line drawings while you wait
  progress.py      how far, how long: learned from every answer
  work_view.py     drawing, percentage and time left together
  chat_list.py     the chats in the sidebar, with rename and delete
  jobs.py          several models, long documents, web: every job of more than one step
  job_view.py      steps, sources, file card, document chips
  documents.py     PDF, Word, PowerPoint, pictures -> text
  export.py        Markdown -> Word, PowerPoint, PDF
  web.py           search and page reading; the only file that goes online
  studio.py        the Models page and the team dialog
  task.py          run one slow function off the UI thread
  perf_page.py     performance page and sidebar monitor
  gauges.py        painted instruments: tiles, graphs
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
  system.py        everything that differs between Linux, Windows and the packages
  single.py        one window per user
  selftest.py      checks a packaged Plevel
packaging/, snap/  Windows, Microsoft Store and App Center
tests/             a fake Ollama server and the tests
```

## Fonts and icons

Bundled in `plevel/assets/fonts`: Hanken Grotesk, Bricolage Grotesque, JetBrains Mono and Inter, all under the SIL Open Font License 1.1. Icons are from [Lucide](https://lucide.dev) (ISC licence).
