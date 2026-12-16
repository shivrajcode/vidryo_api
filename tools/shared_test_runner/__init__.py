"""Vidyro Shared Test Runner.

A standalone, standard-library-only CLI that lets every intern run their
module's JSON-defined API test cases against localhost (or an explicitly
approved staging environment) and keep PASS / FAIL / BLOCKED results.

It is deliberately independent from the FastAPI app: nothing in ``app/``
imports it and it imports nothing from ``app/``.

Run it from the repository root:

    python -m tools.shared_test_runner --help
"""

__version__ = "1.0.0"
