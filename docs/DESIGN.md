# How Plevel's interface is built

The techniques behind the look, so you can rebuild it or use them in another project.

## The idea comes first

Generated designs look generated because they start from a style ("dark, purple gradient, glass").
Designed ones start from the subject. Plevel has "level" in it, so the app borrows from a **spirit level**:

- the mark is a vial; its bubble drifts while the model thinks and settles when it is ready
- the performance tiles are tanks that fill with liquid
- everything around those two stays plain, so they are what you remember

**Try this on any project:** write down five physical things from its world before choosing a colour. Build one of them.

## Colour

1. **Give every colour one job.** Cobalt means "you can act on this". Coral, teal, yellow and magenta mean CPU,
   GPU, RAM and VRAM, everywhere. Yellow-green is only the mark. Bright colours look expensive when they mean something.
2. **Tint your greys.** No grey here is neutral; each leans blue. Pure `#808080` looks unfinished beside real colour.
3. **Dark mode is a second palette, not an inversion.** The sidebar is darker than the page in both themes, and
   accents get lighter on dark so they don't sink.
4. **Solid fills instead of glass.** Depth comes from two surface tones and space. Blur costs GPU time your model needs.
5. **Test it.** `tests/test_ui.py` fails if any text drops below 4.5:1 contrast. CPU/GPU and RAM/VRAM, the pairs that
   share a graph, were checked for colour-blind separation too.

## Type and spacing

- Two families with different jobs: Bricolage Grotesque for headings and big numbers, Hanken Grotesk for everything else.
- Make important things **larger or heavier, not both plus coloured**.
- Use digits of equal width (`tnum`), or changing numbers will shake.
- Sentence case. ALL-CAPS labels over every section are a giveaway.
- Corners grow with size: 6, 9, 14, 20 px. One radius everywhere looks like a template.
- Line up what people *see*. Icon buttons have 10 px of invisible padding, so text above them is moved in to match.

## Motion

All of it is in `plevel/motion.py`.

| Technique | Where | Why it works |
|---|---|---|
| **Retargeting** | `Glide.to()` | A new reading mid-animation starts from where the value *is*, so nothing jumps. This is most of what "smooth" means. |
| **The photo curtain** | `crossfade()` | Changing theme or page touches hundreds of widgets. Photograph the old view, lay the photo on top, change everything underneath, fade the photo. One picture animates instead of hundreds of widgets. |
| **Slide over, don't squeeze** | settings panel | Squeezing the chat would re-wrap every line on every frame. |
| **Skip invisible frames** | `Glide(step=...)` | The graph moves about 4 px a second. Painting only when it has moved half a pixel, plus the same limit on the other gauges, cut the page's CPU use from 31% to 13% of a core in testing. |
| **Stop when done** | everywhere | No idle loops. Hidden or minimised widgets jump straight to their value. |
| **Ease out** | `OutCubic` | Fast start, soft landing: the app feels like it answered at once. |
| **Short** | 130 / 220 / 650 ms | Hover, panels, readings. Only the liquid and the mark take longer. |

## Painting tricks

- **Text that stays readable over a moving edge** (`LevelTile`): draw the words twice, dark ink for the empty part and
  contrasting ink for the liquid, each clipped to its own area.
- **A wave that dies out**: one sine curve times an "energy" value that eases from 1 to 0. Big changes make bigger waves; small ones make none.
- **Curves that don't lie** (`_smooth`): control points sit halfway between readings at the same height, so the line never goes above or below real data.
- **Sharp tinted icons** (`icons.py`): keep one SVG with `currentColor`, swap the colour, cache the result.
- **Focus rings for keyboards only**: `setFocusPolicy(Qt.TabFocus)`.

## Words

- Say what it means, then what to do: "Too big for the GPU. A smaller model or a shorter context length helps."
- A button says what happens: "Try again", not "Regenerate".

## Adding something new

1. Put colours in **both** palettes in `theme.py`, and read them as `theme.X` when painting.
2. Animate with `Glide`. Never start a repeating `QTimer` for looks.
3. Take a screenshot in light and dark and look at it at full size.
4. Remove one thing.
5. Run `tests/test_ui.py`.

## Prompts that get designed results from an AI

- "Name five physical objects from this product's world and base the one memorable element on one of them."
- "Give each colour a single job and list the jobs. Remove any colour without one."
- "Render it, look at the screenshot, list five things that look templated, then fix them."
- "Nothing may animate while idle. Measure CPU with the page open and tell me the number."
- Say what you *don't* want by name: glass blur, purple-to-blue gradients, glowing borders, identical cards, all-caps labels.
