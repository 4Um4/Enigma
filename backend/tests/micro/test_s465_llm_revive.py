"""path: /project/backend/tests/micro/test_s465_llm_revive.py

Назначение: S465 — сторож LLM «во время запроса» (вердикт Мастера
    2027-01-01: «поднимал во время запроса, а не постоянно держал призраки»).
    Механика: при обрыве транспорта к llama-server клиент просит брокера-
    владельца (§19) проверить/поднять сервер (POST /revive) до следующей
    retry-попытки; HTTP-ошибки сервера revive не триггерят.
    Инварианты: (1) URLError/ConnectionReset → revive вызван; (2) HTTPError →
    НЕ вызван (сервер жив); (3) revive при недоступном брокере — False,
    исключение не роняет вызывающий retry; (4) провайдер после revive
    делает следующую попытку (не падает сразу).
Зависимости: app.services.llm.llama_cpp_provider.
Основные сущности: тесты _revive_via_host / _is_connection_failure.
"""

from __future__ import annotations

from unittest.mock import patch

import urllib.error

from app.services.llm import llama_cpp_provider as lcp


def test_connection_failures_trigger_revive() -> None:
    """Обрыв транспорта — кандидат на revive."""
    assert lcp._is_connection_failure(urllib.error.URLError("conn refused"))
    assert lcp._is_connection_failure(ConnectionResetError(10054))
    assert lcp._is_connection_failure(TimeoutError("timeout"))


def test_http_error_is_not_revive_candidate() -> None:
    """HTTPError — сервер жив и ответил (4xx/5xx): revive не нужен."""
    err = urllib.error.HTTPError("http://x", 500, "boom", {}, None)  # type: ignore[arg-type]
    assert not lcp._is_connection_failure(err)


def test_revive_returns_false_when_host_dead() -> None:
    """Брокер недоступен → False, исключение не роняет вызывающий retry."""
    def _boom(*a, **k):
        raise urllib.error.URLError("host down")

    with patch.object(lcp.urllib.request, "build_opener", side_effect=_boom):
        assert lcp._revive_via_host() is False


def test_revive_parses_host_reply() -> None:
    """Ответ брокера {'revived': true} → True; {'revived': false} → False."""
    class _FakeResp:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return b'{"revived": true, "reason": "health ok"}'

    class _FakeOpener:
        def open(self, req, timeout=0):
            return _FakeResp()

    with patch.object(lcp.urllib.request, "build_opener", return_value=_FakeOpener()):
        assert lcp._revive_via_host() is True

    class _FakeResp2(_FakeResp):
        def read(self):
            return b'{"revived": false, "reason": "spawn failed"}'

    class _FakeOpener2:
        def open(self, req, timeout=0):
            return _FakeResp2()

    with patch.object(lcp.urllib.request, "build_opener", return_value=_FakeOpener2()):
        assert lcp._revive_via_host() is False


def test_provider_retry_survives_revive_failure(tmp_path, caplog) -> None:
    """Полный путь: оба коннект-коннекта роняются, revive падает —
    провайдер всё равно честно поднимает RuntimeError (не зависает,
    не роняет исключением из revive)."""
    provider = lcp.LlamaCppProvider.__new__(lcp.LlamaCppProvider)
    provider.server_url = "http://127.0.0.1:59999"  # мёртвый порт

    calls = {"revive": 0}

    def _revive_stub():
        calls["revive"] += 1
        return False

    with patch.object(lcp, "_revive_via_host", side_effect=_revive_stub):
        import pytest as _pytest

        with _pytest.raises(RuntimeError, match="после 3 попыток"):
            provider._complete_via_server("тест", None, lcp.GenerationParams())
    assert calls["revive"] == 2, "revive зовётся между попытками (не после последней)"
