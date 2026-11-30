# Install WayKit (formerly Lectic)

The recommended way is two commands, then talk to your assistant:

```bash
pip install lectic
waykit setup
```

The PyPI distribution is named `lectic`. It installs both the `waykit` and `lectic` commands. Setup offers a local library, a new private GitHub library, or an existing one. [GitHub library setup](GITHUB_LIBRARY.md)

That connects Claude Code and Codex through the [MCP server](MCP.md). The installed skill below is the other interface to the same knowledge; it works through your assistant's own file and command access. Both need Python 3.10+ and nothing else.

## As a skill

Install new copies as `waykit` (or `lectic`). The repository root is the skill; include all supporting folders, not just SKILL.md. Existing `lectic` and `expertise-compiler` installations remain supported and should be updated in place instead of duplicated. All names share the same knowledge home, so saved collections and capabilities do not need moving. Give the installation message in the README to your assistant; no manual terminal setup is needed.

### Codex

Ask:

> Use $skill-installer to install the repository root at https://github.com/tyreamer/lectic as a personal skill named waykit, including all supporting files.

The repository-relative skill path is `.`. The installed helper resolves its supported personal skill directory; follow it rather than assuming one universal directory across Codex versions. For a local development copy, ask Codex to use this repository's clean-copy installer with its personal skill directory as the destination. If `waykit`, `lectic`, or `expertise-compiler` is already installed, follow the update flow for that existing copy.

