//! Runs Taffy for a styled tree. The Python module `odl_layout.geometry_engine` describes the types.

use std::any::Any;
use std::panic::{AssertUnwindSafe, catch_unwind, resume_unwind};

use pyo3::exceptions::PyRuntimeError;
use pyo3::prelude::*;
use pyo3::types::PyString;
use taffy::prelude::*;
use taffy::{AlignContent, LayoutInput, LayoutOutput, RunMode, compute_leaf_layout};

/// A size in pixels, or a share of the parent where 1.0 is all of it.
#[derive(FromPyObject)]
struct Length {
    value: f32,
    is_share: bool,
}

/// Columns or rows of a grid: a number of equal ones, or the share of each.
#[derive(FromPyObject)]
enum Tracks {
    Count(u16),
    Shares(Vec<f32>),
}

/// One node with its resolved style. `None` stands for automatic sizes and for inherited alignment.
#[derive(FromPyObject)]
pub struct StyledNode {
    parent: Option<usize>,
    is_measured: bool,
    display: String,
    is_column: bool,
    wrap: bool,
    justify: String,
    align: String,
    align_self: Option<String>,
    row_gap: f32,
    column_gap: f32,
    /// Top, right, bottom, left.
    padding: (f32, f32, f32, f32),
    columns: Option<Tracks>,
    rows: Option<Tracks>,
    size: (Option<Length>, Option<Length>),
    min_size: (Option<Length>, Option<Length>),
    max_size: (Option<Length>, Option<Length>),
    aspect_ratio: Option<f32>,
    grow: f32,
    shrink: f32,
    column_span: u16,
    row_span: u16,
}

/// Unrounded edges from the origin of the root (left, top, right, bottom) and the content size of a leaf.
pub type Frame = ((f64, f64, f64, f64), (f32, f32));

/// Why the layout stopped before it was complete.
enum Abort {
    Callback(PyErr),
    TooManyMeasurements,
    Failure(String),
}

/// Compute the frame of every node, or return `None` after `max_measurements`.
///
/// `nodes` holds the root first and every parent before its children. The GIL is released except during
/// `measure(index, known_width, known_height, available_width, available_height)`.
pub fn compute(
    py: Python<'_>,
    nodes: Vec<StyledNode>,
    width: f32,
    height: f32,
    measure: Py<PyAny>,
    max_measurements: usize,
) -> PyResult<Option<Vec<Frame>>> {
    let task = Task {
        nodes,
        available: Size {
            width: length(width),
            height: length(height),
        },
        measure,
        max_measurements,
    };

    match py.detach(|| run_guarded(|| task.run())) {
        Ok(frames) => Ok(Some(frames)),
        Err(Abort::TooManyMeasurements) => Ok(None),
        Err(Abort::Callback(error)) => Err(error),
        Err(Abort::Failure(message)) => Err(PyRuntimeError::new_err(format!(
            "The layout engine failed: {message}"
        ))),
    }
}

/// Stop the layout from inside Taffy, which has no other way to leave early.
fn abort(reason: Abort) -> ! {
    resume_unwind(Box::new(reason))
}

/// Run `layout` and catch both `abort` and a panic, so that neither reaches Python as a crash.
fn run_guarded<T>(layout: impl FnOnce() -> Result<T, String>) -> Result<T, Abort> {
    match catch_unwind(AssertUnwindSafe(layout)) {
        Ok(result) => result.map_err(Abort::Failure),
        Err(payload) => Err(match payload.downcast::<Abort>() {
            Ok(reason) => *reason,
            Err(panic) => Abort::Failure(panic_message(&*panic).to_owned()),
        }),
    }
}

struct Task {
    nodes: Vec<StyledNode>,
    available: Size<AvailableSpace>,
    measure: Py<PyAny>,
    max_measurements: usize,
}

impl Task {
    fn run(&self) -> Result<Vec<Frame>, String> {
        let failed = |error: taffy::TaffyError| error.to_string();
        let mut tree: TaffyTree<usize> = TaffyTree::with_capacity(self.nodes.len());
        // Python rounds the absolute edges, so that shared edges stay shared.
        tree.disable_rounding();

        let mut ids = Vec::with_capacity(self.nodes.len());
        let mut children = vec![Vec::new(); self.nodes.len()];
        for (index, node) in self.nodes.iter().enumerate() {
            let id = tree
                .new_leaf_with_context(taffy_style(node)?, index)
                .map_err(failed)?;
            ids.push(id);
            match node.parent {
                Some(parent) if parent < index => children[parent].push(id),
                None if index == 0 => {}
                _ => {
                    return Err(
                        "The root must come first and every parent before its children".into(),
                    );
                }
            }
        }
        for (id, children) in ids.iter().zip(&children) {
            tree.set_children(*id, children).map_err(failed)?;
        }
        let root = *ids.first().ok_or("The tree is empty")?;

        let mut contents = vec![(0.0, 0.0); ids.len()];
        let mut measurements = 0;
        tree.compute_layout_with_measure(
            root,
            self.available,
            |input: LayoutInput, _, context, style| -> LayoutOutput {
                measurements += 1;
                if measurements > self.max_measurements {
                    abort(Abort::TooManyMeasurements);
                }
                let index = context.map_or(0, |index| *index);
                compute_leaf_layout(
                    input,
                    style,
                    |_, _| 0.0,
                    |known, available| {
                        if !self.nodes[index].is_measured {
                            return Size::ZERO;
                        }
                        let content = call_measure(&self.measure, index, known, available)
                            .unwrap_or_else(|error| abort(Abort::Callback(error)));
                        if input.run_mode == RunMode::PerformLayout {
                            contents[index] = (content.width, content.height);
                        }
                        content
                    },
                )
            },
        )
        .map_err(failed)?;

        let mut frames: Vec<Frame> = Vec::with_capacity(ids.len());
        for (index, id) in ids.iter().enumerate() {
            let layout = tree.unrounded_layout(*id);
            let (parent_left, parent_top) = match self.nodes[index].parent {
                Some(parent) => (frames[parent].0.0, frames[parent].0.1),
                None => (0.0, 0.0),
            };
            let left = parent_left + f64::from(layout.location.x);
            let top = parent_top + f64::from(layout.location.y);
            let right = left + f64::from(layout.size.width);
            let bottom = top + f64::from(layout.size.height);
            frames.push(((left, top, right, bottom), contents[index]));
        }
        Ok(frames)
    }
}

