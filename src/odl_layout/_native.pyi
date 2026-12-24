"""Private Taffy binding, built from ``rust/``. Not part of the public API."""

from collections.abc import Callable

from .geometry_engine import Frame, StyledNode

def compute(
    nodes: list[StyledNode],
    width: float,
    height: float,
    measure: Callable[[int, float | None, float | None, float | str, float | str], tuple[float, float]],
    max_measurements: int,
) -> list[Frame] | None:
    """Compute the frame of every node, or return ``None`` after ``max_measurements``.

    ``nodes`` holds the root first and every parent before its children. The GIL is released except during
    ``measure(index, known_width, known_height, available_width, available_height)``, where an available
    space is in pixels or the value of a ``ContentSize``.
    """

def cause_panic() -> None:
    """Panic on purpose, to test that a panic arrives as an exception and does not end the process."""

def place_in_columns(
    width: float, columns: int, gap: float, heights: list[float], *, masonry: bool = False
) -> list[tuple[float, float, float, float]]:
    """Place items of the given heights in equal columns and return ``(x, y, width, height)`` for each.

    Items share rows in a Grid, or stack into the shortest column in Masonry. This proves that both are
    compiled in, until ``compute`` supports them.
    """