New installations are normally detected automatically; restart if absent. Describe your actual task, for example: “Use the transcripts in ./input to review my draft in ./plan.md for missing steps. Save this collection as Project Training for future work.” An explicit `$waykit` mention is an optional fallback (`$lectic` or `$expertise-compiler` for a legacy installation). [Official Codex installation guidance](https://learn.chatgpt.com/docs/build-skills).

### Claude Code

Ask:

> Install https://github.com/tyreamer/lectic as my personal waykit skill. Download and review the repository, then use its bundled installer to copy the complete skill to ~/.claude/skills/waykit. Preserve any existing installation.

This personal skill works across local projects. A project-scoped alternative is `.claude/skills/waykit`. On Windows, the assistant resolves `~` to your user home. Update any existing `lectic` or `expertise-compiler` copy in place rather than installing a duplicate.

Describe what you're working on and what would make the result useful, alongside the source files. If automatic matching does not activate it, use `/waykit` followed by that request (`/lectic` or `/expertise-compiler` for a legacy installation). Personal local skills are distinct from web/account skill installations. [Official Claude Code skill locations](https://code.claude.com/docs/en/skills).

## Installation contents

Before executing a task, the skill checks actual command access, Python 3.10+ and persistent project files. ChatGPT sessions without those capabilities should continue in Work mode with appropriate access, or another capable host. A mode name alone is not sufficient: [Work capabilities depend on permissions and environment](https://learn.chatgpt.com/docs/enterprise/chatgpt-work-local-security), and [command-network access has separate controls from web search](https://learn.chatgpt.com/docs/sandboxing). Handoff instructions retain the original inputs and goal; an automatic transfer is claimed only when it actually succeeds.

The core needs Python 3.10+ and the package dependencies: `cryptography`, plus `tomli` on Python 3.10. Install or upgrade Lectic through its package to obtain them. Processing YouTube links additionally needs a current `yt-dlp` executable on the assistant's PATH and network access. This optional dependency is detected, never installed silently. Ask your assistant to install it when you authorize setup; local transcript files work without it. [Caption selection, failure handling and live retest](YOUTUBE.md).

For a first real task and reuse checks, follow the [alpha testing guide](testing-guide.md).

The bundled `scripts/install_skill.py` copies reviewed local skill files: scripts, prompts, schemas, fixtures, and guidance. It excludes `.git`, user workspaces, and caches and refuses to overwrite a differing installation. It makes no network requests; downloading is the host assistant/installer's responsibility.

The installation may live outside your project, including paths with spaces. Knowledge lives separately in your WayKit home (below). Generated capabilities can be used immediately from their saved locations; global installation or publishing happens only when requested.

## Where knowledge is stored

WayKit keeps one home per user, shared by every project and every assistant on the machine: `~/.waykit` by default (or legacy `~/.lectic`), or the folder named by `WAYKIT_HOME` (or `LECTIC_HOME`). A project that already contains a populated `.expertise-compiler/` folder keeps using it, so nothing moves on upgrade; to consolidate such a project into the shared home, copy its `.expertise-compiler/` contents into the home once and remove the project folder. Ask “Where does WayKit store my knowledge?” and the assistant reports the resolved location and why (`explicit`, `project-local` or `user`). The home holds private originals; back it up like any other personal data and keep it out of version control.

If setup is blocked, ask the assistant to diagnose unavailable skill discovery, missing file/command access, or the missing local runtime. It should explain the specific blocker and help resolve it without teaching you compiler commands. File-access policies may require permission. A web-only chat cannot replace local execution in this MVP.

The clean installer continues to refuse differing installations. Use the separate updater below when an existing copy needs updating. Exact clean-install invocation is in [DEVELOPING.md](DEVELOPING.md).

## Updates

Ask your assistant:

> Update WayKit and enable automatic updates on this PC.

Or: “Is my installed WayKit current?”, “Check for an update now”, “Pause WayKit updates”, or “Turn automatic updates back on.” No terminal work is required from the user; the assistant operates the helpers below. Only enable periodic updates when requested.

The updater follows **`tyreamer/lectic`, branch `main`**. This is the current development channel, not a separately certified stable release. It downloads a pinned commit over HTTPS, validates the payload, parses Python/JSON, stages replacement, and retains the old installation. These checks verify packaging, not effectiveness or freedom from all software bugs. No model calls, subscription, GitHub login, or always-running service is required.

The installed copy is separate from a checkout. Updates never pull into a developer's working repository, extract a collection, regenerate a Capability Map, or mutate an older built artifact. Existing data stays in the WayKit home. The updater refuses a destination containing Git state or project data. Its scope is the compiler skill's instructions and supporting files.

An existing copy without an update receipt needs one explicit enrollment. The `--adopt` operation retains **the entire existing installation**, including unrecognized files, in a backup before installing the published payload. It does not merge customizations. Thereafter, added, deleted, or modified installed files prevent replacement; `--adopt` cannot override this check. Python bytecode caches are ignored. Review local edits instead of removing the receipt to bypass protection.

The current state, exact commit, last check, last result, changed files and backup paths are available with “Show WayKit's update status.” State and backups live outside the skill discovery directory, normally `~/.codex/waykit-updates/waykit/` (or legacy `~/.codex/lectic-updates/lectic/`). Legacy installations retain `lectic-updates/expertise-compiler/`. Other supported skill roots get an adjacent update directory. Receipts use version `1.0`, with a destination binding, upstream repository/ref, file SHA-256 hashes, commit, check interval and backup history. They are distribution metadata, separate from Expertise IR.

On **Windows**, the optional per-user scheduled task wakes hourly and at login, but contacts GitHub at most once every 24 hours. It runs without a console window, administrator privileges, stored password or AI session, and only while the user is logged in. Missed checks catch up when the machine/user is available. Offline checks, download failures, file locks and local edits preserve the installation and leave a `needs_attention` result for the assistant to explain. There are no push notifications. “Check now” bypasses the time gate; it does not bypass local-edit protection.

The independent runner can recover an interrupted folder replacement even when the installed directory is temporarily absent. Backups and adjacent `.receipt.json` files are retained until deliberately removed. To restore a backup, pause updates first, inspect the desired version and have the assistant restore it with its matching receipt; don't delete or reset receipts as a shortcut. A restored older version must remain paused until an update is wanted.

The downloaded payload is refreshed on disk. Use a new turn/task for new instructions; if the host still shows old metadata, restart it. Existing in-progress tasks may have cached instructions. Avoid updating manually midway through an active build.

### Assistant/contributor operations

Run the updater from a reviewed checkout for the first enrollment, using the actual installed location. The old installed copy might not yet contain it:

```text
python /path/to/waykit/scripts/update_skill.py update --dest /path/to/skills/waykit --adopt
python /path/to/skills/waykit/scripts/update_skill.py status --dest /path/to/skills/waykit
```

To enable the Windows schedule after enrollment:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "C:\path\to\waykit\scripts\enable_updates_windows.ps1" -Destination "C:\path\to\skills\waykit" -Python "C:\path\to\python.exe"
```

The setup checks the managed installation, creates a task for the current user, then enables the update receipt. Inspect the returned task name, action and next run, and exercise the task once before reporting success. Re-running setup is idempotent for that installation; it refuses to overwrite an unrelated task. `-Disable` pauses checks and removes that exact task. The simpler `update_skill.py pause --dest ...` leaves the task registered but makes it a no-op.

Subsequent manual updates use `update_skill.py update --dest ...` without `--adopt`. `status` is read-only and reports the most recent successful comparison; it does not contact GitHub. The standalone runner lives at `<state directory>/runner.py` and is refreshed after successful updates. It accepts the same commands and remains usable during recovery.

On macOS/Linux, the Python updater can be run manually. Automatic scheduler setup for those platforms is not supplied yet; `enable` sets the receipt flag only and does not create an OS schedule.

### Existing expertise-compiler installations

Use the actual legacy destination in the commands above. The clean installer and updater preserve its `name: expertise-compiler` metadata and matching default prompt, while new copies use `name: waykit` (or legacy `name: lectic`). Only these two interface metadata fields are adapted; no project records or generated capability names are rewritten.

The first updater release (`8ca8f79`) rejects the new name during download validation. For a managed installation on that release, have the assistant download/review the current checkout and run **that checkout's updater** once:

```text
python /path/to/waykit/scripts/update_skill.py update --dest /path/to/skills/expertise-compiler
```

This retains its file-edit protections, backup history, existing invocation name and scheduled task, and refreshes the independent runner so subsequent updates work normally. No receipt deletion or bypass of local-edit protection is needed. Unmanaged older installations use the same command with `--adopt` for their first enrollment. Do not merely rename an installed folder: update receipts and scheduled tasks refer to its actual path.

### ChatGPT versus the local skill

These instructions update the **local filesystem skill** used by the assistant that can access that folder. They do not update an uploaded ChatGPT workspace skill, account knowledge files, installed plugins, or ChatGPT/Codex itself. Those are separate installation/distribution paths. Do not claim that a user's separate ChatGPT copy is current without inspecting that installation. [Official OpenAI distribution guidance](https://learn.chatgpt.com/docs/enterprise/skills#skill-distribution-and-administration).
