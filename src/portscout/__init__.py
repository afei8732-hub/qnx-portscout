"""PortScout — QNX 8.0 port-readiness analyzer and QNX build-file generator.

The package is intentionally dependency-light: PyYAML for the rule database, the
standard library for everything else (scanner, scoring, reporters, HTML report).
"""

from __future__ import annotations

__version__ = "1.0.0"
__all__ = ["__version__"]

#: Version of the rule database schema understood by this release.
RULES_SCHEMA_VERSION = 1

#: Version of the machine-readable scan report.
REPORT_SCHEMA_VERSION = 1
