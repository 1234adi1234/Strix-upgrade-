"""Tests for manual interactive context compaction."""

from __future__ import annotations

import asyncio
import threading
from typing import Any

import pytest

from strix.core.agents import AgentCoordinator
from strix.interface.tui.messages import send_user_message_to_agent


COMPACT_COMMAND = "/compact"
COMPRESS_COMMAND = "/compress"
TARGET_AGENT_ID = "agent"
WAIT_TIMEOUT_SECONDS = 1.0


class CompactAwareSession:
    def __init__(self) -> None:
        self.compaction_args: list[dict[str, Any]] = []

    async def run_compaction(self, args: dict[str, Any] | None = None) -> None:
        self.compaction_args.append(dict(args or {}))


class RecordingCoordinator:
    def __init__(self, *, compact_done: threading.Event) -> None:
        self.compact_done = compact_done
        self.compacted_agents: list[str] = []
        self.sent_messages: list[tuple[str, dict[str, Any]]] = []

    async def compact_agent_session(self, target_agent_id: str) -> bool:
        self.compacted_agents.append(target_agent_id)
        self.compact_done.set()
        return True

    async def send(self, target_agent_id: str, message: dict[str, Any]) -> bool:
        self.sent_messages.append((target_agent_id, message))
        return True


class RecordingLiveView:
    def __init__(self) -> None:
        self.user_messages: list[tuple[str, str]] = []
        self.system_messages: list[tuple[str, str]] = []

    def record_user_message(self, target_agent_id: str, message: str) -> None:
        self.user_messages.append((target_agent_id, message))

    def record_system_message(self, target_agent_id: str, message: str) -> None:
        self.system_messages.append((target_agent_id, message))


@pytest.mark.asyncio
async def test_coordinator_forces_compaction_on_attached_session() -> None:
    coordinator = AgentCoordinator()
    session = CompactAwareSession()
    await coordinator.register(TARGET_AGENT_ID, "strix", parent_id=None)
    await coordinator.attach_runtime(TARGET_AGENT_ID, session=session)

    compacted = await coordinator.compact_agent_session(TARGET_AGENT_ID)

    assert compacted is True
    assert session.compaction_args == [{"force": True}]


@pytest.mark.parametrize("command", [COMPACT_COMMAND, COMPRESS_COMMAND])
def test_compact_command_runs_compaction_without_sending_agent_message(command: str) -> None:
    compact_done = threading.Event()
    coordinator = RecordingCoordinator(compact_done=compact_done)
    live_view = RecordingLiveView()

    loop = asyncio.new_event_loop()
    thread = threading.Thread(target=loop.run_forever)
    thread.start()
    try:
        submitted = send_user_message_to_agent(
            coordinator=coordinator,
            loop=loop,
            live_view=live_view,
            target_agent_id=TARGET_AGENT_ID,
            message=command,
        )

        assert submitted is True
        assert compact_done.wait(WAIT_TIMEOUT_SECONDS)
    finally:
        loop.call_soon_threadsafe(loop.stop)
        thread.join(timeout=WAIT_TIMEOUT_SECONDS)
        loop.close()

    assert coordinator.compacted_agents == [TARGET_AGENT_ID]
    assert coordinator.sent_messages == []
    assert live_view.user_messages == [(TARGET_AGENT_ID, command)]
    assert live_view.system_messages == [(TARGET_AGENT_ID, "Context compaction complete.")]
