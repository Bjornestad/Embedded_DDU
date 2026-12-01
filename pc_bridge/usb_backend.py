"""Make pyusb find a libusb DLL on Windows.

python-can's gs_usb interface talks to the adapter through pyusb, and pyusb
needs libusb-1.0.dll. Windows doesn't ship one, which gives
"usb.core.NoBackendError: No backend available". The libusb-package wheel
bundles the DLL; loading it once here makes pyusb cache it for every later
usb.core.find() call, including the ones inside python-can.
"""
from __future__ import annotations


def ensure_libusb() -> bool:
    """Load the bundled libusb if pyusb can't find one. Returns True if a backend is available."""
    try:
        import usb.backend.libusb1 as libusb1
    except ImportError:
        return False
    try:
        import libusb_package
    except ImportError:
        return libusb1.get_backend() is not None   # maybe libusb is on PATH already
    return libusb1.get_backend(find_library=libusb_package.find_library) is not None
