# -*- coding: utf-8 -*-
# OBS-FULL-RUN-FIX. Причина: в полном прогоне test_game_launcher.py (алфавитно
# раньше) связывает имя «data» с map_editor/data по цепочке game_launcher.py:49
# -> game_screen.py:46 -> scene_renderer.py:43 -> map_editor/sprite_registry.py:30,
# и кэш sys.modules старее порядка sys.path. Лечение: перед прогревом сбрасывать
# ТОЛЬКО пакет «data». data.runtime_ports убран: DEPRECATED (Этап 6), по Уставу
# §19.1.4 «data/runtime_ports в новых файлах запрещён», прогреву достаточно пакета.
import io
import re

PATH = r"backend\tests\test_obs_window_priority.py"

NEW_BLOCK = (
    "# [OBS-FULL-RUN-FIX] Полный прогон: test_game_launcher.py (алфавитно раньше)\n"
    "# уже мог связать имя «data» с map_editor/data по цепочке game_launcher.py:49\n"
    "# -> game_screen.py:46 -> scene_renderer.py:43 -> map_editor/sprite_registry.py:30.\n"
    "# Кэш sys.modules старее порядка sys.path: сбрасываем ТОЛЬКО пакет «data»\n"
    "# и прогреваем его как бэкенд-пакет (backend в sys.path[0] — строками выше).\n"
    "# data.runtime_ports НЕ импортируем: DEPRECATED (Этап 6), Устав §19.1.4\n"
    "# («data/runtime_ports в новых файлах запрещён»); прогреву достаточно пакета.\n"
    'sys.modules.pop("data", None)\n'
    "import data as _backend_data  # noqa: E402,F401  прогрев бэкенд-пакета data\n"
)

src = io.open(PATH, encoding="utf-8", newline="").read()
crlf = "\r\n" in src
norm = src.replace("\r\n", "\n")

if "OBS-FULL-RUN-FIX" in norm:
    print("[PATCH] уже применён — записи нет")
else:
    pat = re.compile(
        r"import data\.runtime_ports[^\n]*\n"
        r"import data as _backend_data[^\n]*\n"
    )
    hits = pat.findall(norm)
    if len(hits) != 1:
        raise SystemExit(
            "[PATCH][ABORT] якорь (строки 27-28, два import-прогрева) найден %d раз, ожидался 1 — без записи" % len(hits)
        )
    out = pat.sub(NEW_BLOCK, norm, count=1)
    if crlf:
        out = out.replace("\n", "\r\n")
    io.open(PATH, "w", encoding="utf-8", newline="").write(out)
    print("[PATCH] применён: прогрев кэш-стойкий (pop «data» + import data), runtime_ports убран")
