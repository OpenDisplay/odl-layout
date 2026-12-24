//! The tree that Taffy lays out. It counts the work and corrects how Taffy sizes some flex boxes.

use taffy::prelude::*;
use taffy::{
    Cache, CacheTree, DetailedGridInfo, DetailedGridLanesInfo, DetailedGridTracksInfo, Layout,
    LayoutFlexboxContainer, LayoutGridContainer, LayoutInput, LayoutOutput, LayoutPartialTree,
    MaybeMath, MaybeResolve, RequestedAxis, ResolveOrZero, RunMode, SizingMode,
    TraversePartialTree, compute_cached_layout, compute_flexbox_layout, compute_grid_lanes_layout,
    compute_grid_layout, compute_leaf_layout,
};

/// Size of the content of a leaf, without its padding.
pub type MeasureContent<'a> =
    dyn FnMut(usize, RunMode, Size<Option<f32>>, Size<AvailableSpace>) -> Size<f32> + 'a;

struct Node {
    style: Style,
    children: Vec<NodeId>,
    /// Children with a height, or a limit of it, that is a share of the height of this node.
    children_with_share: Vec<NodeId>,
    /// Children of a flex box with an aspect ratio.
    children_with_ratio: Vec<NodeId>,
    aspect_ratio: Option<f32>,
    /// Direction of its parent, if that is a flex box.
    direction: Option<FlexDirection>,
    cache: Cache,
    layout: Layout,
    /// Cell in a grid or column in masonry, relative to its parent.
    cell: Option<Cell>,
}

#[derive(Clone, Copy)]
pub struct Cell {
    pub columns: Line<f32>,
    /// Masonry has no rows.
    pub rows: Option<Line<f32>>,
}

/// Height, smallest height and largest height.
#[derive(Clone, Copy)]
struct Heights(Dimension, LengthPercentageAuto, LengthPercentageAuto);

impl Heights {
    fn uses_share(self) -> bool {
        let Self(height, smallest, largest) = self;
        height.into_raw().uses_percentage()
            || smallest.into_raw().uses_percentage()
            || largest.into_raw().uses_percentage()
    }

    fn without_shares_in_limits(self) -> Self {
        let limit = |limit: LengthPercentageAuto| {
            if limit.into_raw().uses_percentage() {
                auto()
            } else {
                limit
            }
        };
        let Self(height, smallest, largest) = self;
        Self(height, limit(smallest), limit(largest))
    }

    fn without_shares(self) -> Self {
        let mut heights = self.without_shares_in_limits();
        if heights.0.into_raw().uses_percentage() {
            heights.0 = auto();
        }
        heights
    }
}

fn heights(style: &Style) -> Heights {
    Heights(
        style.size.height,
        style.min_size.height,
        style.max_size.height,
    )
}

fn set_heights(style: &mut Style, heights: Heights) {
    (
        style.size.height,
        style.min_size.height,
        style.max_size.height,
    ) = (heights.0, heights.1, heights.2);
}

/// Apply each limit to the other side too, except those of a side that keeps the size it is set to.
fn transferred(
    limit: Size<Option<f32>>,
    ratio: f32,
    stricter: fn(f32, f32) -> f32,
    keeps: Size<bool>,
) -> Size<LengthPercentageAuto> {
    let both = |own: Option<f32>, other: Option<f32>| match (own, other) {
        (Some(own), Some(other)) => Some(stricter(own, other)),
        _ => own.or(other),
    };
    let from_height = limit
        .height
        .filter(|_| !keeps.height)
        .map(|height| height * ratio);
    let from_width = limit
        .width
        .filter(|_| !keeps.width)
        .map(|width| width / ratio);
    Size {
        width: both(limit.width, from_height).map_or(auto(), length),
        height: both(limit.height, from_width).map_or(auto(), length),
    }
}

/// Space from one line of a grid to another. Taffy counts the lines from one.
fn between(tracks: &DetailedGridTracksInfo<String>, start: u16, end: u16) -> Line<f32> {
    Line {
        start: tracks.positions[usize::from(start) - 1].start,
        end: tracks.positions[usize::from(end) - 2].end,
    }
}

