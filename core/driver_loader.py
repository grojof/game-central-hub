import importlib
import pkgutil
import logging
from drivers.base import GameDriver

logger = logging.getLogger(__name__)

_drivers: dict[str, GameDriver] = {}


def load_drivers() -> dict[str, GameDriver]:
    import drivers as drivers_pkg
    for _, modname, _ in pkgutil.iter_modules(drivers_pkg.__path__):
        if modname == "base":
            continue
        try:
            mod = importlib.import_module(f"drivers.{modname}")
            if hasattr(mod, "DRIVER") and isinstance(mod.DRIVER, GameDriver):
                driver: GameDriver = mod.DRIVER
                _drivers[driver.driver_name] = driver
                logger.info("Loaded driver: %s (%s)", driver.driver_name, driver.display_name)
        except Exception as e:
            logger.error("Failed to load driver '%s': %s", modname, e)
    return _drivers


def get_driver(name: str) -> GameDriver | None:
    return _drivers.get(name)


def list_drivers() -> list[GameDriver]:
    return list(_drivers.values())
