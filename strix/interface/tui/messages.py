"""Message delivery bridge from TUI input to SDK-backed agents."""

from __future__ import annotations

import asyncio
import logging
from typing import Any


logger = logging.getLogger(__name__)

_COMPACT_COMMANDS = frozenset({"/compact", "/compress"})
_COMPACT_SUCCESS_MESSAGE = "Context compaction complete."
_COMPACT_UNAVAILABLE_MESSAGE = "Context compaction is unavailable for this agent."


def send_user_message_to_agent(
    *,
    coordinator: Any,
    loop: asyncio.AbstractEventLoop | None,
    live_view: Any,
    target_agent_id: str,
    message: str,
) -> bool:
    if loop is None or loop.is_closed():
        return False

    live_view.record_user_message(target_agent_id, message)
    if message.strip().lower() in _COMPACT_COMMANDS:
        future = asyncio.run_coroutine_threadsafe(
            coordinator.compact_agent_session(target_agent_id),
            loop,
        )
        future.add_done_callback(
            lambda compact_future: _record_compaction_result(
                compact_future,
                live_view=live_view,
                target_agent_id=target_agent_id,
            ),
        )
        return True

    future = asyncio.run_coroutine_threadsafe(
        coordinator.send(
            target_agent_id,
            {"from": "user", "content": message, "type": "instruction"},
        ),
        loop,
    )
    future.add_done_callback(_log_delivery_failure)
    return True


def _log_delivery_failure(future: Any) -> None:
    try:
        delivered = bool(future.result())
    except Exception:
        logger.exception("TUI user message delivery failed")
        return
    if not delivered:
        logger.warning("TUI user message was not persisted to the SDK session")


def _record_compaction_result(
    future: Any,
    *,
    live_view: Any,
    target_agent_id: str,
) -> None:
    try:
        compacted = bool(future.result())
    except Exception:
        logger.exception("TUI context compaction failed")
        compacted = False

    message = _COMPACT_SUCCESS_MESSAGE if compacted else _COMPACT_UNAVAILABLE_MESSAGE
    record_system_message = getattr(live_view, "record_system_message", None)
    if callable(record_system_message):
        record_system_message(target_agent_id, message)
