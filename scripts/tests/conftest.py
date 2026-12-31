"""Make the build scripts importable by name, as they are when run from scripts/."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

if TYPE_CHECKING:
    from collections.abc import Iterator

    from install_test_helpers import FastInstall, MarketplaceCache

SCRIPTS = str(Path(__file__).resolve().parents[1])
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)


@pytest.fixture(scope="session")
def marketplace_cache(
    tmp_path_factory: pytest.TempPathFactory,
) -> Iterator[MarketplaceCache]:
    from install_test_helpers import MarketplaceCache

    cache = MarketplaceCache(tmp_path_factory.mktemp("marketplaces"))
    yield cache
    cache.verify_unmodified()


@pytest.fixture
def run_fast_install(marketplace_cache: MarketplaceCache) -> FastInstall:
    from install_test_helpers import make_fast_install

    return make_fast_install(marketplace_cache)
