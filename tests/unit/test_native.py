"""The private native module is loaded, but it is not part of the public API."""

import odl_layout


def test_native_module_is_not_public() -> None:
    assert not any("native" in name for name in odl_layout.__all__)
