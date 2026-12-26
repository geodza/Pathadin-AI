# Windows desktop package

This builds a single per-user installer for 64-bit Windows 10 (1809 or later) and Windows 11. The wizard supports English and Russian. A Windows Forms launcher runs the local service, opens the browser and provides a notification area menu. Reopening a shortcut forwards the request to the running instance. Dropping a slide on the launcher opens the viewer.

## Build and verify

Use a Windows x64 checkout with Git, Python 3.12 or 3.13 with pip, and the .NET Framework C# compiler included with Windows. Run from the repository root in PowerShell.

```powershell
py -3.12 packaging/windows/build.py --qa --output "$env:USERPROFILE\Downloads\PathadinBuild"
```

The first build downloads the [Python embedded distribution](https://docs.python.org/3.13/using/windows.html#the-embeddable-package), [Inno Setup](https://jrsoftware.org/isdl.php) from the pinned Tools.InnoSetup NuGet archive, and the x64 wheels. Each archive and wheel has a pinned SHA-256. The default cache is `%TEMP%\PathadinBuild`. Choose a short, dedicated cache path with `--work` to reuse it across builds. Add `--offline` to reuse a complete cache without accessing the network. End users do not need build tools or network access to install the application.

The builder exports the application from the current Git commit with a file allowlist. It reads the packaging scripts from the checkout. Commit app changes before building. Keep the launcher version aligned with `VERSION.txt`, and the Windows pins aligned with `requirements.lock.txt` plus the two app-local Visual C++ DLLs from the msvc-runtime wheel. The package excludes the developer environment, private settings, study folders, models, slide files and GPU libraries.

Every build checks the launcher, local HTTP routes, OpenSlide, iSyntax and the CPU execution provider. The `--qa` option builds a temporary installer with the same staged files and with compression disabled. Shortcuts stay inside the test directory and the uninstall entry is disabled for this check. Verification installs to a path containing Cyrillic characters, repairs a missing file, compares payload hashes, runs an ONNX graph and checks that uninstall preserves unmanaged files. The final installer and its SHA-256 file are produced separately. The build does not sign executables or publish a release.

## Desktop operation

- Default program folder is `%LOCALAPPDATA%\Programs\Pathadin AI`. The desktop workspace is `%LOCALAPPDATA%\Pathadin AI\data`. Optional API settings are in `%LOCALAPPDATA%\Pathadin AI\.env`. After editing the settings, exit via the tray icon and restart.
- For manual diagnostics run `Pathadin AI.exe --self-test` and check its exit code. This uses temporary data, checks both local pages and stops the server without opening the browser. Exit code 0 indicates success.
- For an unattended install use `/VERYSILENT /SUPPRESSMSGBOXES /NORESTART /LANG=english /TASKS=""`. Use `/LANG=russian` for Russian. The app launches only when selected in the interactive wizard.
- Save your work, pause running jobs and exit through the tray icon before updating or uninstalling. A stable [application mutex](https://jrsoftware.org/ishelp/topic_setup_appmutex.htm) prevents replacing files while the desktop launcher is running. The uninstaller keeps saved studies, model files and credentials in the separate workspace. Protect that directory when retiring a workstation.
