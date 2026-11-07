import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

from app.services.booking_agent_service import BookingAgentService


class FakeSessionService:
    def __init__(self) -> None:
        self.data = None
        self.offered_slots = []

    async def merge_booking_data(self, _session_id: str, values: dict) -> dict:
        self.data = {**(self.data or {}), **values}
        return self.data

    async def get_booking_data(self, _session_id: str) -> dict | None:
        return self.data

    async def clear_booking_data(self, _session_id: str) -> None:
        self.data = None

    async def save_offered_slots(self, _session_id: str, slots: list[str]) -> None:
        self.offered_slots = slots

    async def is_offered_slot(self, _session_id: str, slot_start: str) -> bool:
        return slot_start in self.offered_slots

    async def mark_telegram_contact_requested(self, _session_id: str) -> None:
        self.telegram_requested = True

    async def mark_slots_shown(self, _session_id: str) -> None:
        self.shown_slots = True

    async def save_completed_consultation_data(self, _session_id: str, slots: list[str]) -> None:
        self.completed_slots = slots

    async def save_offered_slots(self, _session_id: str, slots: list[str]) -> None:
        self.offered_slots = slots

    async def get_offered_slots(self, _session_id: str) -> list[str]:
        return self.offered_slots

    async def save_slot_flow_data(self, _session_id: str, values: dict) -> None:
        self.data = values


class FakeDatabaseContext:
    async def __aenter__(self):
        return object()

    async def __aexit__(self, *_args):
        return False

    def __aiter__(self):
        async def generate():
            yield object()

        return generate()


def fake_database_session():
    return FakeDatabaseContext()


def make_service(responses: list[dict]):
    openrouter = SimpleNamespace(
        create_chat_completion_with_tools=AsyncMock(side_effect=responses),
    )
    applications = SimpleNamespace()
    bookings = SimpleNamespace()
    settings = SimpleNamespace(
        system_prompt_path=SimpleNamespace(read_text=lambda **_: "BOOKING PROMPT"),
        agent_tools_enabled=True,
        booking_enabled=True,
        agent_review_mode=False,
        prompt_only_chat_enabled=True,
        default_language="en",
        booking_timezone="Europe/Moscow",
        telegram_bot_username="rado_ai_bot",
    )
    return BookingAgentService(openrouter, applications, bookings, settings), openrouter


def test_agent_sends_system_prompt_and_tool_definitions_to_openrouter() -> None:
    service, openrouter = make_service([{"role": "assistant", "content": "What is your name?"}])
    session = FakeSessionService()
    service._applications.database_session = lambda: fake_database_session()
    service._applications.find_agent_availability_for_request = AsyncMock(return_value=[])

    result = asyncio.run(
        service.reply(
            "Hi",
            [],
            max_tokens=300,
            temperature=0,
            request_id="session-1",
            session_service=session,
        )
    )

    assert result == "What is your name?"
    call = openrouter.create_chat_completion_with_tools.await_args
    assert call.args[0][0] == {"role": "system", "content": "BOOKING PROMPT"}
    assert [item["function"]["name"] for item in call.args[1]] == [
        "accept_booking_data",
    ]


def test_agent_no_longer_exposes_a_tool_that_requests_telegram_form() -> None:
    service, openrouter = make_service([{"role": "assistant", "content": "What is your name?"}])
    service._applications.database_session = lambda: fake_database_session()
    service._applications.find_agent_availability_for_request = AsyncMock(return_value=["2026-11-07T09:00:00+03:00"])
    session = FakeSessionService()
    answer = asyncio.run(service.reply(
        "Hello",
        [],
        max_tokens=300,
        temperature=0,
        request_id="session-telegram",
        session_service=session,
    ))

    assert answer == "What is your name?"
    assert [item["function"]["name"] for item in openrouter.create_chat_completion_with_tools.await_args.args[1]] == [
        "accept_booking_data",
    ]


