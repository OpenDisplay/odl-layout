//! Private Taffy binding for `odl_layout`. Nothing here is public API.

mod geometry;

use pyo3::exceptions::PyRuntimeError;
use pyo3::prelude::*;
use taffy::prelude::*;

/// Position and size: `(x, y, width, height)`.
type Rectangle = (f32, f32, f32, f32);

/// Proves that Grid and Masonry are compiled in, until `compute` supports them.
///
/// Place items of the given heights in equal columns and return their rectangles.
///
/// Items share rows in a Grid, or stack into the shortest column in Masonry.
fn rectangles_in_columns(
    width: f32,
    columns: usize,
    gap: f32,
    heights: &[f32],
    display: Display,
) -> Result<Vec<Rectangle>, taffy::TaffyError> {
    let mut tree: TaffyTree<()> = TaffyTree::new();
    let items = heights
        .iter()
        .map(|&height| {
            tree.new_leaf(Style {
                size: Size {
                    width: auto(),
                    height: length(height),
                },
                ..Default::default()
            })
        })
        .collect::<Result<Vec<_>, _>>()?;
    let root = tree.new_with_children(
        Style {
            display,
            size: Size {
                width: length(width),
                height: auto(),
            },
            grid_template_columns: vec![fr(1.0); columns],
            gap: length(gap),
            ..Default::default()
        },
        &items,
    )?;
    tree.compute_layout(root, Size::MAX_CONTENT)?;

    items
        .into_iter()
        .map(|item| {
            let layout = tree.layout(item)?;
            Ok((
                layout.location.x,
                layout.location.y,
                layout.size.width,
                layout.size.height,
            ))
        })
        .collect()
}

#[pymodule]
mod _native {
    use super::*;

    /// Panic on purpose, so that every wheel can prove that Python gets an exception for it.
    #[pyfunction]
    fn cause_panic() {
        panic!("caused on purpose");
    }

    #[pyfunction]
    fn compute(
        py: Python<'_>,
        nodes: Vec<geometry::StyledNode>,
        width: f32,
        height: f32,
        measure: Py<PyAny>,
        max_measurements: usize,
    ) -> PyResult<Option<Vec<geometry::Frame>>> {
        geometry::compute(py, nodes, width, height, measure, max_measurements)
    }

    #[pyfunction]
    #[pyo3(signature = (width, columns, gap, heights, *, masonry = false))]
    fn place_in_columns(
        width: f32,
        columns: usize,
        gap: f32,
        heights: Vec<f32>,
        masonry: bool,
    ) -> PyResult<Vec<Rectangle>> {
        let display = if masonry {
            Display::GridLanes
        } else {
            Display::Grid
        };
        rectangles_in_columns(width, columns, gap, &heights, display)
            .map_err(|error| PyRuntimeError::new_err(error.to_string()))
    }
}
