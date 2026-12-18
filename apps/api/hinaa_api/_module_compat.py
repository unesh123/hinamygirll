"""Compatibility wiring for physically moved implementations and legacy patch paths."""

from __future__ import annotations

import importlib
import builtins
import sys
from types import FunctionType


class ModuleNamespace:
    """Resolve the original module's live bindings without creating an import cycle."""

    __slots__ = ("module_name",)

    def __init__(self, module_name: str):
        self.module_name = module_name

    def __getattr__(self, name: str):
        module = sys.modules.get(self.module_name)
        if module is None:
            module = importlib.import_module(self.module_name)
        namespace = vars(module)
        if name in namespace:
            return namespace[name]
        if name in vars(builtins):
            return vars(builtins)[name]
        raise NameError(f"name '{name}' is not defined")


def preserve_methods(owner: type, bases: tuple[type, ...]) -> None:
    """Keep public method metadata at the original class/module after a pure move."""
    for base in bases:
        for name, value in vars(base).items():
            functions = (
                (value.fget, value.fset, value.fdel)
                if isinstance(value, property)
                else (value.__func__,)
                if isinstance(value, (classmethod, staticmethod))
                else (value,)
            )
            for function in functions:
                if isinstance(function, FunctionType):
                    function.__module__ = owner.__module__
                    function.__qualname__ = owner.__qualname__ + "." + name
