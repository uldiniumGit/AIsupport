import json
from typing import Any

from app.schemas.agent_tools import AgentBookingData


AGENT_TOOLS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "accept_booking_data",
            "description": "Update only facts explicitly stated by the visitor. Set field status to provided or declined only when explicit; set consultation_readiness to accepted only for clear consent/direct booking request, deferred for clear postponement/refusal, otherwise unknown. Omit unchanged fields.",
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
        stage: int = 1,
    ) -> str:
        prompt_path = {
            1: self._settings.system_prompt_path,
            2: self._settings.post_slots_prompt_path,
            3: self._settings.confirmed_prompt_path,
        }.get(stage)
        if prompt_path is None:
            raise ValueError("Unknown booking conversation stage")
        system_prompt = prompt_path.read_text(encoding="utf-8")
        messages: list[dict[str, Any]] = [
            {"role": "system", "content": system_prompt},
            *history,
            {"role": "user", "content": message},
        ]
        if stage == 1 and not (
            self._settings.prompt_only_chat_enabled and self._settings.agent_tools_enabled
        ):
            raise ValueError("Booking chat is disabled")
        if stage != 1:
            content = await self._openrouter.create_chat_completion(
                messages,
                max_tokens=max_tokens,
                temperature=temperature,
            )
            if not isinstance(content, str) or not content.strip():
                raise ValueError("Booking agent returned no response")
            return content.strip()
        if await session_service.active_booking_stage(request_id) != 1:
            raise ValueError("Booking state advanced before the agent tool request")
        saved = await session_service.get_booking_data(request_id)
        if (
            saved
            and saved.get("consultation_readiness") == "accepted"
            and not AgentBookingData.model_validate(saved).missing_fields()
            and await session_service.slots_shown(request_id)
        ):
            raise ValueError("Booking data was already completed; agent should not be called again")
        for _ in range(8):
            completed_data = False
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
                try:
                    slots = await self._find_consultation_slots(request_id, session_service)
                except Exception:
                    return self._schedule_unavailable_message()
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
            values = data.model_dump(exclude_unset=True, exclude_none=True)
            for field in ("name", "industry", "problem"):
                status_key = f"{field}_status"
                if field in arguments and status_key not in arguments:
                    values[status_key] = "provided"
                if arguments.get(status_key) == "declined":
                    values[field] = None
            values.setdefault("website_language", self._settings.default_language)
            if "consultation_readiness" not in arguments:
                values["consultation_readiness"] = (await session_service.get_booking_data(request_id) or {}).get(
                    "consultation_readiness", "unknown"
                )
            saved = await session_service.merge_booking_data(request_id, values)
            validated = AgentBookingData.model_validate(saved)
            missing = validated.missing_fields()
            if not missing and validated.consultation_readiness == "accepted":
                return {"ok": True, "action": "continue_to_slot_selection"}
            return {
                "ok": True,
                "missing_fields": missing,
                "consultation_readiness": validated.consultation_readiness,
            }
        return {"ok": False, "error": "Unknown tool"}

    def _slot_selection_message(self, slots: list[str]) -> str:
        language = self._settings.default_language
        if language not in {"ru", "en"}:
            language = "en"
        if language == "ru":
            if slots:
                return "Выберите подходящее время консультации из списка."
            return self._schedule_unavailable_message()
        if slots:
            return "Please choose a suitable consultation time from the list."
        return self._schedule_unavailable_message()

    def _schedule_unavailable_message(self) -> str:
        if self._settings.default_language == "ru":
            return "Расписание временно недоступно. Попробуйте выбрать время позже."
        return "The schedule is temporarily unavailable. Please try again later."

    async def _find_consultation_slots(self, request_id: str, session_service: Any) -> list[str]:
        booking_data = await session_service.get_booking_data(request_id)
        if not booking_data:
            raise ValueError("Booking state is missing")
        state = AgentBookingData.model_validate(booking_data)
        if state.consultation_readiness != "accepted" or state.missing_fields():
            raise ValueError("Booking state is not ready for slot selection")
        slots: list[str] = []
        async for database_session in self._applications.database_session():
            slots = await self._applications.find_agent_availability_for_request(
                database_session,
                self._bookings,
                timezone_name=self._settings.booking_timezone,
            )
            break
        if not await session_service.save_slots_shown_if_ready(request_id, slots):
            raise ValueError("Booking state changed before slot selection")
        return slots