/// Nodes by index, with the root first.
pub struct Tree<'a> {
    nodes: Vec<Node>,
    measure: &'a mut MeasureContent<'a>,
    /// Called with the index of a node, every time it is laid out.
    count_work: &'a mut dyn FnMut(usize),
}

impl<'a> Tree<'a> {
    pub fn new(
        capacity: usize,
        measure: &'a mut MeasureContent<'a>,
        count_work: &'a mut dyn FnMut(usize),
    ) -> Self {
        Self {
            nodes: Vec::with_capacity(capacity),
            measure,
            count_work,
        }
    }

    /// Add a node after its parent. Only the root has none.
    pub fn add(&mut self, style: Style, parent: Option<usize>) {
        let id = NodeId::from(self.nodes.len());
        let has_share = heights(&style).uses_share();
        let direction = parent
            .map(|parent| &self.nodes[parent].style)
            .filter(|parent| parent.display == Display::Flex)
            .map(|parent| parent.flex_direction);
        let aspect_ratio = style.aspect_ratio;
        let has_ratio = direction.is_some() && aspect_ratio.is_some();
        self.nodes.push(Node {
            style,
            children: Vec::new(),
            children_with_share: Vec::new(),
            children_with_ratio: Vec::new(),
            aspect_ratio,
            direction,
            cache: Cache::new(),
            layout: Layout::new(),
            cell: None,
        });
        if let Some(parent) = parent {
            self.nodes[parent].children.push(id);
            if has_share {
                self.nodes[parent].children_with_share.push(id);
            }
            if has_ratio {
                self.nodes[parent].children_with_ratio.push(id);
            }
        }
    }

    /// Place every node in the given space, and return its cell if it has one.
    ///
    /// The positions are relative to the parent and not rounded.
    pub fn compute(
        &mut self,
        width: f32,
        height: f32,
    ) -> impl Iterator<Item = (&Layout, Option<Cell>)> {
        let root = NodeId::from(0usize);
        let output = self.compute_child_layout(
            root,
            LayoutInput {
                run_mode: RunMode::PerformLayout,
                sizing_mode: SizingMode::InherentSize,
                axis: RequestedAxis::Both,
                known_dimensions: Size::NONE,
                known_dimensions_are_definite: Size {
                    width: true,
                    height: true,
                },
                parent_size: Size {
                    width: Some(width),
                    height: Some(height),
                },
                available_space: Size {
                    width: length(width),
                    height: length(height),
                },
                vertical_margins_are_collapsible: Line::FALSE,
            },
        );
        self.node_mut(root).layout.size = output.size;
        self.nodes.iter().map(|node| (&node.layout, node.cell))
    }

    fn node(&self, id: NodeId) -> &Node {
        &self.nodes[usize::from(id)]
    }

    fn node_mut(&mut self, id: NodeId) -> &mut Node {
        &mut self.nodes[usize::from(id)]
    }

    fn compute_leaf(&mut self, id: NodeId, input: LayoutInput) -> LayoutOutput {
        let index = usize::from(id);
        (self.count_work)(index);
        let (style, measure) = (&self.nodes[index].style, &mut self.measure);
        compute_leaf_layout(
            input,
            style,
            |_, _| 0.0,
            |known, available| measure(index, input.run_mode, known, available),
        )
    }

