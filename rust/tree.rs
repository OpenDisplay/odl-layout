//! The tree that Taffy lays out. It counts the work and corrects how Taffy sizes some flex boxes.

use taffy::prelude::*;
use taffy::{
    Cache, CacheTree, Layout, LayoutFlexboxContainer, LayoutGridContainer, LayoutInput,
    LayoutOutput, LayoutPartialTree, MaybeResolve, RequestedAxis, RunMode, SizingMode,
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
    /// Whether its parent is a flex box that does not stretch it.
    is_unstretched: bool,
    cache: Cache,
    layout: Layout,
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

    fn without_shares(self) -> Self {
        let limit = |limit: LengthPercentageAuto| {
            if limit.into_raw().uses_percentage() {
                auto()
            } else {
                limit
            }
        };
        let Self(height, smallest, largest) = self;
        let height = if height.into_raw().uses_percentage() {
            auto()
        } else {
            height
        };
        Self(height, limit(smallest), limit(largest))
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
        let is_unstretched = parent.is_some_and(|parent| {
            self.nodes[parent].style.display == Display::Flex
                && style.align_self != Some(AlignSelf::STRETCH)
        });
        self.nodes.push(Node {
            style,
            children: Vec::new(),
            children_with_share: Vec::new(),
            is_unstretched,
            cache: Cache::new(),
            layout: Layout::new(),
        });
        if let Some(parent) = parent {
            self.nodes[parent].children.push(id);
            if has_share {
                self.nodes[parent].children_with_share.push(id);
            }
        }
    }

    /// Place every node in the given space. The positions are relative to the parent and not rounded.
    pub fn compute(&mut self, width: f32, height: f32) -> impl Iterator<Item = &Layout> {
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
        self.nodes.iter().map(|node| &node.layout)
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
        let shares = if input.known_dimensions_are_definite.height || display == Display::Grid {
            Vec::new()
        } else {
            self.remove_shares(id)
        };

        // A column wraps at the height that its parent gave it, also if that follows from the content.
        if input.known_dimensions.height.is_some()
            && self.node(id).style.flex_wrap == FlexWrap::Wrap
        {
            input.known_dimensions_are_definite.height = true;
        }

        let output = match display {
            Display::Grid => compute_grid_layout(self, id, input),
            Display::GridLanes => compute_grid_lanes_layout(self, id, input),
            _ => compute_flexbox_layout(self, id, input),
        };

        let style = &mut self.node_mut(id).style;
        (style.min_size, style.max_size) = limits;
        for (child, heights) in shares {
            set_heights(&mut self.node_mut(child).style, heights);
        }
        output
    }

    fn limits(&self, id: NodeId) -> (Size<LengthPercentageAuto>, Size<LengthPercentageAuto>) {
        let style = &self.node(id).style;
        (style.min_size, style.max_size)
    }

    /// Make the heights of the children that are shares automatic, and return what they were.
    fn remove_shares(&mut self, id: NodeId) -> Vec<(NodeId, Heights)> {
        let children = self.node(id).children_with_share.clone();
        let remove = |child| {
            let style = &mut self.node_mut(child).style;
            let heights = heights(style);
            set_heights(style, heights.without_shares());
            (child, heights)
        };
        children.into_iter().map(remove).collect()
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

    /// Return the size of a child whose width follows its content and whose height follows its width.
    ///
    /// Taffy derives a height from the aspect ratio only if the width is set or stretched.
    fn derived_size(&mut self, id: NodeId, input: &LayoutInput) -> Option<Size<f32>> {
        let node = self.node(id);
        let only_width =
            input.run_mode == RunMode::ComputeSize && input.axis == RequestedAxis::Horizontal;
        if !node.is_unstretched
            || !node.style.size.width.is_auto()
            || !node.style.size.height.is_auto()
            || input.known_dimensions.height.is_some()
            || only_width
        {
            return None;
        }
        let ratio = node.style.aspect_ratio?;
        let width = match input.known_dimensions.width {
            Some(width) => width,
            None => self.content_width(id, input),
        };
        Some(Size {
            width,
            height: width / ratio,
        })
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
            }
            if tree.child_count(id) == 0 {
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
}