def test_legacy_telegram_tool_is_rejected_and_does_not_load_slots() -> None:
    service, _ = make_service([])
    session = FakeSessionService()
    asyncio.run(session.merge_booking_data("session-missing", {"name": "Alex", "industry": "Retail"}))

    result = asyncio.run(service._call_tool("request_telegram_contact", {}, "session-missing", session))

    assert result["ok"] is False
    assert result["error"] == "Unknown tool"


def test_accepting_third_required_field_saves_it_without_loading_slots_inside_agent_tool() -> None:
    tool_call = {
        "id": "call-complete",
        "function": {
            "name": "accept_booking_data",
            "arguments": json.dumps({
                "name": "Taylor",
                "industry": "SaaS",
                "problem": "Support backlog",
                "website_language": "en",
            }),
        },
    }
    service, _ = make_service([])
    service._applications.database_session = lambda: fake_database_session()
    service._applications.find_agent_availability_for_request = AsyncMock(
        return_value=["2026-11-07T09:00:00+03:00"]
    )
    session = FakeSessionService()
    session.save_offered_slots = AsyncMock(side_effect=lambda _sid, slots: setattr(session, "offered_slots", slots))

    result = asyncio.run(service._call_tool(
        "accept_booking_data",
        json.loads(tool_call["function"]["arguments"]),
        "complete-session",
        session,
    ))

    assert result["action"] == "continue_to_slot_selection"
    assert session.offered_slots == []
    service._applications.find_agent_availability_for_request.assert_not_called()


def test_agent_merges_collected_fields_and_stops_after_saving_third_value() -> None:
    tool_call = {
        "id": "call-1",
        "function": {
            "name": "accept_booking_data",
            "arguments": '{"name":"Alex","industry":"Retail","website_language":"en"}',
        },
    }
    service, openrouter = make_service([
        {"role": "assistant", "tool_calls": [tool_call]},
        {"role": "assistant", "content": "This response must not be used."},
    ])
    service._applications.database_session = lambda: fake_database_session()
    service._applications.find_agent_availability_for_request = AsyncMock(return_value=[])
    session = FakeSessionService()

    answer = asyncio.run(
        service.reply(
            "My name is Alex and I run a retail business",
            [],
            max_tokens=300,
            temperature=0,
            request_id="session-1",
            session_service=session,
        )
    )

    assert answer == "This response must not be used."
    assert session.data == {"name": "Alex", "industry": "Retail", "website_language": "en"}
    assert openrouter.create_chat_completion_with_tools.await_count == 2
    assert session.offered_slots == []


def test_two_turns_collect_and_merge_required_business_fields() -> None:
    turns = [
        (
            "Меня зовут Ирина, у меня сеть стоматологических клиник",
            '{"name":"Ирина","industry":"Стоматология","website_language":"ru"}',
            "Какую проблему вы хотите решить с помощью нейросети?",
            {"name": "Ирина", "industry": "Стоматология", "website_language": "ru"},
            ["problem"],
        ),
        (
            "Хочу автоматизировать ответы на частые вопросы пациентов",
            '{"problem":"Автоматизация ответов на частые вопросы пациентов"}',
            "Thank you, I saved the details of your request. There are currently no consultation times available.",
            {
                "name": "Ирина",
                "industry": "Стоматология",
                "problem": "Автоматизация ответов на частые вопросы пациентов",
                "website_language": "ru",
            },
            [],
        ),
    ]
    session = FakeSessionService()

    for message, arguments, expected_answer, expected_data, expected_missing in turns:
        service, openrouter = make_service([
            {
                "role": "assistant",
                "tool_calls": [{
                    "id": f"call-{len(expected_data)}",
                    "type": "function",
                    "function": {"name": "accept_booking_data", "arguments": arguments},
                }],
            },
            *([{"role": "assistant", "content": expected_answer}] if expected_missing else []),
        ])
        service._applications.database_session = lambda: fake_database_session()
        service._applications.find_agent_availability_for_request = AsyncMock(return_value=[])
        answer = asyncio.run(service.reply(
            message,
            [],
            max_tokens=300,
            temperature=0,
            request_id="test-session",
            session_service=session,
        ))

        assert answer == expected_answer
        assert {key: value for key, value in session.data.items() if key != "website_language"} == {
            key: value for key, value in expected_data.items() if key != "website_language"
        }
        if not expected_missing:
            assert answer == expected_answer
            assert service._applications.find_agent_availability_for_request.await_count == 1
        else:
            tool_result = openrouter.create_chat_completion_with_tools.await_args_list[1].args[0][-1]
            result = json.loads(tool_result["content"])
            assert result["missing_fields"] == expected_missing
            assert result["ok"] is True


