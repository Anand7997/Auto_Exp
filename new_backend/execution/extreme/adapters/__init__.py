"""EXtreme compatibility adapters for existing framework executors."""

from .base import BaseExecutorAdapter
from .cypress import CypressExecutorAdapter
from .playwright import PlaywrightExecutorAdapter
from .selenium import SeleniumExecutorAdapter

__all__ = [
    "BaseExecutorAdapter",
    "CypressExecutorAdapter",
    "PlaywrightExecutorAdapter",
    "SeleniumExecutorAdapter",
]
