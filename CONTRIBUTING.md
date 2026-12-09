# Contributing

Thank you for helping. Issues and pull requests are welcome.

- **Open an issue first** for anything larger than a small fix, so we can agree on the approach.
- **Keep it small and general.** Agent Lanes is a few scripts that other people copy into their repos; it should stay readable in one sitting and free of anything specific to one organization.
- **Every fix ships a test** that fails without it. Tests never touch GitHub: see `tests/test_lanes.py` for how lane branches are kept in memory.
- **Run the checks** before you open a pull request:

  ```
  uvx ruff check .
  uvx ruff format --check .
  uvx pytest tests -q
  ```

- **`hooks/lanes.py` is copied into other repos**, so it carries `# fmt: off`, has no dependencies beyond the Python standard library, and must stay lint clean under a broad rule set.
- **Never put secrets or personal data** in code, tests, fixtures or examples; build any secret-shaped test string at run time, as the tests do.
- Write documentation in US English, in plain, specific sentences.

By contributing, you agree that your contributions are licensed under the Apache License 2.0.
