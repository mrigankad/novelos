# Getting started: your first book in ten minutes

This walks through one book from an empty library to an exported EPUB. You need Novel OS running
(see the install section of the [README](../README.md)) and one model connection. A Claude Code
or Codex login is the quickest, because it needs no API key.

## 1. Connect a model (2 minutes)

Open **Settings > Connections** in the studio.

- **Claude Code:** run `claude login` in a terminal, then choose the Claude Code connection and
  press Test.
- **Codex:** run `codex login`, then choose the Codex connection and press Test.
- **Ollama:** start Ollama with a model pulled, then use the Ollama connection. For Ollama Cloud,
  put `OLLAMA_API_KEY` in `.env` and restart.
- **An API key:** paste it into the provider's row, or put it in `.env` (see `.env.example`).

Test sends one small request and reports ok or the error. Nothing else is needed until a stage runs.

## 2. Start a book (1 minute)

On the library, press **New book**. Give it a working title, a genre and a target length in words.
The target sets the word budgets the Architect plans against. You can change it later.

Novel OS creates the book's agent cast on first use: Architect, Scribe, Editor, Guardian, Curator
and Researcher. You do not need to set them up.

## 3. Add a chapter and plan it (2 minutes)

On the book page, type a title in **Add a chapter** and press **Add**. Open the chapter.

Press **Chapter agents**, then **Plan**. The Architect writes a synopsis and a list of beats, each
with a word budget. Edit the beats in the Plan tab if you want a different shape. Beats are the
contract the draft has to meet, so a beat you delete is a scene the Scribe will not write.

## 4. Draft beat by beat (2 minutes)

Press **Draft** in the same panel. The Scribe writes one beat at a time, in the author's voice
once a Voice DNA exists, and then runs a beat check that reports how much of each beat the prose
covers. When the draft finishes, the text appears in the editor.

Draft candidates per beat (the setting on the book page) make the Scribe write two versions of
each beat by default and keep the better one. Set it to 1 to save model calls.

## 5. Check continuity (1 minute)

Open **Continuity** in the sidebar. Findings are deterministic checks against the Codex and the
text, and each one quotes the sentences it rests on. Use **This is intentional** when a finding is
a choice you made. That becomes a ruling every agent follows.

To see the Guardian's model pass, run **Check** from the chapter agents panel.

## 6. Talk to the room (2 minutes)

Open **Agent room**. Type `@Scribe` and ask for a change, for example "open the letter scene on the
handwriting". The Scribe replies. If it hands work to another agent, the handoff appears as a card:
**Approve** runs it, **Skip** drops it. Under **Ask before acting** nothing changes without approval.
**Autopilot** applies changes and hands off without asking. Every change is saved as a version, so
you can compare or restore it in **Drafts and versions**.

## 7. Export (1 minute)

Open **Publish and distribute** and choose EPUB, DOCX, PDF, HTML or Markdown. EPUB is a standard
ebook file for most readers. The export uses the named styles on the book page, so changing a style
updates the whole book.

To back up the whole book, use **Download backup** on the book page. The `.novelos.zip` file restores
the book, its memory and its media. It does not contain API keys.

## Next steps

- Import a manuscript instead of starting empty: in the library, drop a Word, Markdown, text or EPUB
  file. You see the chapter split before anything is saved.
- Teach it your voice in **Voice Lab**. Paste a few thousand words of your own writing; the score on
  each chapter shows how close a draft sits to that voice.
- Send a chapter to beta readers from **Beta readers**. Each reader gets a private link that works on
  a phone.
- Connect Claude Code, Cursor or Codex to the book with
  `claude mcp add novel-os -- python -m novel_os mcp`.
