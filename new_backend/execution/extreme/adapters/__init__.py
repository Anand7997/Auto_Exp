"""EXtreme compatibility adapters for existing framework executors."""

from .base import BaseExecutorAdapter
from .cypress import CypressExecutorAdapter
from .native import NativeExecutorAdapter
from .playwright import PlaywrightExecutorAdapter
from .selenium import SeleniumExecutorAdapter

__all__ = [
    "BaseExecutorAdapter",
    "CypressExecutorAdapter",
    "NativeExecutorAdapter",
    "PlaywrightExecutorAdapter",
    "SeleniumExecutorAdapter",
]
