from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, AsyncIterator


class LLMProvider(ABC):
    @abstractmethod
    async def generate(self, messages: list[dict[str, Any]], **kwargs: Any) -> str:
        raise NotImplementedError

    @abstractmethod
    async def stream(self, messages: list[dict[str, Any]], **kwargs: Any) -> AsyncIterator[str]:
        raise NotImplementedError


class TTSProvider(ABC):
    @abstractmethod
    async def synthesize(self, text: str, **kwargs: Any) -> bytes:
        raise NotImplementedError

    @abstractmethod
    async def synthesize_stream(self, text: str, **kwargs: Any) -> AsyncIterator[bytes]:
        raise NotImplementedError
