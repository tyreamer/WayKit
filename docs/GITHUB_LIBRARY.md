# Your private GitHub library

Install WayKit on each computer. Each person can create a private GitHub repository for their knowledge. The same repository holds many collections. The WayKit application updates separately. For this option, both Git and the GitHub CLI must be installed and the GitHub CLI must be signed in to an account with write access. Local-only setup remains available.

On the first computer, tell your assistant which existing collections to include:

> Create a private GitHub library for me. Include my speaking and trading collections. Show me the selection before uploading it.

On another computer:

> Connect WayKit to my existing private GitHub library, OWNER/waykit-library. Show me which collections you found.

Restart an already-open assistant once after setup. The local WayKit connector then uses the selected library across projects. Hosted chat providers need their own connection to a running WayKit service.

## Setup for assistants

Use WayKit 0.3.4 or later for automatic browsing. Install the latest `lectic` package from PyPI, or use the wheel from the [latest official GitHub release](https://github.com/tyreamer/WayKit/releases/latest) when it is newer. The installed command is `waykit`. Interactive `waykit setup` offers local, create, and connect choices. The equivalent explicit commands are:

```text
python -m waykit.cli setup --create-library OWNER/waykit-library --collection "Collection A" --collection "Collection B"
python -m waykit.cli setup --connect-library OWNER/waykit-library --yes
python -m waykit.cli library sync
```

Create previews the collection names and portable file count before upload. Use `--yes` only with an authorized selection. Omitting every selection creates an empty library. Selected collections include saved source material and builds. Exports belonging to their builds and captures whose memberships are entirely within the selection travel with them. Shared captures involving an unselected collection stay behind. The original local library is preserved. To switch back, use `waykit library use-local`. Connecting the same repository again reactivates it.

## Browse your collections

Open the private repository on GitHub. Its front page lists each collection by name. When available, the row links straight to a saved method and an exported agent skill for the current source revision. Empty libraries show how to get started.

WayKit 0.3.4 builds this catalog at creation and refreshes it during sync. Existing GitHub libraries receive it on their first connection or sync with the updated package. Keep personal notes outside the marked navigation blocks.

## Follow related packs

The **Related packs** section on GitHub shows a diagram and a table. In the table, find your current pack and follow a neighbor's name to open it. Each connection explains why the other pack is relevant. You can also start inside a pack's folder and select **Explore related packs in this library**. Large libraries show up to 16 connections in the diagram and every connection in the table.

Sync rebuilds the map from active packs. WayKit can recognize shared sources and closely matching pack titles. When preparing a pack, a connected agent can record a more specific relationship based on the material, explain when to use it, and remember corrections. For example, ask “Which pack would help me next, and why?” The links describe subject matter and intended use. WayKit does not collect browsing history.

## Working on two devices

Local assistant requests refresh the working copy before using it. Saves checkpoint local changes and push them to the private repository. Work on a disconnected device stays local and is retried on a later request or explicit sync. Sync runs during WayKit operations; there is no background daemon. The home lookup displays the last known sync state. A private repository is checked before remote access. People sharing a single pack receive an exported pack separately.

If both histories advance independently, WayKit reports a conflict and preserves the local commit and incoming Git revision. An assistant can compare local `HEAD` with `refs/waykit/incoming` in the reported knowledge folder, merge the changes with the user, then run sync. Pushes always require a fast-forward. After reconciliation, other devices can pull the result.

The GitHub repository contains portable library data. Credentials, runtime locks, machine preferences, project sessions, and the original unselected collections stay local. Normal GitHub repository and file size limits apply.
