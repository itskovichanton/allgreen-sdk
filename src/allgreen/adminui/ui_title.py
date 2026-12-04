"""Application display name for the UI: ui.title or app.name."""

from src.mybootstrap_ioc_itskovichanton.config import ConfigService


def resolve_ui_title(config_service: ConfigService, ui_title: str | None = None) -> str:
    """
    If ui.title is set in config, use it.
    Otherwise app.name from config.yml (not full_name with version/profile).
    """
    t = (ui_title or "").strip()
    if t:
        return t
    try:
        name = (config_service.get_config().app.name or "").strip()
        if name:
            return name
    except Exception:
        pass
    return config_service.app_name() or "app"
