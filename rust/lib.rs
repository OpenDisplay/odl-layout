//! Private Taffy binding for `odl_layout`. Nothing here is public API.

mod geometry;

use pyo3::prelude::*;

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
}