    fn compute_box(&mut self, id: NodeId, mut input: LayoutInput) -> LayoutOutput {
        (self.count_work)(usize::from(id));
        if let Some(width) = self.fitted_width(id, &input) {
            input.known_dimensions.width = Some(width);
        }
        let style = &self.node(id).style;
        let display = style.display;
        let is_flex_row = display == Display::Flex && style.flex_direction == FlexDirection::Row;
        // Boxes that place children below each other are as high as those need, whatever the space.
        if !is_flex_row && input.known_dimensions.height.is_none() {
            input.available_space.height = AvailableSpace::MaxContent;
        }

        // For the content size Taffy ignores the limits of a leaf, but not those of a box. A box that
        // grows would then start at its smallest size. The parent applies the limits afterwards.
        let limits = self.limits(id);
        if input.run_mode == RunMode::ComputeSize && input.sizing_mode == SizingMode::ContentSize {
            let style = &mut self.node_mut(id).style;
            match input.axis {
                RequestedAxis::Horizontal => {
                    (style.min_size.width, style.max_size.width) = (auto(), auto());
                }
                RequestedAxis::Vertical => {
                    (style.min_size.height, style.max_size.height) = (auto(), auto());
                }
                RequestedAxis::Both => {}
            }
        }
        // A share of a height that follows from the content is automatic, also once that height is known.
        // In a grid it is a share of the cells instead.
        let is_definite = input.known_dimensions_are_definite.height;
        let is_known = self.inner_size(id, &input).height.is_some();
        let shares = if display == Display::Grid || (is_definite && is_known) {
            Vec::new()
        } else if is_definite {
            // Taffy lets the heights themselves follow the content, but not their limits.
            self.replace_heights(id, Heights::without_shares_in_limits)
        } else {
            self.replace_heights(id, Heights::without_shares)
        };

        // A column wraps at the height that its parent gave it, also if that follows from the content.
        if input.known_dimensions.height.is_some()
            && self.node(id).style.flex_wrap == FlexWrap::Wrap
        {
            input.known_dimensions_are_definite.height = true;
        }

        let styles = self.adjust_children_with_ratio(id, &input);
        let output = match display {
            Display::Grid => compute_grid_layout(self, id, input),
            Display::GridLanes => compute_grid_lanes_layout(self, id, input),
            _ => compute_flexbox_layout(self, id, input),
        };

        let style = &mut self.node_mut(id).style;
        (style.min_size, style.max_size) = limits;
        for (child, style) in styles {
            self.node_mut(child).style = style;
        }
        for (child, heights) in shares {
            set_heights(&mut self.node_mut(child).style, heights);
        }
        output
    }

    fn limits(&self, id: NodeId) -> (Size<LengthPercentageAuto>, Size<LengthPercentageAuto>) {
        let style = &self.node(id).style;
        (style.min_size, style.max_size)
    }

    /// Change the heights of the children that use shares, and return what they were.
    fn replace_heights(
        &mut self,
        id: NodeId,
        replace: fn(Heights) -> Heights,
    ) -> Vec<(NodeId, Heights)> {
        let children = self.node(id).children_with_share.clone();
        let remove = |child| {
            let style = &mut self.node_mut(child).style;
            let heights = heights(style);
            set_heights(style, replace(heights));
            (child, heights)
        };
        children.into_iter().map(remove).collect()
    }

    /// Prepare the flex children with an aspect ratio for Taffy, and return their styles as they were.
    ///
    /// Taffy lets `grow` and `shrink` pass a limit that comes from the other side. It also derives the size
    /// across from the one that is set along the direction, before that one grows or shrinks.
    /// `derived_size` does so afterwards.
    fn adjust_children_with_ratio(
        &mut self,
        id: NodeId,
        input: &LayoutInput,
    ) -> Vec<(NodeId, Style)> {
        let children = self.node(id).children_with_ratio.clone();
        if children.is_empty() {
            return Vec::new();
        }
        let space = self.inner_size(id, input);
        let is_row = self.node(id).style.flex_direction == FlexDirection::Row;
        let adjust = |child| {
            let style = &mut self.node_mut(child).style;
            let unchanged = style.clone();
            let Some(ratio) = style.aspect_ratio else {
                return (child, unchanged);
            };
            let size = style.size.maybe_resolve(space, |_, _| 0.0);
            let is_set = size.map(|size| size.is_some());
            style.size = size.map(|size| size.map_or(auto(), length));
            // `grow` and `shrink` do not change a size across that is set, so it needs no limits along.
            let keeps = Size {
                width: !is_row && is_set.width,
                height: is_row && is_set.height,
            };
            let smallest = style.min_size.maybe_resolve(space, |_, _| 0.0);
            let largest = style.max_size.maybe_resolve(space, |_, _| 0.0);
            style.min_size = transferred(smallest, ratio, f32::max, keeps);
            style.max_size = transferred(largest, ratio, f32::min, keeps);
            style.aspect_ratio = style.aspect_ratio.filter(|_| {
                if is_row {
                    !is_set.width
                } else {
                    !is_set.height
                }
            });
            (child, unchanged)
        };
        children.into_iter().map(adjust).collect()
    }