fn call_measure(
    measure: &Py<PyAny>,
    index: usize,
    known: Size<Option<f32>>,
    available: Size<AvailableSpace>,
) -> PyResult<Size<f32>> {
    Python::attach(|py| {
        let arguments = (
            index,
            known.width,
            known.height,
            available_space(py, available.width)?,
            available_space(py, available.height)?,
        );
        let (width, height) = measure.call1(py, arguments)?.extract(py)?;
        Ok(Size { width, height })
    })
}

/// Pixels, or the value of the matching `ContentSize`.
fn available_space(py: Python<'_>, space: AvailableSpace) -> PyResult<Bound<'_, PyAny>> {
    Ok(match space {
        // Padding wider than its box leaves less than nothing.
        AvailableSpace::Definite(pixels) => pixels.max(0.0).into_pyobject(py)?.into_any(),
        AvailableSpace::MinContent => PyString::new(py, "min-content").into_any(),
        AvailableSpace::MaxContent => PyString::new(py, "max-content").into_any(),
    })
}

fn taffy_style(node: &StyledNode) -> Result<Style, String> {
    let (top, right, bottom, left) = node.padding;
    let style = Style {
        flex_direction: if node.is_column {
            FlexDirection::Column
        } else {
            FlexDirection::Row
        },
        flex_wrap: if node.wrap {
            FlexWrap::Wrap
        } else {
            FlexWrap::NoWrap
        },
        gap: Size {
            width: length(node.column_gap),
            height: length(node.row_gap),
        },
        padding: Rect {
            left: length(left),
            right: length(right),
            top: length(top),
            bottom: length(bottom),
        },
        size: dimensions(&node.size),
        min_size: dimensions(&node.min_size),
        max_size: dimensions(&node.max_size),
        aspect_ratio: node.aspect_ratio,
        align_self: node.align_self.as_deref().map(alignment).transpose()?,
        flex_grow: node.grow,
        flex_shrink: node.shrink,
        grid_column: span(node.column_span),
        grid_row: span(node.row_span),
        ..Default::default()
    };
    Ok(match node.display.as_str() {
        "flex" => Style {
            display: Display::Flex,
            justify_content: justify_content(&node.justify)?,
            align_items: alignment(&node.align)?,
            ..style
        },
        "grid" => Style {
            display: Display::Grid,
            grid_template_columns: tracks(node.columns.as_ref()),
            grid_template_rows: tracks(node.rows.as_ref()),
            ..style
        },
        "masonry" => Style {
            display: Display::GridLanes,
            grid_template_columns: tracks(node.columns.as_ref()),
            fit_tolerance: FitTolerance::length(0.0),
            ..style
        },
        display => return Err(format!("Unknown display: {display}")),
    })
}

/// Tracks that keep their share whatever their content.
fn tracks(tracks: Option<&Tracks>) -> Vec<GridTemplateComponent<String>> {
    match tracks {
        None => Vec::new(),
        Some(Tracks::Count(count)) => vec![repeat(*count, vec![flex(1.0)])],
        Some(Tracks::Shares(shares)) => shares.iter().map(|&share| flex(share)).collect(),
    }
}

fn dimensions<T: FromLength + FromPercent + TaffyAuto>(
    (width, height): &(Option<Length>, Option<Length>),
) -> Size<T> {
    let dimension = |size: &Option<Length>| match size {
        None => auto(),
        Some(size) if size.is_share => percent(size.value),
        Some(size) => length(size.value),
    };
    Size {
        width: dimension(width),
        height: dimension(height),
    }
}

fn justify_content(word: &str) -> Result<AlignContent, String> {
    match word {
        "start" => Ok(AlignContent::START),
        "center" => Ok(AlignContent::CENTER),
        "end" => Ok(AlignContent::END),
        "space-between" => Ok(AlignContent::SPACE_BETWEEN),
        _ => Err(format!("Unknown justify: {word}")),
    }
}

fn alignment(word: &str) -> Result<AlignItems, String> {
    match word {
        "start" => Ok(AlignItems::START),
        "center" => Ok(AlignItems::CENTER),
        "end" => Ok(AlignItems::END),
        "stretch" => Ok(AlignItems::STRETCH),
        _ => Err(format!("Unknown alignment: {word}")),
    }
}

fn panic_message(panic: &(dyn Any + Send)) -> &str {
    if let Some(message) = panic.downcast_ref::<&str>() {
        message
    } else if let Some(message) = panic.downcast_ref::<String>() {
        message
    } else {
        "unknown error"
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_panic_becomes_a_failure() {
        let result = run_guarded::<()>(|| panic!("broken at {}", 7));

        assert!(matches!(result, Err(Abort::Failure(message)) if message == "broken at 7"));
    }

    #[test]
    fn an_abort_keeps_its_reason() {
        let result = run_guarded::<()>(|| abort(Abort::TooManyMeasurements));

        assert!(matches!(result, Err(Abort::TooManyMeasurements)));
    }
}
