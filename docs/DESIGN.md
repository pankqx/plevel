# How Plevel's interface is built

The techniques behind the look, so you can rebuild it or use them in another project.

## The idea comes first

Generated designs look generated because they start from a style ("dark, purple gradient, glass").
Designed ones start from the subject. *Plevel* is Czech for **weed**, the plant that grows where nobody planned it,
goes deep, and branches. That is also what happens when you follow a question. So:

- the logo is a weed whose leaf is an **eye**: stem and leaf make a P. The same eye is the loading animation. It
  reads along a line, looks around, thinks with its lid half down, and blinks when it is done
- a chat is a plant: questions continue down the stem or branch off, and a side question puts out a small leaf
- progress is a red stem that grows from left to right
- everything around those stays plain, so they are what you remember

![The poster](poster.png)

**Try this on any project:** write down five physical things from its world before choosing a colour. Build one of them.

### The drawing

- Four inks on forest green: mint, bone, crimson and the green itself. Printed-poster grain, no shading.
- One grid (100 x 100) for every size. Below 30 px the hairlines go and the lines get thicker, or the small icon turns to mud.
- `mark.py` and `art.py` draw it in code; `tools/make_art.py` makes every icon, tile, banner and the poster from them.
  Change a curve once and it changes everywhere.
- A dark rim around the leaf holds it on any background, light or dark.

## Colour

1. **Give every colour one job.** Green-on-bone (or bone-on-green) buttons: press this. **Red: a model is working right now**, and nothing
   else, so you see it from across the room. Mint: where you are and where a link leads. Ochre: something needs you.
   Orange, blue, yellow and pink are CPU, GPU, RAM and VRAM, everywhere. The six **card inks** (leaf, honey, sky, clay,
   plum, slate) mean whatever you want them to mean, so the app never uses them for anything itself. Red is not one of them.
2. **Tint your greys.** No grey here is neutral; each leans green. Pure `#808080` looks unfinished beside real colour.
3. **Dark mode is a second palette, not an inversion.** The sidebar is darker than the page in both themes, and
   accents get lighter on dark so they don't sink.
4. **Solid fills instead of glass.** Depth comes from two surface tones and space. Blur costs GPU time your model needs.
5. **Test it.** `tests/test_ui.py` fails if any text drops below 4.5:1 contrast. CPU/GPU and RAM/VRAM, the pairs that
   share a graph, were checked for colour-blind separation too.

## The map

- **Zoom changes what is said, not only its size.** Close: the whole text. Further: the headline, and how the text begins, set
  again in letters you can read. Far: headlines only. Shrinking a page of text gives you grey stripes.
- **The camera frames, you steer.** A new card brings itself into view; as soon as you pan or zoom, the camera is yours until your next question.
- **Place follows meaning.** Down is "and then", right is "about this". Nothing overlaps (`arrange()` is tested for it), and a dragged card takes its branch along.
- **Yours beats the app's.** What somebody moved, sized, named or coloured stays, and the app arranges the rest around it. A note steps aside for a new
  card, unless it was laid there on purpose. Every change can be taken back.
- **A branch has weight.** While you drag, the card is under your hand, and what grew from it follows a little later, the further away the later. The timer
  runs only until the last card has arrived.
- **Tools appear where they work.** A card shows its colours, its size grip and its menu only when you point at it. One panel holds what belongs to the whole map.
- **Show the work where it will be.** While a map is written, the cards that are still to come already stand there, dashed. Waiting is shorter when you can see its end.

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
| **Short** | 130 / 220 / 650 ms | Hover, panels, readings. Only the liquid and the drawings take longer. |
| **Never lie about progress** | `progress.py` | Measured speeds, a number that only goes up, and it slows down instead of standing at 100%. |
| **One scene per kind of work** | `scenes.py` | Searching, reading, planning, writing, judging each have their own line drawing, so a glance tells you what it is doing. 30 frames a second, only while there is work and only while visible. |
| **A still picture is also a design** | *Reduce motion* | Every scene has one frame that says the same thing standing still. |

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
