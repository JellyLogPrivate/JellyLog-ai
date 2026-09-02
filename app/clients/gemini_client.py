"""Gemini Developer API를 기존 서비스 계층에 연결하는 비동기 어댑터."""

from __future__ import annotations

from typing import Any, Protocol

from google import genai
from google.genai import types


class LlmClient(Protocol):
    """질문·대화·리포트 서비스가 사용하는 최소 생성 인터페이스."""

    async def chat(
        self,
        *,
        model: str,
        messages: list[dict[str, str]],
        options: dict[str, Any] | None = None,
        format: dict[str, Any] | None = None,
    ) -> dict[str, dict[str, str]]: ...


class GeminiAsyncClient:
    """Gemini 응답을 기존 서비스가 기대하는 content 형태로 변환함.

    로컬 Ollama 호출은 현재 비활성화되어 있으며, 이 어댑터만 생성 요청을 전송함.
    """

    def __init__(self, *, api_key: str | None, client: Any | None = None):
        self._api_key = api_key
        self._client = client
        self._async_client = client.aio if client is not None else None

    def _get_async_client(self) -> Any:
        if self._async_client is not None:
            return self._async_client
        if not self._api_key:
            raise RuntimeError("GEMINI_API_KEY가 설정되지 않았습니다.")

        self._client = genai.Client(api_key=self._api_key)
        self._async_client = self._client.aio
        return self._async_client

    async def chat(
        self,
        *,
        model: str,
        messages: list[dict[str, str]],
        options: dict[str, Any] | None = None,
        format: dict[str, Any] | None = None,
    ) -> dict[str, dict[str, str]]:
        options = options or {}
        system_parts: list[str] = []
        contents: list[types.Content] = []

        for message in messages:
            role = message.get("role", "user")
            content = message.get("content", "").strip()
            if not content:
                continue
            if role == "system":
                system_parts.append(content)
                continue
            contents.append(
                types.Content(
                    role="model" if role in {"assistant", "model"} else "user",
                    parts=[types.Part.from_text(text=content)],
                )
            )

        if not contents:
            raise ValueError("Gemini에 전달할 사용자 메시지가 없습니다.")

        config: dict[str, Any] = {
            "system_instruction": "\n\n".join(system_parts) or None,
            "temperature": options.get("temperature"),
            "top_p": options.get("top_p"),
            "max_output_tokens": options.get("max_output_tokens"),
            "stop_sequences": options.get("stop_sequences"),
            "seed": options.get("seed"),
        }
        if format is not None:
            config["response_mime_type"] = "application/json"
            config["response_json_schema"] = format

        response = await self._get_async_client().models.generate_content(
            model=model,
            contents=contents,
            config=types.GenerateContentConfig(
                **{key: value for key, value in config.items() if value is not None}
            ),
        )
        content = (getattr(response, "text", None) or "").strip()
        if not content:
            raise RuntimeError("Gemini가 비어 있거나 차단된 응답을 반환했습니다.")
        return {"message": {"content": content}}

    async def aclose(self) -> None:
        if self._async_client is not None:
            await self._async_client.aclose()
