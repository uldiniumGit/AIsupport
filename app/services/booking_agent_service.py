import json
from typing import Any

from app.schemas.agent_tools import AgentBookingData


AGENT_TOOLS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "accept_booking_data",
            "description": "Save any newly collected booking fields. Pass known values and omit fields not yet collected. Call again as information arrives.",
            "parameters": AgentBookingData.model_json_schema(),
        },
    },
]


class BookingAgentService:
    def __init__(self, openrouter, application_service, booking_service, settings) -> None:
        self._openrouter = openrouter
        self._applications = application_service
        self._bookings = booking_service
        self._settings = settings

    async def reply(
        self,
        message: str,
        history: list[dict[str, str]],
        *,
        max_tokens: int,
        temperature: float,
        request_id: str,
        session_service,
    ) -> str:
        system_prompt = self._settings.system_prompt_path.read_text(encoding="utf-8")
        messages: list[dict[str, Any]] = [
            {"role": "system", "content": system_prompt},
            *history,
            {"role": "user", "content": message},
        ]
        if not (self._settings.prompt_only_chat_enabled and self._settings.agent_tools_enabled):
            raise ValueError("Booking chat is disabled")
        saved = await session_service.get_booking_data(request_id)
        if saved and not AgentBookingData.model_validate(saved).missing_fields():
            raise ValueError("Booking data was already completed; agent should not be called again")
        for _ in range(8):
            result = await self._openrouter.create_chat_completion_with_tools(
                messages,
                AGENT_TOOLS,
                max_tokens=max_tokens,
                temperature=temperature,
            )
            tool_calls = result.get("tool_calls", [])
            if not tool_calls:
                content = result.get("content")
                if isinstance(content, str) and content.strip():
                    return content.strip()
                raise ValueError("Booking agent returned no response")
            if not isinstance(tool_calls, list) or len(tool_calls) != 1:
                raise ValueError("OpenRouter returned unsupported parallel tool calls")
            if any(not isinstance(call, dict) for call in tool_calls):
                raise ValueError("OpenRouter returned an invalid tool call")
            assistant_message = {
                key: result[key]
                for key in ("role", "content", "tool_calls")
                if key in result and (key != "content" or result[key] is not None)
            }
            messages.append(assistant_message)
            completed_data = False
            for call in tool_calls:
                if not isinstance(call, dict) or not isinstance(call.get("id"), str):
                    raise ValueError("OpenRouter returned an invalid tool call")
                function = call.get("function", {})
                if not isinstance(function, dict):
                    raise ValueError("OpenRouter returned an invalid tool function")
                name = function.get("name")
                if name != "accept_booking_data":
                    output = {"ok": False, "error": "Unknown tool"}
                    messages.append({
                        "role": "tool",
                        "tool_call_id": call["id"],
                        "content": json.dumps(output, ensure_ascii=False),
                    })
                    continue
                arguments = function.get("arguments", "{}")
                try:
                    arguments = json.loads(arguments) if isinstance(arguments, str) else arguments
                    if not isinstance(arguments, dict):
                        raise ValueError("Tool arguments must be a JSON object")
                    output = await self._call_tool(name, arguments, request_id, session_service)
                except (TypeError, ValueError) as exc:
                    output = {"ok": False, "error": str(exc)[:300]}
                if output.get("action") == "continue_to_slot_selection":
                    completed_data = True
                    messages.append(
                        {
                            "role": "tool",
                            "tool_call_id": call.get("id", ""),
                            "content": json.dumps(output, ensure_ascii=False),
                        }
                    )
                    break
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": call.get("id", ""),
                        "content": json.dumps(output, ensure_ascii=False),
                    }
                )
            if completed_data:
                slots = await self._find_consultation_slots(request_id, session_service)
                return self._slot_selection_message(slots)
        raise ValueError("Booking agent exceeded the tool-call limit")

    async def _call_tool(
        self,
        name: str,
        arguments: dict[str, Any],
        request_id: str,
        session_service,
    ) -> dict[str, Any]:
        if not isinstance(arguments, dict):
            return {"ok": False, "error": "Tool arguments must be an object"}
        if not self._settings.agent_tools_enabled:
            return {"ok": False, "error": "Booking tools are disabled"}
        if name == "accept_booking_data":
            data = AgentBookingData.model_validate(arguments)
            values = data.model_dump(exclude_none=True)
            values.setdefault("website_language", self._settings.default_language)
            saved = await session_service.merge_booking_data(request_id, values)
            missing = AgentBookingData.model_validate(saved).missing_fields()
            if not missing:
                return {
                    "ok": True,
                    "booking_data": saved,
                    "missing_fields": [],
                    "action": "continue_to_slot_selection",
                }
            return {
                "ok": True,
                "booking_data": saved,
                "missing_fields": missing,
            }
        return {"ok": False, "error": "Unknown tool"}

    def _slot_selection_message(self, slots: list[str]) -> str:
        language = self._settings.default_language
        if language not in {"ru", "en"}:
            language = "en"
        if language == "ru":
            if slots:
                return "Спасибо, я сохранил информацию о вашей задаче. Выберите подходящее время консультации из списка."
            return "Спасибо, я сохранил информацию о вашей задаче. Сейчас свободных времён для консультации нет."
        if slots:
            return "Thank you, I saved the details of your request. Please choose a suitable consultation time from the list."
        return "Thank you, I saved the details of your request. There are currently no consultation times available."

    async def _find_consultation_slots(self, request_id: str, session_service: Any) -> list[str]:
        async for database_session in self._applications.database_session():
            slots = await self._applications.find_agent_availability_for_request(
                database_session,
                self._bookings,
                timezone_name=self._settings.booking_timezone,
            )
            break
        else:
            slots = []
        await session_service.save_offered_slots(request_id, slots)
        await session_service.mark_slots_shown(request_id)
        return slots
