from __future__ import annotations

import json
from typing import Any, Protocol

from google import genai
from google.genai import types


def _simplify_response_schema(value: Any) -> Any:
    if isinstance(value, list):
        return [_simplify_response_schema(item) for item in value]
    if not isinstance(value, dict):
        return value

    if "$ref" in value:
        return {"$ref": value["$ref"]}

    simplified: dict[str, Any] = {}
    if "type" in value:
        simplified["type"] = value["type"]
    if "properties" in value:
        simplified["properties"] = {
            name: _simplify_response_schema(schema)
            for name, schema in value["properties"].items()
        }
    if "required" in value:
        simplified["required"] = value["required"]
    if "items" in value:
        simplified["items"] = _simplify_response_schema(value["items"])
    if "$defs" in value:
        simplified["$defs"] = {
            name: _simplify_response_schema(schema)
            for name, schema in value["$defs"].items()
        }
    if "anyOf" in value:
        variants = [
            _simplify_response_schema(schema)
            for schema in value["anyOf"]
            if schema.get("type") != "null"
        ]
        if len(variants) == 1:
            return variants[0]
        if variants:
            simplified["anyOf"] = variants
    return simplified


class LlmClient(Protocol):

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

    @staticmethod
    def _response_content(response: Any) -> str:
        try:
            text = getattr(response, "text", None)
        except (AttributeError, TypeError, ValueError):
            text = None
        if isinstance(text, str) and text.strip():
            return text.strip()

        try:
            parsed = getattr(response, "parsed", None)
        except (AttributeError, TypeError, ValueError):
            parsed = None
        if parsed is not None:
            model_dump = getattr(parsed, "model_dump", None)
            if callable(model_dump):
                parsed = model_dump()
            if isinstance(parsed, (dict, list)):
                return json.dumps(parsed, ensure_ascii=False, default=str)
            if isinstance(parsed, str) and parsed.strip():
                return parsed.strip()

        raise RuntimeError("Gemini가 비어 있거나 차단된 응답을 반환했습니다.")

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
            "automatic_function_calling": types.AutomaticFunctionCallingConfig(disable=True),
        }
        if format is not None:
            config["response_mime_type"] = "application/json"
            config["response_json_schema"] = _simplify_response_schema(format)

        response = await self._get_async_client().models.generate_content(
            model=model,
            contents=contents,
            config=types.GenerateContentConfig(
                **{key: value for key, value in config.items() if value is not None}
            ),
        )
        return {"message": {"content": self._response_content(response)}}

    async def aclose(self) -> None:
        if self._async_client is not None:
            await self._async_client.aclose()
