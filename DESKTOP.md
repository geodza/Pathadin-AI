# Pathadin Workspace · Native preview

Pathadin Workspace 0.5.1 builds on the 5.2.1 source at 3c246e7. Run `desktop_main.py` for the native application. The original 5.2.1 launcher and application code are unchanged. See the [desktop guide](desktop_docs/README.md) for the preview and the [feature map](desktop_docs/Feature-map.md) for remaining migration work.

In a fresh Python 3.12 environment on Windows, run these commands from the repository root. Installing dependencies requires a package source. Once installed, the desktop runs locally.

    python -m pip install -r requirements-desktop.txt
    python desktop_main.py --self-test
    python desktop_main.py

For macOS, see the [experimental build instructions](mac/README.md). The Git checkout contains source code. The Windows ZIP, installer and machine-specific workstation launcher mentioned in the user guides are separate build artifacts.

The source also contains an optional Windows launcher in Launch.cs. It expects app/desktop_main.py and runtime/pythonw.exe together with matching native dependencies. The prebuilt Windows archive provides that layout. The Qt interface uses shared libraries. See desktop_docs/licenses for source and license information.

## Verification

    python check_desktop.py

The iSyntax check needs PATHADINAI_TEST_ISYNTAX set to a local authorised example. The inference check creates a small ONNX detector in a temporary directory. For the optional V9 integration test, provide the original private payload in ready_models/testisai-pyramid-9 and set PATHADIN_TEST_V9_FIELD to the original V9 reference PNG. No weights or slides ship with the public source. QtTest is included in the developer wheel. Only runtime widgets are packaged with the portable build.

The desktop preview was tested on Windows x64 with Python 3.12 and the private Python 3.13 runtime. The optional WORKSTATION launcher build expects this developer machine’s folder layout. Use the normal launcher for distribution. Plan for separate dependency, packaging and user-interface tests before distributing a macOS application.

## Windows distribution

See [the desktop installer instructions](desktop_setup/README.md) for the per-user offline setup. The original packaging/windows directory belongs to 5.2.1. See the [quick start](desktop_docs/Start-here.md) and [verification notes](desktop_docs/Verification.md) for the preview.
