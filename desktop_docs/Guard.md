# Saving workspaces safely

Two windows can open the same workspace. If one saves first, the other refuses to replace the changed file. A conflict leaves the edits in that window and its recovery copy intact.

## If a save is blocked

1. If another save is in progress, retry in a few seconds. Saves in the same folder briefly share a writer lock.
2. If the file changed or disappeared, keep the current window open. Choose **Save as…** and use a new name, such as `Study-review-02.pathadin.json`. Existing files are protected even when the file picker offers to replace them.
3. Reopen the original in another window and compare the copies before deciding which to keep. Pathadin does not merge separate edits.

## Backup and recovery

Before a major revision, save the current workspace and use **Save as…** to make a new working copy. Subsequent saves go to that new file. Keep a separate backup of the workspace, original slides, required companion folders and model files in an approved location. A workspace contains local file references and may include sensitive annotations or measurements.

If automatic recovery is enabled, **Recover workspace** opens a recovery copy as an unsaved project. Save it under a new name. Recovery files are temporary and can be removed after a successful save or a deliberate discard. A recovery file changed elsewhere is left alone.

## Scope

The guard compares the file identity, modification time, length and SHA-256 digest of the bytes read at open or last saved. A rewritten file or a changed timestamp can trigger a conflict even when the visible content looks identical. A short Windows named mutex or macOS directory lock covers the comparison and atomic save. The operating system releases it on process exit. There are no lock files to delete.

The lock coordinates local Pathadin windows that use this guard. Other editors, earlier releases and synchronization tools can ignore it. Avoid editing a synced copy on another device at the same time. If the filesystem cannot provide the lock, save to a different local folder.