    /// Return the size inside the padding of a box, as far as it is known before its children.
    fn inner_size(&self, id: NodeId, input: &LayoutInput) -> Size<Option<f32>> {
        let style = &self.node(id).style;
        let mut size = input.known_dimensions;
        if input.sizing_mode == SizingMode::InherentSize {
            let calc = |_, _| 0.0;
            let set = style.size.maybe_resolve(input.parent_size, calc);
            let set = set.maybe_apply_aspect_ratio(style.aspect_ratio);
            let smallest = style.min_size.maybe_resolve(input.parent_size, calc);
            let largest = style.max_size.maybe_resolve(input.parent_size, calc);
            size = size.or(set.maybe_clamp(smallest, largest));
        }
        let padding = style
            .padding
            .resolve_or_zero(input.parent_size.width, |_, _| 0.0);
        size.maybe_sub(padding.sum_axes()).maybe_max(Size::ZERO)
    }

    /// Return the width of a box whose width follows its content, limited to the available space.
    ///
    /// Taffy would make it as wide as its content without wrapping, even if that does not fit.
    fn fitted_width(&mut self, id: NodeId, input: &LayoutInput) -> Option<f32> {
        if !input.available_space.width.is_definite() {
            return None;
        }
        let style = &self.node(id).style;
        let parent_width = input.parent_size.width;
        let resolve = |size: Dimension| size.maybe_resolve(parent_width, |_, _| 0.0);
        let has_width =
            input.sizing_mode == SizingMode::InherentSize && resolve(style.size.width).is_some();
        if input.known_dimensions.width.is_some() || has_width {
            return None;
        }
        Some(self.content_width(id, input))
    }

    /// Return the size of a flex child whose aspect ratio Taffy would not keep.
    ///
    /// Taffy asks with the final size along the direction. The other one follows from it unless it is set.
    /// Before that, a child without a size to stretch to is as wide as its content.
    fn derived_size(&mut self, id: NodeId, input: &LayoutInput) -> Option<Size<f32>> {
        let node = self.node(id);
        let (ratio, direction) = (node.aspect_ratio?, node.direction?);
        let is_auto = node.style.size.map(|size| size.is_auto());
        let known = input.known_dimensions;
        let is_row = direction == FlexDirection::Row;
        let from_width = |width: f32| Size {
            width,
            height: width / ratio,
        };
        if is_row && known.width.is_some() {
            return known.width.filter(|_| is_auto.height).map(from_width);
        }
        if !is_row && known.height.is_some() {
            let from_height = |height: f32| Size {
                width: height * ratio,
                height,
            };
            return known.height.filter(|_| is_auto.width).map(from_height);
        }
        let only_width =
            input.run_mode == RunMode::ComputeSize && input.axis == RequestedAxis::Horizontal;
        if known != Size::NONE || !is_auto.width || !is_auto.height || only_width {
            return None;
        }
        Some(from_width(self.content_width(id, input)))
    }

    /// Return the width that the content takes in the available space, within the limits of the node.
    fn content_width(&mut self, id: NodeId, input: &LayoutInput) -> f32 {
        let style = &self.node(id).style;
        let resolve = |size: Dimension| size.maybe_resolve(input.parent_size.width, |_, _| 0.0);
        let (smallest, largest) = (
            resolve(style.min_size.width.into()),
            resolve(style.max_size.width.into()),
        );

        let mut content_width = |space| {
            let measured = LayoutInput {
                run_mode: RunMode::ComputeSize,
                axis: RequestedAxis::Horizontal,
                available_space: Size {
                    width: space,
                    ..input.available_space
                },
                ..*input
            };
            self.compute_child_layout(id, measured).size.width
        };
        let mut width = match input.available_space.width {
            AvailableSpace::MinContent => content_width(AvailableSpace::MinContent),
            AvailableSpace::MaxContent => content_width(AvailableSpace::MaxContent),
            AvailableSpace::Definite(available) => {
                let longest = content_width(AvailableSpace::MaxContent);
                if longest > available {
                    content_width(AvailableSpace::MinContent).max(available)
                } else {
                    longest
                }
            }
        };
        let only_width =
            input.run_mode == RunMode::ComputeSize && input.axis == RequestedAxis::Horizontal;
        if !only_width {
            width = width.min(largest.unwrap_or(f32::INFINITY));
            width = width.max(smallest.unwrap_or(0.0));
        }
        width
    }
}

