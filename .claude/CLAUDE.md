# Cookbook

## Committing

- Commit proactively when a logical chunk of work is done, without waiting to be asked each time. Never push unless asked. To publish work, push a work branch (never `main`) and open a pull request; the owner reviews and merges it.
- Split large work into several commits, one per logical change, each leaving the project in a working state. Do not squash unrelated changes into one commit.

## Git commits

- Summary line: use Conventional Commits prefixes (`feat:`, `fix:`, `docs:`, `refactor:`, `chore:`, `test:`, ...) followed by a short imperative description, e.g. `feat: add team distribution solver`.
- Commit scopes: add a parenthesised scope after the type, e.g. `fix(parser): handle empty input`, only when the change is confined to one identifiable area (a module, package, or top-level folder) and the name is not obvious from the description. Omit it for cross-cutting changes. Reuse scope names already in the history rather than inventing variants.
- Avoid vague messages ("fix stuff", "update files"); the summary should say what changed.
- Add a body (after a blank line) only when the reason for the change is not obvious from the summary. Explain why, not what; the diff shows what.

## Project documentation

Docs for Claude, kept in the repository:

- @CONTEXT.md: glossary of the project's terms and top-level concepts. Use these terms exactly in code, commits and conversation.
- `ARCHITECTURE.md`: the big picture (components, how they relate, data flow) and the reasons behind design choices. Read it before changing structure or adding a component, and when a design looks odd.
- `CONVENTIONS.md`: idioms and placement rules that a linter or formatter can't enforce. Read it before writing new code.

Maintaining them:

- Record only what the source can't tell you: intent, vocabulary, rationale and non-obvious relationships. Don't list files, signatures or anything a quick search would find.
- Update a doc in the same change that makes it stale or introduces something worth recording (a new term, a design choice and its reason, a convention). Don't wait to be asked and don't batch it for later.
- Keep entries short. When a doc and the code disagree, trust the code and fix the doc.

## Testing

- When a test fails, fix the code. Change a test only when it is wrong or the requested behaviour changed, and say so. Never skip, delete or loosen a test to get it passing.
- Reproduce a bug with a failing test before fixing it, and keep that test.
- Ship tests with new or changed behaviour in the same change.
- Follow the project's existing test framework, layout, naming and helpers; do not introduce another framework or assertion library.

## Filesystem guardrails

