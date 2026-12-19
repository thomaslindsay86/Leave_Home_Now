"""Lazy, cross-platform display view registry.

To add a new screen size or hardware display later:
1. Create a new module in views/ with a class subclassing DisplayView.
2. Add its loader function to VIEW_REGISTRY below.
"""

from views.base import DisplayView


def _load_hdmi_view():
    from views.hdmi_view import HDMIView

    return HDMIView


def _load_epaper_view():
    from views.epaper_view import EPaperView

    return EPaperView


def _load_pico_epaper_view():
    from views.pico_epaper_view import PicoEPaperView

    return PicoEPaperView


VIEW_REGISTRY = {
    "hdmi": _load_hdmi_view,
    "epaper": _load_epaper_view,
    "pico_epaper": _load_pico_epaper_view,
}


def create_view(mode: str, **kwargs) -> DisplayView:
    """Instantiate a registered DisplayView by mode name without eager imports."""
    normalized = mode.strip().lower()
    loader = VIEW_REGISTRY.get(normalized)
    if loader is None:
        supported = ", ".join(sorted(VIEW_REGISTRY))
        raise ValueError(
            "Unknown display mode '%s'. Supported modes: %s" % (mode, supported)
        )
    view_cls = loader()
    return view_cls(**kwargs)