impl TraversePartialTree for Tree<'_> {
    type ChildIter<'a>
        = std::iter::Copied<std::slice::Iter<'a, NodeId>>
    where
        Self: 'a;

    fn child_ids(&self, id: NodeId) -> Self::ChildIter<'_> {
        self.node(id).children.iter().copied()
    }

    fn child_count(&self, id: NodeId) -> usize {
        self.node(id).children.len()
    }

    fn get_child_id(&self, id: NodeId, index: usize) -> NodeId {
        self.node(id).children[index]
    }
}

impl CacheTree for Tree<'_> {
    fn cache_get(&self, id: NodeId, input: &LayoutInput) -> Option<LayoutOutput> {
        self.node(id).cache.get(input)
    }

    fn cache_store(&mut self, id: NodeId, input: &LayoutInput, output: LayoutOutput) {
        self.node_mut(id).cache.store(input, output);
    }

    fn cache_clear(&mut self, id: NodeId) {
        self.node_mut(id).cache.clear();
    }
}

impl LayoutPartialTree for Tree<'_> {
    type CoreContainerStyle<'a>
        = &'a Style
    where
        Self: 'a;
    type CustomIdent = String;

    fn get_core_container_style(&self, id: NodeId) -> &Style {
        &self.node(id).style
    }

    fn set_unrounded_layout(&mut self, id: NodeId, layout: &Layout) {
        self.node_mut(id).layout = *layout;
    }

    fn compute_child_layout(&mut self, id: NodeId, input: LayoutInput) -> LayoutOutput {
        compute_cached_layout(self, id, input, |tree, id, mut input| {
            if let Some(size) = tree.derived_size(id, &input) {
                input.known_dimensions = size.map(Some);
                // The width of a flex child does not depend on its height, so a share of that is known.
                input.known_dimensions_are_definite.height |=
                    tree.node(id).direction == Some(FlexDirection::Row);
            }
            // A grid needs room for its gaps even without children.
            if tree.child_count(id) == 0 && tree.node(id).style.display == Display::Flex {
                tree.compute_leaf(id, input)
            } else {
                tree.compute_box(id, input)
            }
        })
    }
}

impl LayoutFlexboxContainer for Tree<'_> {
    type FlexboxContainerStyle<'a>
        = &'a Style
    where
        Self: 'a;
    type FlexboxItemStyle<'a>
        = &'a Style
    where
        Self: 'a;

    fn get_flexbox_container_style(&self, id: NodeId) -> &Style {
        &self.node(id).style
    }

    fn get_flexbox_child_style(&self, id: NodeId) -> &Style {
        &self.node(id).style
    }
}

impl LayoutGridContainer for Tree<'_> {
    type GridContainerStyle<'a>
        = &'a Style
    where
        Self: 'a;
    type GridItemStyle<'a>
        = &'a Style
    where
        Self: 'a;

    fn get_grid_container_style(&self, id: NodeId) -> &Style {
        &self.node(id).style
    }

    fn get_grid_child_style(&self, id: NodeId) -> &Style {
        &self.node(id).style
    }

    fn set_detailed_grid_info(&mut self, id: NodeId, grid: DetailedGridInfo<String>) {
        for (index, item) in grid.items.iter().enumerate() {
            let child = self.get_child_id(id, index);
            self.node_mut(child).cell = Some(Cell {
                columns: between(&grid.columns, item.column_start, item.column_end),
                rows: Some(between(&grid.rows, item.row_start, item.row_end)),
            });
        }
    }

    fn set_detailed_grid_lanes_info(&mut self, id: NodeId, lanes: DetailedGridLanesInfo<String>) {
        for (index, item) in lanes.items.iter().enumerate() {
            let child = self.get_child_id(id, index);
            self.node_mut(child).cell = Some(Cell {
                columns: between(&lanes.tracks, item.start, item.end),
                rows: None,
            });
        }
    }
}
