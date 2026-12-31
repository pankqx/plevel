# Privacy

*Plevel, version 1.0 and later. Last changed: 31 December 2026.*

**Plevel does not collect anything.** There is no account, no telemetry, no advertising and no server of ours. We never see your chats, your files or how you use the app.

## What stays on your computer

- Your chats, the text of documents you attach, and your settings. On Ubuntu in `~/.local/share/plevel` and `~/.config/plevel` (App Center version: `~/snap/plevel`), on Windows in `%LOCALAPPDATA%\Plevel`.
- The files Plevel makes, in `Documents/Plevel`.
- Questions and answers go between Plevel and Ollama, a separate program on the same computer. Ollama has its own terms and privacy policy. If you set `OLLAMA_HOST` to another computer, they go there.

They are kept until you delete them: a chat with its delete button, everything by deleting the folders above. The files are not encrypted by Plevel; anybody who can use your account on the computer can read them.

## What leaves your computer, and when

- **The Web switch.** It is off at every start. While it is on, your question is turned into search words. These go to a public search engine or Wikipedia, and Plevel then opens some of the pages it finds, like a browser would. Those sites see your internet address and the search words or the page you asked for. Your files, documents and earlier answers are not sent.
- **Downloading a model.** When you download one on the Models page, Ollama fetches it from its library.
- **Report a harmful answer.** Opens a public form on GitHub in your browser. Nothing is filled in from your chats.

## Your choices

Leave the Web switch off and nothing you type goes online. Delete a chat and its messages and documents are gone from the database. Uninstalling the app does not delete your chats; delete the folders above for that. On Windows, the Microsoft Store version removes its own data when you uninstall it.

## Children

Plevel is not made for children. The answers come from AI models that you choose, and are not checked by anybody.

## Questions

Open an issue at [github.com/pankqx/plevel/issues](https://github.com/pankqx/plevel/issues) (public), or write to pankqx@gmail.com. If this page changes, the date above changes, and the [history](https://github.com/pankqx/plevel/commits/main/docs/PRIVACY.md) shows what is different.
