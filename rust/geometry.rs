//! Runs Taffy for a styled tree. The Python module `odl_layout.geometry_engine` describes the types.

use std::any::Any;
use std::cell::Cell;
use std::panic::{AssertUnwindSafe, catch_unwind, resume_unwind};

use pyo3::exceptions::PyRuntimeError;
use pyo3::prelude::*;
use pyo3::types::PyString;
use taffy::prelude::*;
use taffy::{AlignContent, RunMode};

use crate::tree::Tree;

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

impl Tracks {
    fn count(&self) -> usize {
        match self {
            Tracks::Count(count) => usize::from(*count),
            Tracks::Shares(shares) => shares.len(),
        }
    }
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

/// Columns and rows of a grid that take as long as one child, and the same for its cells. A column in
/// masonry takes as long as a child by itself, at least with the slow memory allocator of musl.
const TRACKS_PER_WORK: usize = 8;
const CELLS_PER_WORK: usize = 256;

/// Work of one call of `measure`, in children that a box lays out. Both take about a microsecond.
const WORK_OF_MEASUREMENT: usize = 5;

/// What `measure` returns: the size of the content and how far its drawing reaches.
type Content = ((f32, f32), (f32, f32));

/// Unrounded left, top, right and bottom from the origin of the root.
type Edges = (f64, f64, f64, f64);

/// Edges of a node, how far a leaf draws, and the edges of the cell that a grid or masonry gave the node.
pub type Frame = (Edges, (f32, f32), Option<Edges>);

/// Why the layout stopped before it was complete.
enum Abort {
    Callback(PyErr),
    TooMuchWork,
    Failure(String),
}

/// Compute the frame of every node, or return `None` after `max_work`.
///
/// `nodes` holds the root first and every parent before its children. The GIL is released except during
/// `measure(index, known_width, known_height, available_width, available_height)`.
pub fn compute(
    py: Python<'_>,
    nodes: Vec<StyledNode>,
    width: f32,
    height: f32,
    measure: Py<PyAny>,
    max_work: usize,
) -> PyResult<Option<Vec<Frame>>> {
    let task = Task {
        nodes,
        width,
        height,
        measure,
        max_work,
    };

    match py.detach(|| run_guarded(|| task.run())) {
        Ok(frames) => Ok(Some(frames)),
        Err(Abort::TooMuchWork) => Ok(None),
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
    width: f32,
    height: f32,
    measure: Py<PyAny>,
    max_work: usize,
}

impl Task {
    fn run(&self) -> Result<Vec<Frame>, String> {
        let mut drawn = vec![(0.0, 0.0); self.nodes.len()];
        let work = Cell::new(0);
        let spend = |amount: usize| {
            work.set(work.get() + amount);
            if work.get() > self.max_work {
                abort(Abort::TooMuchWork);
            }
        };
        let mut measure = |index: usize, run_mode, known, available| {
            if !self.nodes[index].is_measured {
                return Size::ZERO;
            }
            spend(WORK_OF_MEASUREMENT);
            let ((width, height), reach) = call_measure(&self.measure, index, known, available)
                .unwrap_or_else(|error| abort(Abort::Callback(error)));
            if run_mode == RunMode::PerformLayout {
                drawn[index] = reach;
            }
            Size { width, height }
        };
        let work_of_boxes = self.work_of_boxes();
        let mut count_work = |index: usize| spend(work_of_boxes[index]);
        let mut tree = Tree::new(self.nodes.len(), &mut measure, &mut count_work);
        for (index, node) in self.nodes.iter().enumerate() {
            if node.parent.map_or(index != 0, |parent| parent >= index) {
                return Err("The root must come first and every parent before its children".into());
            }
            tree.add(taffy_style(node)?, node.parent);
        }

        let mut edges: Vec<Edges> = Vec::with_capacity(self.nodes.len());
        let mut cells = Vec::with_capacity(self.nodes.len());
        for (node, (layout, cell)) in self.nodes.iter().zip(tree.compute(self.width, self.height)) {
            let (parent_left, parent_top) = node
                .parent
                .map_or((0.0, 0.0), |parent| (edges[parent].0, edges[parent].1));
            let left = parent_left + f64::from(layout.location.x);
            let top = parent_top + f64::from(layout.location.y);
            let right = left + f64::from(layout.size.width);
            let bottom = top + f64::from(layout.size.height);
            edges.push((left, top, right, bottom));
            cells.push(cell.map(|cell| {
                let (start, end) = cell.rows.map_or((top, bottom), |rows| {
                    (
                        parent_top + f64::from(rows.start),
                        parent_top + f64::from(rows.end),
                    )
                });
                (
                    parent_left + f64::from(cell.columns.start),
                    start,
                    parent_left + f64::from(cell.columns.end),
                    end,
                )
            }));
        }
        drop(tree);
        let frames = edges.into_iter().zip(drawn).zip(cells);
        Ok(frames
            .map(|((edges, drawn), cell)| (edges, drawn, cell))
            .collect())
    }

    /// Work of laying out each box once: its children, and the tracks and cells of a grid.
    fn work_of_boxes(&self) -> Vec<usize> {
        let mut rows = vec![0; self.nodes.len()];
        let mut children = vec![0; self.nodes.len()];
        for node in &self.nodes {
            if let Some(parent) = node.parent {
                rows[parent] += usize::from(node.row_span);
                children[parent] += 1;
            }
        }
        let work = |(index, node): (usize, &StyledNode)| {
            let columns = node.columns.as_ref().map_or(0, Tracks::count);
            let work_of_tracks = match node.display.as_str() {
                "grid" => {
                    let rows = rows[index].max(node.rows.as_ref().map_or(0, Tracks::count));
                    (columns + rows) / TRACKS_PER_WORK + columns * rows / CELLS_PER_WORK
                }
                // Every child looks for the shortest of all columns.
                "masonry" => columns + columns * children[index] / CELLS_PER_WORK,
                _ => 0,
            };
            1 + children[index] + work_of_tracks
        };
        self.nodes.iter().enumerate().map(work).collect()
    }
}

fn call_measure(
    measure: &Py<PyAny>,
    index: usize,
    known: Size<Option<f32>>,
    available: Size<AvailableSpace>,
) -> PyResult<Content> {
    Python::attach(|py| {
        let arguments = (
            index,
            // Padding wider than its box leaves less than nothing.
            known.width.map(|width| width.max(0.0)),
            known.height.map(|height| height.max(0.0)),
            available_space(py, available.width)?,
            available_space(py, available.height)?,
        );
        measure.call1(py, arguments)?.extract(py)
    })
}

/// Pixels, or the value of the matching `ContentSize`.
fn available_space(py: Python<'_>, space: AvailableSpace) -> PyResult<Bound<'_, PyAny>> {
    Ok(match space {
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
        let result = run_guarded::<()>(|| abort(Abort::TooMuchWork));

        assert!(matches!(result, Err(Abort::TooMuchWork)));
    }
}
