"""The service plugin interface.

A service plugin runs a background integration or bridge inside VibeShaper (such as a local
protocol server for external tools). It declares its own settings schema, starts/stops according
to its saved values, and talks to VibeShaper exclusively through `ServiceHost`.
"""
from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional

try:
    from ..providers.base import SettingDef, clean_values
except ImportError:
    from providers.base import SettingDef, clean_values


@dataclass
class ServiceHost:
    """Safe callbacks a service plugin may call to inspect or build in the active Fusion session."""
    tools: Callable[[], List[Dict[str, Any]]]
    run_tool: Callable[[str, Dict[str, Any]], Dict[str, Any]]
    dsl_spec: Callable[[], str]
    validate_dsl: Callable[[Any], Dict[str, Any]]
    build_dsl: Callable[..., Dict[str, Any]]
    get_current_dsl: Callable[[], Dict[str, Any]]
    set_parameter: Callable[..., Dict[str, Any]]
    get_bom: Callable[[], Dict[str, Any]]
    log: Callable[[str], None]
    sync_dsl: Optional[Callable[..., Dict[str, Any]]] = None
    import_dsl: Optional[Callable[..., Dict[str, Any]]] = None
    list_documents: Optional[Callable[[], Dict[str, Any]]] = None
    activate_document: Optional[Callable[[str], Dict[str, Any]]] = None


class BaseService:
    id: str = ''
    name: str = ''
    order: int = 100

    def get_settings_schema(self) -> List[SettingDef]:
        """The settings fields shown on this service's Settings page."""
        return []

    def apply(self, values: Dict[str, Any], host: ServiceHost) -> None:
        """Start, restart, or stop the service when the add-in loads or its settings change."""

    def stop(self) -> None:
        """Stop the service cleanly when the add-in unloads."""

    def status(self, values: Dict[str, Any]) -> Dict[str, Any]:
        """Current status for the Settings UI: {'running': bool, 'text': str, 'info': str, 'error': str}."""
        return {'running': False, 'text': 'Off', 'info': '', 'error': ''}


__all__ = ['BaseService', 'ServiceHost', 'SettingDef', 'clean_values']
