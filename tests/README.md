Run `python -m unittest discover -s tests -q` from the repository root. Tests use generated inputs and offline provider mocks. These checks cover software behavior only.

The eight optional [Philips iSyntax integration checks](../docs/ISYNTAX.md#reproduce-the-file-checks) read a local file when `PATHADINAI_TEST_ISYNTAX` is set. Use an authorised slide with scanner spacing, at least two levels and a nonuniform field of at least 512 × 512 pixels. These checks use a temporary registration and never download slides.
