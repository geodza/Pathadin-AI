Run `python -m unittest discover -s tests -q` from the repository root. Tests use generated inputs and offline provider mocks. These checks cover software behavior only.

Run `python tests/benchmark_paths.py` to time mask generation, polygon measurements and field preparation on a generated slide. The optional slide variable below adds one first read and three repeated overview reads. See [the comparison procedure](../docs/MAINTENANCE.md#local-performance-checks).

Use Node.js to run each top-level `tests/*.cjs` check. The two integration checks, `node tests/he_ui/test.cjs` and `node tests/he_ui/viewer.cjs`, also need jsdom installed in your test environment. Set `PATHADIN_PYTHON` to the Python executable with the project dependencies installed.

The eight optional [Philips iSyntax integration checks](../docs/ISYNTAX.md#reproduce-the-file-checks) read a local file when `PATHADINAI_TEST_ISYNTAX` is set. Use an authorised slide with scanner spacing, at least two levels and a nonuniform field of at least 512 × 512 pixels. These checks use a temporary registration and never download slides.
