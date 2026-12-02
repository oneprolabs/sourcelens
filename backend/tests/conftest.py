"""Pytest configuration for core integration tests."""

import os

import django

os.environ.setdefault("DJANGO_DEBUG", "true")
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "core.settings")


def pytest_configure():
    """Initialize the project Django registry before test collection."""

    django.setup()
