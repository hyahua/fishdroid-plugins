"""Use the same modules as the host entry point, even when older releases remain on disk."""
import ast
import importlib


def load_core(root):
    tree = ast.parse((root / "app/main.py").read_text("utf8"))
    version = next(ast.literal_eval(n.value) for n in tree.body if isinstance(n, ast.Assign)
                   and any(isinstance(t, ast.Name) and t.id == "VERSION" for t in n.targets))
    names = {alias.name: n.module for n in tree.body if isinstance(n, ast.ImportFrom) and n.level == 1
             for alias in n.names}
    def module(symbol):
        return importlib.import_module("app." + names[symbol])
    return version, module
