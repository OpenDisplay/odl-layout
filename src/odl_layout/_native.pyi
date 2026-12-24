"""Private Taffy binding, built from ``rust/``. Not part of the public API."""

def place_in_columns(
    width: float, columns: int, gap: float, heights: list[float], *, masonry: bool = False
) -> list[tuple[float, float, float, float]]:
    """Place items of the given heights in equal columns and return ``(x, y, width, height)`` for each.

    Items share rows in a Grid, or stack into the shortest column in Masonry.
    """
