# Copyright (C) @itsSmartDev

from dataclasses import dataclass
from typing import Dict, List, Optional


@dataclass
class PendingRequest:
    tracks: List[Dict]
    requester_id: int
    playlist_state: Optional[Dict]


class PendingJoinStore:
    """Songs waiting for an admin to approve the assistant. Lost on restart."""

    def __init__(self):
        self._requests: Dict[int, PendingRequest] = {}

    def save(self, chat_id: int, request: PendingRequest):
        self._requests[chat_id] = request

    def peek(self, chat_id: int) -> Optional[PendingRequest]:
        return self._requests.get(chat_id)

    def claim(self, chat_id: int) -> Optional[PendingRequest]:
        return self._requests.pop(chat_id, None)

    def restore(self, chat_id: int, request: PendingRequest):
        self._requests.setdefault(chat_id, request)

    def discard(self, chat_id: int):
        self._requests.pop(chat_id, None)


pending_joins = PendingJoinStore()
