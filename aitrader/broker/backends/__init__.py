"""Broker backends. A backend is a module exposing `Backend(cfg, state_dir,
emit)`; broker.toml's [broker] backend names the module. The contract a backend
implements is in docs/broker.md."""

import importlib

BACKENDS = {"ibkr": "aitrader.broker.backends.ibkr",
            "tradestation": "aitrader.broker.backends.tradestation",
            "ironbeam": "aitrader.broker.backends.ironbeam",
            "alpaca": "aitrader.broker.backends.alpaca"}


class MissingExtra(RuntimeError):
    """The backend broker.toml names is not installed: its extra is missing."""


def load(name, cfg, state_dir, emit):
    """The backend broker.toml names. Each backend's third-party libraries
    come with its extra (pyproject.toml), and only the named backend is
    imported, so a missing extra stops exactly this, saying which."""
    try:
        module = BACKENDS[name]
    except KeyError:
        raise ValueError(f"unknown backend {name!r}; known: {sorted(BACKENDS)}")
    try:
        loaded = importlib.import_module(module)
    except ModuleNotFoundError as exc:
        if (exc.name or "").split(".")[0] == "aitrader":
            raise
        raise MissingExtra(f"backend {name!r} needs {exc.name!r}, which comes with the {name!r} extra: "
                           f"pip install \"aitrader[{name}]\"") from exc
    return loaded.Backend(cfg, state_dir, emit)
