"""Service plugin registry. Every module in this package that defines a BaseService subclass is a plugin;
none is special, and the registry knows nothing about any of them."""
import importlib
import inspect
import pathlib
import pkgutil
from typing import Dict, List, Optional

from .base import BaseService, ServiceHost, SettingDef, clean_values

_REGISTRY: Dict[str, BaseService] = {}
_discovered = False


def register_service(service: BaseService) -> None:
    if not service.id:
        raise ValueError(f"Service {service} has no 'id' set.")
    _REGISTRY[service.id.lower()] = service


def unregister_service(service_id: str) -> None:
    _REGISTRY.pop(str(service_id).lower(), None)


def get_service(service_id: str) -> Optional[BaseService]:
    _auto_discover()
    return _REGISTRY.get(str(service_id).lower())


def get_all_services() -> List[BaseService]:
    """All services, ordered by their own `order`, then name."""
    _auto_discover()
    return sorted(_REGISTRY.values(), key=lambda s: (s.order, s.name))


def _auto_discover():
    global _discovered
    if _discovered:
        return
    _discovered = True
    pkg_dir = pathlib.Path(__file__).parent
    for _, module_name, is_pkg in pkgutil.iter_modules([str(pkg_dir)]):
        if is_pkg or module_name == 'base':
            continue
        try:
            mod = importlib.import_module(f'.{module_name}', package=__package__)
        except Exception:
            continue
        for _, cls in inspect.getmembers(mod, inspect.isclass):
            if issubclass(cls, BaseService) and cls is not BaseService and cls.__module__ == mod.__name__:
                try:
                    instance = cls()
                except Exception:
                    continue
                if instance.id and instance.id.lower() not in _REGISTRY:
                    register_service(instance)


_auto_discover()

__all__ = ['BaseService', 'ServiceHost', 'SettingDef', 'clean_values',
           'register_service', 'unregister_service', 'get_service', 'get_all_services']