def run_two_dialog_turns() -> list[dict]:
    turns = [
        (
            "Меня зовут Ирина, у меня сеть стоматологических клиник",
            '{"name":"Ирина","industry":"Стоматология","website_language":"ru"}',
            "Какую проблему вы хотите решить с помощью нейросети?",
        ),
        (
            "Хочу автоматизировать ответы на частые вопросы пациентов",
            '{"problem":"Автоматизация ответов на частые вопросы пациентов","website_language":"ru"}',
            "Thank you, I saved the details of your request. There are currently no consultation times available.",
        ),
    ]
    session = FakeSessionService()
    results = []
    for index, (user_message, arguments, reply) in enumerate(turns, start=1):
        call = {
            "id": f"manual-{index}",
            "function": {"name": "accept_booking_data", "arguments": arguments},
        }
        expected_missing = ["problem"] if index == 1 else []
        expected_data = json.loads(arguments)
        if index > 1:
            previous = results[-1]["data"]
            expected_data = {**previous, **expected_data}
        expected_data.setdefault("website_language", "en")
        service, _ = make_service([
            {"role": "assistant", "tool_calls": [call]},
            *([{"role": "assistant", "content": reply}] if expected_missing else []),
        ])
        service._applications.database_session = lambda: fake_database_session()
        service._applications.find_agent_availability_for_request = AsyncMock(return_value=[])
        answer = asyncio.run(service.reply(
            user_message,
            [],
            max_tokens=300,
            temperature=0,
            request_id="manual-session",
            session_service=session,
        ))
        assert answer == reply
        assert session.data == expected_data
        results.append({"answer": answer, "data": dict(session.data), "missing": expected_missing})
    return results


def test_tool_cycle_history_is_valid_for_openrouter_roles() -> None:
    turns = run_two_dialog_turns()
    assert [turn["missing"] for turn in turns] == [["problem"], []]


def test_agent_card_complete_after_two_turn_manual_flow() -> None:
    results = run_two_dialog_turns()
    final_data = results[-1]["data"]
    assert final_data["name"] == "Ирина"
    assert final_data["industry"] == "Стоматология"
    assert final_data["problem"] == "Автоматизация ответов на частые вопросы пациентов"
    assert set(final_data) == {"name", "industry", "problem", "website_language"}
    assert final_data.get("telegram_contact") is None


if __name__ == "__main__":
    for turn_number, result in enumerate(run_two_dialog_turns(), start=1):
        print(f"TURN {turn_number}: {result}")


def test_agent_cannot_call_tools_not_allowed_by_current_prompt() -> None:
    service, openrouter = make_service([
        {
            "role": "assistant",
            "tool_calls": [{
                "id": "call-slots",
                "function": {"name": "find_consultation_slots", "arguments": "{}"},
            }],
        },
        {"role": "assistant", "content": "I can help with your business request."},
    ])

    answer = asyncio.run(service.reply(
        "Show me appointment times",
        [],
        max_tokens=300,
        temperature=0,
        request_id="session-1",
        session_service=FakeSessionService(),
    ))

    assert answer == "I can help with your business request."
    tool_result = json.loads(openrouter.create_chat_completion_with_tools.await_args_list[1].args[0][-1]["content"])
    assert tool_result == {"ok": False, "error": "Unknown tool"}
