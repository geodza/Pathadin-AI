# Pathadin Workspace on macOS

This folder supports launching the native Qt desktop from source and building an unsigned local Finder app. Both use a Python virtual environment on the target Mac. The app copies the desktop source and slide engine into its own Resources folder. It keeps an absolute reference to that virtual environment, so keep the environment at the same path.

The build has no installer, signing, notarization or packaging for distribution. Finder launch and the scanner libraries still need verification on a Mac. The build host must permit locally built applications.

## Prepare a local environment

Use a native Python 3.11 or newer environment with compatible macOS wheels for that Python version and CPU architecture. Start in the extracted source directory containing desktop_main.py. You can use an existing compatible virtual environment. To create one locally, point WHEELS at a trusted, complete offline wheel folder.

~~~sh
WHEELS="/absolute/path/to/local/wheels"
python3 -m venv .venv
.venv/bin/python -m pip --disable-pip-version-check install --no-index --only-binary=:all: --find-links "$WHEELS" -r mac/requirements.txt
~~~

Those commands write only to the project environment and use the local wheel source. Pathadin uses Qt Widgets and Qt SVG. FastAPI and HTTPX are dependencies of the shared Python engine. The desktop entry point starts no web server.

Optional capabilities require compatible local packages and their native libraries. Run only the commands for the features you need.

~~~sh
.venv/bin/python -m pip --disable-pip-version-check install --no-index --only-binary=:all: --find-links "$WHEELS" openslide-python openslide-bin
.venv/bin/python -m pip --disable-pip-version-check install --no-index --only-binary=:all: --find-links "$WHEELS" pyisyntax
.venv/bin/python -m pip --disable-pip-version-check install --no-index --only-binary=:all: --find-links "$WHEELS" onnx onnxruntime
~~~

Availability depends on the supplied wheels. If a reader is unavailable, the ordinary image viewer can still run. ONNX requires a CPU execution provider. Import checks alone do not verify a scanner format or trained network.

## Check and launch

~~~sh
.venv/bin/python -I -B mac/pathadin.py check
.venv/bin/python -I -B mac/pathadin.py test
.venv/bin/python -I -B mac/pathadin.py run
~~~

Use the check command with --full to require OpenSlide, iSyntax and ONNX. The test command runs the desktop self-test with a temporary workspace. The run command also accepts local slide paths or a single saved workspace after the command name.

## Build a local Finder app

~~~sh
.venv/bin/python -I -B mac/pathadin.py build --output "build/Pathadin Workspace.app"
open "build/Pathadin Workspace.app"
~~~

The build refuses to replace an existing destination. Use a fresh name after changing the source or moving the environment. The build skips slide files, user workspaces, model weights and environment configuration. Normal desktop use keeps application data under ~/Library/Application Support/Pathadin Workspace unless PATHADIN_WORKSPACE_HOME is set.

If Finder fails to open the app, try the source launch from Terminal and review the reported dependency or macOS policy issue. Check that the Python environment still exists and matches the Mac architecture. Before relying on the build, verify a local image, a saved measurement, an actual slide from each required scanner family and a known model result.
