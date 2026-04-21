# 消息总线，把Agent发言推到前端

from __future__ import annotations
import time
from dataclasses import dataclass, field


@dataclass
class Message:
    sender:     str
    content:    str
    round_num:  int
    timestamp:  str = field(default_factory=lambda: time.strftime("%H:%M:%S"))


class MessageBus:
    def __init__(self):
        self._subscribers = []

    def subscribe(self, callback):
        self._subscribers.append(callback)

    def publish(self, msg):
        for cb in self._subscribers:
            try:
                cb(msg)
            except Exception:
                pass
