# Open Pathadin Research 0.4

**[English guide](README.md) · [Eesti](Start-ET.md) · [Русский](Start-RU.md)**

| What you want to do | How to start |
|---|---|
| Try it here with optional NVIDIA acceleration | Use **Pathadin Workstation.exe** in the local release folder. Keep the unpacked application and the development environment in place. Select **Models → Device** to choose CUDA for a compatible model. CPU is the default. |
| Run a self-contained copy on Windows x64 | Extract **Pathadin-Research-0.4-Windows-x64.zip** and open **Pathadin Workspace.exe** inside the extracted folder. This version runs on CPU. |
| Install for one Windows account | Use **Pathadin-Research-0.4-Setup-x64.exe**. It contains the same CPU build as the portable ZIP. It creates a separate 0.4 application folder and offers an optional desktop shortcut. |
| Inspect or extend the software | Extract **Pathadin-Research-0.4-source.zip** and begin with **DESKTOP.md**. The original project README describes the earlier application. |

All versions open a native desktop window and use local files. The Windows builds are unsigned research previews. The private Windows build includes [TestisAI Pyramid 9](Ready-models.md) for non-commercial research. The public source archive excludes weights. No slides are included. Choose one launch method and avoid editing the same workspace in two windows.

## First session

1. In **Library**, open your slide. Check the physical pixel size before measuring.
2. Select a region in **Workspace** and open **Guided mask**. Mark foreground and background, correct the edges with the brush and save the mask.
3. In **Models → Training → Train from masks**, select reviewed examples with a consistent foreground definition. Set aside separate cases for testing. Export the trained model if you want to reuse it elsewhere.
4. Choose **Analysis → Local models**, select a different region and run inference. Open the result in **Activity** to change the displayed class or inspect uncertain areas.

The globe in the header changes the interface language. The desktop has eight languages, including Estonian and Georgian. The setup wizard has six. Some technical messages remain in English.

For an earlier 0.2 project, save a copy under a new name. Keep original 5.2.1 studies in that application. See [migration coverage](Feature-map.md), [training limits](Pixel-training.md) and [verification notes](Verification.md).
