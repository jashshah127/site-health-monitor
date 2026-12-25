"""Shared fixtures: the simulated fleet is built once per test session."""

import pytest

from shm.pipeline import analyze, build_fleet


@pytest.fixture(scope="session")
def fleet():
    return build_fleet()


@pytest.fixture(scope="session")
def analysis(fleet):
    return analyze(fleet)
