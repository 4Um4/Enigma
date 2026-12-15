"""§1.2 Silent Failure Eradication: общий loud_getattr (шаг 2.14 ТЗ Ориентир-1).

Единственная копия хелпера для всех сервисов: getattr(obj, name, default)
с логом первого вхождения отсутствующего атрибута. Поведение идентично
трёхаргументному getattr — меняется только громкость.
"""

from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger(__name__)

_LOUD_ATTR_SEEN: set = set()


def loud_getattr(obj: Any, name: str, default: Any) -> Any:
    try:
        return getattr(obj, name)  # 2-arg getattr: сам не ENIGMA002
    except AttributeError:
        _key = (type(obj).__name__, name)
        if _key not in _LOUD_ATTR_SEEN:
            _LOUD_ATTR_SEEN.add(_key)
            logger.warning(
                "[SILENT-GATE] %s.%s отсутствует — взят дефолт (первое вхождение)",
                type(obj).__name__, name,
            )
        return default
