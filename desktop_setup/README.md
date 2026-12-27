# Pathadin Workspace 0.3 offline setup

The optional unsigned Windows x64 installer places the native desktop preview in
`%LOCALAPPDATA%\Programs\Pathadin Workspace 0.3` for the current Windows account.
It requires no administrator privileges or network connection. It does not open
the application or migrate any files. Pathadin AI 5.2.1 remains a separate app.

The installer offers English, Russian, German, French, Spanish and Italian.
The desktop application also offers Estonian and Georgian. The Start menu
shortcut is created if available. The desktop shortcut is opt-in. Existing
same-name shortcuts are preserved. If a link is unavailable, open
`Pathadin Workspace.exe` in the installation directory.

Setup refuses an existing installation folder, including silent installations.
For a reinstall, close the application, keep backups of your workspaces,
slides and models, and use Windows Settings to uninstall **Pathadin Workspace
0.3** first. If other files remain there, preserve them separately or use
the portable ZIP. Store your work outside the installation directory.

## Rebuild

Use the local Inno Setup 7 compiler and the extracted Windows x64 ZIP.
The stage is the folder containing `Pathadin Workspace.exe`, `app`,
`runtime`, documentation and notices. No additional downloads are made.
The wizard artwork and application icon are included in `art`.

From this directory, set `$compiler`, `$stage` and `$destination` to absolute
paths for ISCC.exe, the extracted folder and an empty output folder.

```powershell
& $compiler --no-ide-signtools "--define=Stage=$stage" "--output-dir=$destination" .\Workspace.iss
```

The output file is `Pathadin-Research-0.3-Setup-x64.exe`. The uninstaller
is stored under `.setup` alongside the shipped files.

## Isolated verification

On Windows with Python 3.11 or later, run the following command.

```powershell
python -B .\verify.py $compiler $stage
```

The verifier builds a separate uncompressed QA variant in a temporary directory.
It checks the preprocessed script for redirected paths and disabled uninstall
registration before running that variant. It tests destination protection,
individual file hashes, shortcut collision handling, default task selection,
and removal with an unmanaged file present. It never runs the release
installer or the desktop application.
