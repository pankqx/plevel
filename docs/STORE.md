# Putting Plevel in the two stores

GitHub builds both packages on every push. Open the newest green run on the [Actions page](https://github.com/pankqx/plevel/actions/workflows/build.yml) and download them under *Artifacts*. What is left is yours to do, because both stores want a person behind the account.

Checked in December 2026. Stores change their pages often; the links lead to the official text.

## Ubuntu's App Center (Snap Store)

You need: an Ubuntu One account, about half an hour. Free.

1. **Account.** Sign in at [snapcraft.io](https://snapcraft.io) and accept the developer agreement.
2. **Name.** On your computer:
   ```bash
   sudo snap install snapcraft --classic
   snapcraft login
   snapcraft register plevel
   ```
   If the name is taken, choose another one and change `name:` in `snap/snapcraft.yaml`.
3. **Try the package first.** Unzip *plevel-snap* and:
   ```bash
   sudo snap install --dangerous ./plevel_1.0.0_amd64.snap
   snap run plevel
   ```
4. **Upload.** First where only testers find it, then for everybody:
   ```bash
   snapcraft upload --release=edge plevel_1.0.0_amd64.snap
   snapcraft release plevel 1 stable
   ```
5. **The page.** On snapcraft.io, *Listing*: the banner is `packaging/store/snap-banner-1920x640.png`, the screenshots are in `docs/`. Text and icon come from the package.

What is different inside a snap, because it is locked in:

- Graphics card numbers are not shown: `nvidia-smi` can't be reached from inside.
- The list of apps that use memory needs `sudo snap connect plevel:system-observe`, the temperature `sudo snap connect plevel:hardware-observe`.
- Folders outside your home need `sudo snap connect plevel:removable-media`.

## Microsoft Store

You need: a Microsoft account and a government ID and a selfie for the identity check. Free for a single person since September 2025 ([announcement](https://blogs.windows.com/windowsdeveloper/2025/09/10/free-developer-registration-for-individual-developers-on-microsoft-store/)). No certificate: the Store signs an `.msix` itself ([requirements](https://learn.microsoft.com/en-us/windows/apps/publish/publish-your-app/msix/app-package-requirements)).

1. **Account.** [How to open one](https://learn.microsoft.com/windows/apps/publish/partner-center/opening-a-developer-account): *Get started for free*, *Individual developer*. You can't change it to a company later.
2. **Name.** In Partner Center: *Apps and games*, *New product*, *MSIX or PWA app*, reserve **Plevel**.
3. **Identity.** Open *Product identity* and copy three values into `packaging/windows/identity.json`:

   | Partner Center | identity.json |
   |---|---|
   | Package/Identity/Name | `name` |
   | Package/Identity/Publisher (starts with `CN=`) | `publisher` |
   | Package/Properties/PublisherDisplayName | `publisherDisplayName` |

   Commit and push. The next build has them inside. An upload with other values is refused.
4. **Upload** the `.msix` from *plevel-windows* under *Packages*. It asks why the app needs **runFullTrust**. Answer: *Plevel is a desktop (Win32) app made with Python and Qt, packaged as MSIX.*
5. **Fill in the rest:**

   | Field | What to put |
   |---|---|
   | Category | Productivity |
   | Privacy policy | `https://github.com/pankqx/plevel/blob/main/docs/PRIVACY.md` (always needed for desktop apps) |
   | Live generative AI | Yes. The text comes from models on the user's own computer; reports go through *Menu, Report a harmful answer* |
   | Age rating | Fill in the questionnaire. Say that the app shows text made by AI and can open web pages |
   | Description | Below. The Store wants the part about Ollama **first** |
   | Pictures | `docs/map-dark.png`, `docs/exploring-light.png`, `docs/models-light.png`, `docs/performance.png` |
   | Store logos | `packaging/windows/Assets/`, wide picture `packaging/store/hero-1920x1080.png` |

6. **Notes for certification.** A tester without a model sees an app that can't answer, and sends it back. Write:

   > Plevel needs Ollama (free) on the same computer. 1. Install it from https://ollama.com/download. 2. Run "ollama pull qwen2.5-coder:1.5b" (1 GB). 3. Start Plevel, type "What is a solar pump?" and press Enter. No account and no graphics card are needed; on a computer without one the first answer can take a minute. AI answers are generated on the tester's computer. To report one: the dots at the top left, "Report a harmful answer".

   When somebody does report an answer, reply and act on it: the [Store policy](https://learn.microsoft.com/en-us/windows/apps/publish/store-policies) (11.16) asks for that.

### Description to paste

> **Plevel needs Ollama, a free program that runs AI models on your computer. Install it first from ollama.com.** The answers are written live by AI and can be wrong.
>
> Ask, and the answer becomes a card on a map. Click any card to go deeper, get it in simpler words or see an example. Every branch keeps its own short memory, so even a small model stays on the subject.
>
> • Reads PDF, Word and PowerPoint files, long ones part by part
> • Writes Word documents and presentations with speaker notes
> • Lets several models answer the same question and picks the best, or shares the work between them
> • Looks things up online when you switch Web on, and only then
> • Opens a code project and answers from your files
> • Shows how far an answer is and how long it still takes
>
> No account. Your chats and files stay on your computer.

## A new version later

1. Change the number in `plevel/__init__.py` and `snap/snapcraft.yaml` (a test checks that they are the same; the Microsoft Store refuses numbers that start with 0).
2. Push, wait for the green run, download, upload the same way.

## Before the first upload

- The repository has no licence file. Without one, nobody may legally reuse the code. That is fine for a store, but decide it on purpose. Plevel uses Qt through PySide6 under the LGPL: keep the Qt files replaceable, as they are now, beside the program.
- Search both stores for the name "Plevel" yourself. Whether a name is free to use as a brand is a legal question this page can't answer.
