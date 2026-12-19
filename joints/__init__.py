"""Joint registry. Every module in this package that defines a BaseJoint subclass is a plugin;
none is special, and the registry knows nothing about any of them."""
import importlib
import inspect
import pathlib
import pkgutil
from typing import Callable, Dict, List, Optional, Tuple

from .base import AXES, JS_AXIS, JS_LEN, JS_LIMIT, BaseJoint, JointContext, JointSyncContext

_REGISTRY: Dict[str, BaseJoint] = {}
_discovered = False
_listeners: List[Callable[[], None]] = []


def on_change(fn: Callable[[], None]) -> None:
    if fn not in _listeners:
        _listeners.append(fn)


def notify_change() -> None:
    for fn in list(_listeners):
        fn()


def register_joint(joint: BaseJoint) -> None:
    if not joint.type:
        raise ValueError(f"Joint {joint} has no 'type' set.")
    _REGISTRY[joint.type] = joint
    notify_change()


def unregister_joint(jtype: str) -> None:
    _REGISTRY.pop(jtype, None)
    notify_change()


def get_joint(jtype: str) -> Optional[BaseJoint]:
    _auto_discover()
    return _REGISTRY.get(jtype)


def get_all_joints() -> List[BaseJoint]:
    """All joint plugins, ordered by `order`, then `type`."""
    _auto_discover()
    return sorted(_REGISTRY.values(), key=lambda j: (j.order, j.type))


def get_joint_by_motion_kind(motion_kind: str) -> Optional[BaseJoint]:
    _auto_discover()
    for j in _REGISTRY.values():
        if j.fusion_motion_kind == motion_kind:
            return j
    return None


def get_joints_for_collection(collection_name: str) -> List[BaseJoint]:
    _auto_discover()
    return [j for j in get_all_joints() if j.fusion_collection == collection_name]


def joint_types() -> Tuple[str, ...]:
    return tuple(j.type for j in get_all_joints())


def joint_expr_keys() -> Tuple[str, ...]:
    seen = []
    for j in get_all_joints():
        for k in j.expr_keys:
            if k not in seen:
                seen.append(k)
    return tuple(seen)


def prompt() -> str:
    """Concise prompt listing of all registered joint types."""
    lines = []
    for j in get_all_joints():
        p = j.get_prompt()
        if p and p.strip():
            lines.append(f'- {p.strip()}')
    return '\n'.join(lines)


def _auto_discover() -> None:
    global _discovered
    if _discovered:
        return
    _discovered = True
    pkg_dir = pathlib.Path(__file__).parent
    added = False
    for _, module_name, is_pkg in pkgutil.iter_modules([str(pkg_dir)]):
        if is_pkg or module_name == 'base' or module_name.startswith('_'):
            continue
        try:
            mod = importlib.import_module(f'.{module_name}', package=__package__)
        except Exception:
            continue
        for _, cls in inspect.getmembers(mod, inspect.isclass):
            if issubclass(cls, BaseJoint) and cls is not BaseJoint and cls.__module__ == mod.__name__:
                try:
                    instance = cls()
                except Exception:
                    continue
                if instance.type and instance.type not in _REGISTRY:
                    _REGISTRY[instance.type] = instance
                    added = True
    if added:
        notify_change()


_auto_discover()
