import asyncio
import json
from datetime import datetime, timezone
from typing import Any, AsyncIterator, Coroutine, Dict, List, Optional, Tuple
TOKEN_EVENT = "token"
STOPPED_EVENT = "stopped"
WAITING_FOR_BY_EVENT = {
    "question": "question",
    "question_resolved": None,
    "approval_required": "approval",
    "approval_resolved": None,
}
def sse_event(name: str, data: Dict[str, Any]) -> str:
    return f"event: {name}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"
class Generation:
    def __init__(self, user_id: int, conversation_id: int, user_message_id: int, title: str):
        self.user_id = user_id
        self.conversation_id = conversation_id
        self.user_message_id = user_message_id
        self.title = title
        self.started_at = datetime.now(timezone.utc)
        self.waiting_for: Optional[str] = None
        self.saving = False
        self.followers = 0
        self.stop_reason: Optional[str] = None
        self.task: Optional["asyncio.Task[None]"] = None
        self._entries: List[Tuple[str, Any]] = []
        self._changed = asyncio.Event()
        self._finished = False
        self._stop_requested = False
    def _notify(self) -> None:
        changed, self._changed = self._changed, asyncio.Event()
        changed.set()
    def emit(self, name: str, data: Dict[str, Any]) -> None:
        self._entries.append((name, sse_event(name, data)))
        if name in WAITING_FOR_BY_EVENT:
            self.waiting_for = WAITING_FOR_BY_EVENT[name]
        self._notify()
    def emit_text(self, content: str) -> None:
        if self._entries and self._entries[-1][0] == TOKEN_EVENT:
            self._entries[-1][1].append(content)
        else:
            self._entries.append((TOKEN_EVENT, [content]))
        self._notify()
    def finish(self, name: str, data: Dict[str, Any]) -> None:
        self.waiting_for = None
        self._finished = True
        self.emit(name, data)
    async def subscribe(self) -> AsyncIterator[str]:
        index = 0
        taken = 0
        while True:
            changed = self._changed
            while index < len(self._entries):
                name, payload = self._entries[index]
                if name != TOKEN_EVENT:
                    index += 1
                    yield payload
                elif taken < len(payload):
                    text = "".join(payload[taken:])
                    taken = len(payload)
                    yield sse_event(TOKEN_EVENT, {"content": text})
                elif index + 1 < len(self._entries):
                    index, taken = index + 1, 0
                else:
                    break
            if self._finished:
                return
            await changed.wait()
    async def stop(self) -> None:
        if not self.saving and not self._stop_requested:
            self._stop_requested = True
            self.task.cancel()
        await asyncio.wait({self.task})
    def summary(self) -> Dict[str, Any]:
        return {
            "conversation_id": self.conversation_id,
            "user_message_id": self.user_message_id,
            "title": self.title,
            "started_at": self.started_at.isoformat(),
            "waiting_for": self.waiting_for,
        }
class GenerationRegistry:
    def __init__(self) -> None:
        self._active: Dict[int, Generation] = {}
    def start(self, generation: Generation, run: Coroutine[Any, Any, None]) -> None:
        self._active[generation.conversation_id] = generation
        generation.task = asyncio.create_task(run)
    def remove(self, generation: Generation) -> None:
        if self._active.get(generation.conversation_id) is generation:
            del self._active[generation.conversation_id]
    def find(self, conversation_id: int, user_id: int) -> Optional[Generation]:
        generation = self._active.get(conversation_id)
        return generation if generation is not None and generation.user_id == user_id else None
    def of_user(self, user_id: int) -> List[Generation]:
        return [generation for generation in reversed(self._active.values()) if generation.user_id == user_id]
    async def stop_all(self) -> None:
        running = list(self._active.values())
        if running:
            await asyncio.gather(*(generation.stop() for generation in running))
generations = GenerationRegistry()