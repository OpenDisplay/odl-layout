"""Private Taffy binding, built from ``rust/``. Not part of the public API."""

from collections.abc import Callable

from .geometry_engine import Content, StyledNode

_Edges = tuple[float, float, float, float]

def compute(
    nodes: list[StyledNode],
    width: float,
    height: float,
    measure: Callable[[int, float | None, float | None, float | str, float | str], Content],
    max_work: int,
) -> list[tuple[_Edges, tuple[float, float], _Edges | None]] | None:
    """Compute the frame of every node, or return ``None`` after ``max_work``.

    The parts of a frame are those of ``geometry_engine.Frame``. ``nodes`` holds the root first and every parent before its children. The GIL is released except during
    ``measure(index, known_width, known_height, available_width, available_height)``, where an available
    space is in pixels or the value of a ``ContentSize``.
    """

def cause_panic() -> None:
    """Panic on purpose, to test that a panic arrives as an exception and does not end the process."""
