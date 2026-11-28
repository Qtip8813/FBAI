# Echo Vault

The bot writes one note per decision into `Decisions/`, one per broker execution into `Executions/`, and keeps a note per ticker in `Assets/`. You write the lessons.

- [[Dashboard]]: live tables (needs the Dataview plugin)
- `Lessons/`: your own post-mortems. Use the **Lesson** template. This is the "swarm learning" loop: read rejected and losing trades, write what you learned, then turn repeated lessons into code or config changes.
- `Templates/`: Lesson template

## Rules of this vault
1. Generated notes are **read-only records**. Don't edit them; write a Lesson that links to them.
2. Agent reasoning is untrusted model/web text. It is stored inside fenced `text` blocks so it can't render links or run plugin code. Don't copy it out of those blocks into live notes without reading it.
3. Nothing here is read back by the bot. The vault is for you, not a control channel.
