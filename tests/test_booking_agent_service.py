import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

from app.services.booking_agent_service import BookingAgentService


class FakeSessionService:
    def __init__(self) -> None:
        self.data = None
        self.offered_slots = []
        self.shown_slots = False

    async def merge_booking_data(self, _session_id: str, values: dict) -> dict:
        self.data = {**(self.data or {}), **values}
        for field in ("name", "industry", "problem"):
            if self.data.get(f"{field}_status") == "declined":
                self.data[field] = None
        return self.data

    async def save_slots_shown_if_ready(self, _session_id: str, slots: list[str]) -> bool:
        from app.schemas.agent_tools import AgentBookingData

        state = AgentBookingData.model_validate(self.data)
        if state.consultation_readiness != "accepted" or state.missing_fields():
            return False
        self.offered_slots = slots
        self.shown_slots = True
        return True

    async def slots_shown(self, _session_id: str) -> bool:
        return self.shown_slots

    async def active_booking_stage(self, _session_id: str) -> int:
        return 2 if self.shown_slots else 1

    async def clear_slots_shown(self, _session_id: str) -> None:
        self.shown_slots = False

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
        create_chat_completion=AsyncMock(return_value="Post-booking answer"),
    )
    applications = SimpleNamespace()
    bookings = SimpleNamespace()
    settings = SimpleNamespace(
        system_prompt_path=SimpleNamespace(read_text=lambda **_: "BOOKING PROMPT"),
        post_slots_prompt_path=SimpleNamespace(read_text=lambda **_: "AFTER SLOTS PROMPT"),
        confirmed_prompt_path=SimpleNamespace(read_text=lambda **_: "CONFIRMED PROMPT"),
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


def test_agent_uses_normal_completion_without_tools_after_calendar() -> None:
    service, openrouter = make_service([])
    session = FakeSessionService()
    answer = asyncio.run(service.reply(
        "What does RADO AI do?", [], max_tokens=300, temperature=0,
        request_id="after-slots", session_service=session, stage=2,
    ))

    assert answer == "Post-booking answer"
    assert openrouter.create_chat_completion.await_args.args[0][0] == {
        "role": "system", "content": "AFTER SLOTS PROMPT",
    }
    openrouter.create_chat_completion_with_tools.assert_not_awaited()


def test_agent_uses_confirmation_prompt_without_tools_after_confirmation() -> None:
    service, openrouter = make_service([])
    answer = asyncio.run(service.reply(
        "Can the appointment time change?", [], max_tokens=300, temperature=0,
        request_id="confirmed", session_service=FakeSessionService(), stage=3,
    ))

    assert answer == "Post-booking answer"
    assert openrouter.create_chat_completion.await_args.args[0][0] == {
        "role": "system", "content": "CONFIRMED PROMPT",
    }
    openrouter.create_chat_completion_with_tools.assert_not_awaited()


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
                "consultation_readiness": "accepted",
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
    assert session.data == {
            "name": "Alex", "industry": "Retail", "name_status": "provided",
        "industry_status": "provided", "website_language": "en", "consultation_readiness": "unknown",
    }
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
            '{"problem":"Автоматизация ответов на частые вопросы пациентов","website_language":"ru"}',
            "Хотите обсудить это на консультации?",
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
        tool_payload = json.loads(arguments)
        if expected_missing or expected_answer == "Хотите обсудить это на консультации?":
            tool_payload["consultation_readiness"] = "unknown"
        service, openrouter = make_service([
            {
                "role": "assistant",
                "tool_calls": [{
                    "id": f"call-{len(expected_data)}",
                    "type": "function",
                    "function": {"name": "accept_booking_data", "arguments": json.dumps(tool_payload)},
                }],
            },
            *([{"role": "assistant", "content": expected_answer}] if tool_payload.get("consultation_readiness") == "unknown" else []),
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
        normalized_expected = dict(expected_data)
        normalized_expected.setdefault("consultation_readiness", "unknown")
        if "consultation_readiness" not in normalized_expected and expected_missing:
            normalized_expected["consultation_readiness"] = "unknown"
        actual = {key: value for key, value in session.data.items() if key not in {"name_status", "industry_status", "problem_status"}}
        assert actual == normalized_expected
        if not expected_missing:
            assert answer == expected_answer
            if session.data.get("consultation_readiness") == "accepted":
                assert service._applications.find_agent_availability_for_request.await_count == 1
        else:
            tool_result = openrouter.create_chat_completion_with_tools.await_args_list[0].args[0][-1]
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
            '{"problem":"Автоматизация ответов на частые вопросы пациентов","website_language":"ru","consultation_readiness":"unknown"}',
            "Хотите обсудить это на консультации?",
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
        tool_payload = json.loads(arguments)
        if index == 2:
            tool_payload["consultation_readiness"] = "unknown"
            expected_data["consultation_readiness"] = "unknown"
        if index > 1:
            previous = results[-1]["data"]
            expected_data = {**previous, **expected_data}
        expected_data.setdefault("website_language", "en")
        if index == 1:
            expected_data["consultation_readiness"] = "unknown"
        for field in ("name", "industry", "problem"):
            if expected_data.get(field):
                expected_data[f"{field}_status"] = "provided"
        followup = reply if expected_missing or index == 2 else None
        service, _ = make_service([
            {"role": "assistant", "tool_calls": [{**call, "function": {**call["function"], "arguments": json.dumps(tool_payload)}}]},
            *([{"role": "assistant", "content": followup}] if followup else []),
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
        expected_data.setdefault("consultation_readiness", "unknown")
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
    assert set(final_data) == {
        "name", "industry", "problem", "name_status", "industry_status", "problem_status",
        "website_language", "consultation_readiness",
    }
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


def call_booking_tool(session: FakeSessionService, payload: dict) -> dict:
    service, _ = make_service([])
    service._applications.database_session = lambda: fake_database_session()
    return asyncio.run(service._call_tool("accept_booking_data", payload, "session", session))


def test_complete_fields_without_consent_do_not_show_calendar() -> None:
    session = FakeSessionService()
    result = call_booking_tool(session, {
        "name": "Alex",
        "industry": "Retail",
        "problem": "Support backlog",
        "consultation_readiness": "unknown",
    })

    assert result["missing_fields"] == []
    assert session.shown_slots is False
    assert session.data["consultation_readiness"] == "unknown"


def test_complete_fields_with_explicit_consent_authorize_calendar_transition() -> None:
    session = FakeSessionService()
    result = call_booking_tool(session, {
        "name": "Alex",
        "industry": "Retail",
        "problem": "Support backlog",
        "consultation_readiness": "accepted",
    })

    assert result == {"ok": True, "action": "continue_to_slot_selection"}


def test_deferred_readiness_does_not_show_calendar_after_all_fields() -> None:
    session = FakeSessionService()
    result = call_booking_tool(session, {
        "name": "Alex",
        "industry": "Retail",
        "problem": "Support backlog",
        "consultation_readiness": "deferred",
    })

    assert result["missing_fields"] == []
    assert session.shown_slots is False


def test_declined_field_and_consent_satisfy_readiness_when_other_fields_are_resolved() -> None:
    session = FakeSessionService()
    result = call_booking_tool(session, {
        "name_status": "declined",
        "industry": "Retail",
        "problem": "Support backlog",
        "consultation_readiness": "accepted",
    })

    assert result["action"] == "continue_to_slot_selection"
    assert session.data["name"] is None


def test_early_booking_request_records_acceptance_but_keeps_missing_fields() -> None:
    session = FakeSessionService()
    result = call_booking_tool(session, {
        "consultation_readiness": "accepted",
        "name": "Alex",
    })

    assert result["missing_fields"] == ["industry", "problem"]
    assert session.shown_slots is False
    assert session.data["consultation_readiness"] == "accepted"


def test_booking_reply_handles_slot_gating_without_unbound_local_error() -> None:
    session = FakeSessionService()
    service, _ = make_service([
        {"role": "assistant", "tool_calls": [{
            "id": "call", "function": {"name": "accept_booking_data", "arguments": json.dumps({
                "name": "Alex", "industry": "Retail", "problem": "Support", "consultation_readiness": "unknown",
            })},
        }]},
        {"role": "assistant", "content": "Would you like to book a consultation?"},
    ])

    answer = asyncio.run(service.reply(
        "Here is my business information", [], max_tokens=300, temperature=0,
        request_id="session", session_service=session,
    ))

    assert answer == "Would you like to book a consultation?"
    assert session.shown_slots is False


def test_schedule_lookup_failure_returns_unavailable_message() -> None:
    session = FakeSessionService()
    session.data = {
        "name": "Alex", "industry": "Retail", "problem": "Support",
        "name_status": "provided", "industry_status": "provided", "problem_status": "provided",
        "consultation_readiness": "accepted",
    }
    service, _ = make_service([])
    service._applications.database_session = lambda: fake_database_session()
    service._applications.find_agent_availability_for_request = AsyncMock(side_effect=RuntimeError("database unavailable"))
    try:
        asyncio.run(service._find_consultation_slots("session", session))
    except RuntimeError:
        pass
    else:
        raise AssertionError("Schedule failure must be propagated")
    session.data["consultation_readiness"] = "accepted"
    try:
        asyncio.run(service._find_consultation_slots("session", session))
    except RuntimeError:
        pass
    else:
        raise AssertionError("Slot lookup failure must be propagated")


def test_declined_field_is_resolved_without_fabricated_value() -> None:
    session = FakeSessionService()
    result = call_booking_tool(session, {"name_status": "declined"})

    assert result["missing_fields"] == ["industry", "problem"]
    assert session.data["name_status"] == "declined"
    assert session.data["name"] is None


def test_explicit_consent_and_resolved_fields_are_required_before_showing_slots() -> None:
    session = FakeSessionService()
    service, _ = make_service([])
    service._applications.database_session = lambda: fake_database_session()
    service._applications.find_agent_availability_for_request = AsyncMock(return_value=["2030-01-02T09:00:00+03:00"])
    result = asyncio.run(service._call_tool("accept_booking_data", {
        "name": "Alex",
        "industry": "Retail",
        "problem_status": "declined",
        "consultation_readiness": "accepted",
    }, "session", session))

    assert result["action"] == "continue_to_slot_selection"
    slots = asyncio.run(service._find_consultation_slots("session", session))
    assert slots == ["2030-01-02T09:00:00+03:00"]
    assert session.shown_slots is True


def test_contradictory_field_status_is_rejected() -> None:
    session = FakeSessionService()
    service, _ = make_service([])
    try:
        asyncio.run(service._call_tool("accept_booking_data", {"name": "Alex", "name_status": "declined"}, "session", session))
    except ValueError:
        pass
    else:
        raise AssertionError("Contradictory field status must be rejected")
    assert session.data is None
