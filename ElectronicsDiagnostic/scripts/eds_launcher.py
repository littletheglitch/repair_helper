"""PyInstaller entry point for the Electronics Diagnostic Suite.

A thin launcher so the frozen executable boots the TUI exactly as
``python -m eda`` does from source. The real work is in
:mod:`eda.cli:main`; this module just makes PyInstaller's import tracing
see the whole ``eda`` package up front (so nothing is missed by static
analysis of lazy imports) and then calls ``main()``.
"""
from __future__ import annotations

import sys


def main() -> int:
    # Force the package to import its submodules so PyInstaller's
    # static analysis does not drop tools reached only through dispatch.
    import eda.cli  # noqa: F401
    import eda.tui  # noqa: F401
    import eda.tools.canifol  # noqa: F401
    import eda.tools.ltspice  # noqa: F401
    import eda.tools.qucs_s  # noqa: F401
    import eda.tools.trace  # noqa: F401
    import eda.tools.bvsense  # noqa: F401
    import eda.tools.deadboard  # noqa: F401
    import eda.tools.chiphippo  # noqa: F401
    import eda.tools.faultfinder  # noqa: F401
    import eda.tools.repair_scenario  # noqa: F401
    import eda.edaff.library  # noqa: F401
    import eda.edaff.sim  # noqa: F401
    import eda.edaff.pcb  # noqa: F401
    import eda.knowledge_base  # noqa: F401
    return eda.cli.main()


if __name__ == "__main__":
    sys.exit(main())