This project has filesystem guardrails: certain dangerous or irreversible filesystem operations are blocked automatically, without a prompt. They are enforced by a `PreToolUse` hook (`.claude/hooks/fs-guard.sh`, registered in the project's Claude settings) on both the Bash and PowerShell tools. The guarded groups are:

- **Disk-level**: `dd`, `mkfs`, `fdisk`, `parted`, `wipefs`, and in Windows `format` and `diskpart` (including `Format-Volume` and `Clear-Disk`).
- **Outside the project**: deleting, moving, or changing permissions of anything outside the project folder: absolute paths, `~`, `$HOME`, drive roots, and `..` (for example `rm -rf ~`).

**Allowed without prompting.** These targets are exempt from every group above except Disk-level, so work with them directly and don't treat a block as a reason to retry in another form:

- Anything strictly inside a temp folder: `/tmp`, `/var/tmp`, the folder in `TMPDIR`, `TEMP`, or `TMP` (on Windows `%LOCALAPPDATA%\Temp`). The session scratchpad lives there, so it is covered. The temp folder itself is not.
- Anything strictly inside a Claude session worktree: `<repo>/.claude/worktrees/<name>/...`. The worktree folder itself and `<name>/*` are not.
- For deletes only, relative build or dependency output: `node_modules`, `bin`, `obj`, `dist`, `build`, `target`, `out`, `coverage`, `.next`, `.cache`, `.venv`, `__pycache__`, and similar.
- Files inside the project that git tracks, since git can restore them. A folder counts only when everything under it is tracked (no untracked or ignored files, no submodule). Uncommitted changes to a tracked file are not recoverable, so commit first if they matter. The guardrail files (`.git`, `.claude/hooks`, the Claude settings, `CLAUDE.md`) are never unlocked this way.
- For moves and overwrites only, a project path that does not exist yet (a rename destination, a new file). Overwriting an existing untracked file is still blocked.

The hook checks the literal path in the command, so it can't be tricked and neither should you try:

- Write the full absolute path (for example the scratchpad path from the system prompt). Relative paths into temp or worktrees, `~`, variables (`$TMPDIR`, `$env:TEMP`, `%TEMP%`), and braces are not exempt. Relative paths to tracked files work, unless the command changes directory first.
- A `..` anywhere in the path, or a wildcard in a folder part, is never exempt. A wildcard in the last part is fine only below the exempt folder (`/tmp/x/*`, not `/tmp/*`), and never unlocks tracked files: name them.
- Symlinks and junctions are resolved first; a link inside temp that points elsewhere is not exempt.
- A command that changes directory first (`cd`, `pushd`, `Set-Location`) gets no relative exemption: use absolute paths instead of `cd x && rm -rf build`.
- Every target of a command must be exempt; one outside target blocks the whole command.

- The user chose these guardrails deliberately. Do not avoid them: no rephrased or equivalent commands, aliases, scripts or wrappers, other tools or languages that touch the same files (`python -c`, `xargs`, `robocopy`, ...), and no editing of the settings, the hook, or this file to switch them off.
- When a guardrail blocks something, say what the operation would have done and why you wanted it, then wait for the user. They may run it themselves or give new instructions. If they decline, do not run it or an equivalent.
- The hook matches raw command text, so a command that only mentions a guarded operation (in a commit message, say) can be blocked too; reword it.
- In a sub-session or agent, finish the rest of the task and report the blocked operation to the parent session or the user.

## Git guardrails

This project has git guardrails: certain dangerous git operations are blocked automatically, without a prompt. They are enforced by a `PreToolUse` hook (`.claude/hooks/git-guard.sh`, registered in the project's Claude settings) on both the Bash and PowerShell tools. The guarded groups are:

- **Publishing**: `git push` to `main` or `master`, force-pushes, deletes, tag pushes, `--all` and `--mirror`, and a push that does not name its remote and branch (a bare `git push`, or `HEAD` alone).
- **Skipping safeguards**: `--no-verify`, `--no-gpg-sign`, and `commit.gpgsign=false`.

**Allowed without prompting.** Work with these directly and don't treat a block as a reason to retry in another form:

- A guarded command that carries an explicit absolute `git -C <path>` strictly inside a temp folder (`/tmp`, `/var/tmp`, the folder in `TMPDIR`, `TEMP`, or `TMP`, which includes the session scratchpad) or inside a Claude session worktree (`<repo>/.claude/worktrees/<name>/...`). Use this for scratch repositories, e.g. `git -C /tmp/demo clean -fd`.
- `git worktree remove` of a path inside `<repo>/.claude/worktrees/`.
- A plain push of a named branch other than `main` or `master`, e.g. `git push -u origin claude/new-recipe`. Name the branch literally: a variable or a wildcard blocks.

The hook checks the literal path in the command, so it can't be tricked and neither should you try:

- Write the full absolute path. A plain command in the current directory, a relative `-C`, `~`, variables (`$TMPDIR`, `$env:TEMP`), braces, a `..` or a wildcard in the path are never exempt, even when the current directory is itself a session worktree.
- Symlinks and junctions are resolved first; a link inside temp that points elsewhere is not exempt.
- Every git command in the line needs its own allowed `-C`; one plain push to `main` after an exempt command still blocks.

- The user chose these guardrails deliberately. Do not avoid them: no rephrased or equivalent commands, aliases, `git -c` overrides, scripts or wrappers, other tools that call git, and no editing of the settings, the hook, or this file to switch them off.
- When a guardrail blocks something, say what the operation would have done and why you wanted it, then wait for the user. They may run it themselves or give new instructions. If they decline, do not run it or an equivalent.
- The hook matches raw command text, so a command that only mentions a guarded operation (in a commit message, say) can be blocked too; reword it.
- In a sub-session or agent, finish the rest of the task and report the blocked operation to the parent session or the user.

## Test commands

- `uv run pytest`: all tests; they also build the real site.
- `uv run python scripts/build.py`: build `dist/`; lists every content problem and exits 1 on any.
- `uv run python scripts/corpus.py fetch` once, then `corpus.py search "<english words>" --ingredients a,b`: private TheMealDB corpus in `corpus/` (git-ignored).
- `uv run python scripts/nearcopy.py content/recepty/<slug>.md`: near-copy check against `corpus/sources/<slug>/`.
- Preview: the `site` entry in `.claude/launch.json` serves `dist/` on port 8766 (rebuild first).
