"""In-memory per-chat conversation history."""
from collections import deque
from dataclasses import dataclass, field
from typing import Literal

Role = Literal["user", "assistant", "tool"]


@dataclass
class Message:
    role: Role
    content: str


@dataclass
class ChatState:
    messages: deque[Message] = field(default_factory=lambda: deque(maxlen=80))

    def add(self, role: Role, content: str) -> None:
        self.messages.append(Message(role=role, content=content))

    def to_openai_format(self, max_turns: int) -> list[dict]:
        # 2 messages per turn (user + assistant); include tool msgs as-is
        recent = list(self.messages)[-max_turns * 2 :]
        return [{"role": m.role, "content": m.content} for m in recent]


_store: dict[int, ChatState] = {}


def get_chat(chat_id: int) -> ChatState:
    if chat_id not in _store:
        _store[chat_id] = ChatState()
    return _store[chat_id]
