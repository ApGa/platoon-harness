"""Budgets: limits, reservations, reconciliation, labels, and the overshoot bound."""

import asyncio
from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from platoon_harness.kernel import Kernel, ManualClock
from platoon_harness.primitives import PRIMITIVES, Budgets, Deliveries

from .support import end_turn, grant, of_type, refusal, report, result_of, send, settle_effects, spawn, start_turn


async def set_budget(kernel, **fields: Any) -> None:
    result_of(await kernel.submit(kernel.runtime, "budget.set", fields))


def limit(kernel, unit: str, scope: str = "shared") -> dict[str, Any]:
    rows = result_of(kernel.query(kernel.runtime, "budget.status", {}))
    return next(row for row in rows if row["unit"] == unit and row["scope"] == scope)


async def wake(kernel, name: str) -> dict[str, Any] | None:
    """Queue something for an agent and start its turn, as the courier would."""
    await send(kernel, kernel.runtime, f"@{name}", "go")
    return result_of(await kernel.submit(kernel.runtime, "delivery.offer", {"agent": name}))


async def fail_next_handover(kernel) -> None:
    effect = result_of(kernel.query(kernel.runtime, "effect.ready", {"kind": "deliver"}))[0]
    attempt = result_of(await kernel.submit(kernel.runtime, "effect.start", {"id": effect["id"]}))
    args = {"id": effect["id"], "attempt": attempt, "error": "the pipe broke"}
    result_of(await kernel.submit(kernel.runtime, "effect.fail", args))


async def test_a_turn_nobody_measured_is_charged_its_estimate_and_a_unit_with_none_has_no_amount(kernel):
    await spawn(kernel, "bob", goal="")
    await set_budget(kernel, limits={"tokens": 1000}, estimate={"tokens": 100})
    await wake(kernel, "bob")
    await start_turn(kernel, "bob")
    await end_turn(kernel, "bob")

    usage = result_of(kernel.query(kernel.runtime, "session.ending", {}))["usage"]

    assert usage["tokens"] == {"amount": 100, "label": "estimated", "unmeasured": 1}
    assert usage["usd"] == {"amount": None, "label": "unavailable", "unmeasured": 1}
    assert limit(kernel, "tokens")["spent"] == 100


async def test_what_the_runtime_counts_is_no_provider_s_word(kernel):
    await spawn(kernel, "bob", goal="")
    await set_budget(kernel, limits={"agents": 5, "turns": 5})
    await spawn(kernel, "eve", goal="")
    await wake(kernel, "bob")
    await start_turn(kernel, "bob")
    await end_turn(kernel, "bob")

    usage = result_of(kernel.query(kernel.runtime, "session.ending", {}))["usage"]

    assert usage["turns"] == {"amount": 1.0, "label": "counted", "unmeasured": 0}
    assert limit(kernel, "agents")["label"] == "counted"


async def test_a_driver_cannot_claim_a_count(kernel):
    await spawn(kernel, "bob", goal="")

    args = {"agent": "bob", "report": {"type": "usage", "tokens": 1, "label": "counted"}}
    assert refusal(await kernel.submit(kernel.runtime, "agent.report", args)).code == "invalid"


async def test_a_lost_turn_is_a_turn_counted_and_tokens_unmeasured(kernel):
    await spawn(kernel, "bob", goal="")
    await set_budget(kernel, limits={"tokens": 1000}, estimate={"tokens": 100})
    await wake(kernel, "bob")
    await start_turn(kernel, "bob")

    result_of(await kernel.recover())

    usage = result_of(kernel.query(kernel.runtime, "session.ending", {}))["usage"]
    assert usage["turns"] == {"amount": 1.0, "label": "counted", "unmeasured": 0}
    assert usage["tokens"] == {"amount": 100, "label": "estimated", "unmeasured": 1}


async def test_a_wake_reserves_an_estimate(kernel):
    await spawn(kernel, "bob")
    await set_budget(kernel, limits={"tokens": 1000}, estimate={"tokens": 100})

    await wake(kernel, "bob")

    assert limit(kernel, "tokens")["held"] == 100


async def test_turn_end_reconciles_the_estimate_to_what_was_measured(kernel):
    await spawn(kernel, "bob")
    await set_budget(kernel, limits={"tokens": 1000}, estimate={"tokens": 100})
    await wake(kernel, "bob")
    await start_turn(kernel, "bob")
    await report(kernel, "bob", "usage", tokens=40, label="provider")
    await report(kernel, "bob", "usage", tokens=30, label="provider")

    await end_turn(kernel, "bob")

    row = limit(kernel, "tokens")
    assert (row["spent"], row["held"], row["label"]) == (70, 0, "provider")


async def test_a_limit_past_its_reservation_refuses_the_wake_as_an_event(kernel):
    await spawn(kernel, "bob")
    await set_budget(kernel, limits={"tokens": 100}, estimate={"tokens": 150})

    assert await wake(kernel, "bob") is None

    refused = of_type(kernel, "wake.refused")[0]
    assert refused.data["why"] == "over_budget" and refused.data["detail"]["unit"] == "tokens"


async def test_a_refused_wake_is_shown_in_attention_until_the_budget_moves(kernel, ada):
    await spawn(kernel, "bob")
    await set_budget(kernel, limits={"turns": 1})
    await wake(kernel, "bob")
    await start_turn(kernel, "bob")
    await report(kernel, "bob", "usage", tokens=1, usd=0.1, label="provider")
    await end_turn(kernel, "bob")
    await wake(kernel, "bob")

    assert [row["kind"] for row in result_of(kernel.query(ada, "attention.list", {}))] == ["budget"]

    await set_budget(kernel, limits={"turns": 5})
    assert result_of(kernel.query(ada, "attention.list", {})) == []


async def test_limits_hold_per_role(kernel):
    await spawn(kernel, "lead", role="lead")
    await spawn(kernel, "bob")
    await set_budget(kernel, scope="role:worker", limits={"turns": 1})
    await wake(kernel, "bob")
    await start_turn(kernel, "bob")
    await end_turn(kernel, "bob")

    assert await wake(kernel, "bob") is None
    assert await wake(kernel, "lead") is not None


async def test_shared_and_role_limits_both_apply(kernel):
    await spawn(kernel, "bob")
    await set_budget(kernel, limits={"turns": 1})
    await set_budget(kernel, scope="role:worker", limits={"turns": 9})

    await wake(kernel, "bob")

    assert limit(kernel, "turns")["held"] == 1 and limit(kernel, "turns", "role:worker")["held"] == 1


async def test_ending_an_agent_returns_its_reservation(kernel, ada):
    await spawn(kernel, "bob")
    await set_budget(kernel, limits={"tokens": 1000}, estimate={"tokens": 100})
    await wake(kernel, "bob")

    result_of(await kernel.submit(ada, "agent.cancel", {"agent": "bob"}))

    assert limit(kernel, "tokens")["held"] == 0


async def test_a_turn_lost_to_a_crash_keeps_its_estimate_as_spent(kernel):
    await spawn(kernel, "bob")
    await set_budget(kernel, limits={"tokens": 1000}, estimate={"tokens": 100})
    await wake(kernel, "bob")
    await start_turn(kernel, "bob")

    await kernel.recover()

    row = limit(kernel, "tokens")
    assert (row["spent"], row["held"], row["label"], row["unmeasured"]) == (100, 0, "estimated", 1)


async def test_what_a_lost_turn_measured_is_charged_beneath_its_estimate(kernel):
    await spawn(kernel, "bob")
    await set_budget(kernel, limits={"tokens": 1000}, estimate={"tokens": 100})
    await wake(kernel, "bob")
    await start_turn(kernel, "bob")
    await report(kernel, "bob", "usage", tokens=40, label="provider")

    await kernel.recover()

    row = limit(kernel, "tokens")
    assert (row["spent"], row["label"], row["unmeasured"]) == (140, "estimated", 1)


async def test_a_tokens_or_usd_limit_with_no_estimate_is_refused(kernel):
    for unit in ("tokens", "usd"):
        outcome = await kernel.submit(kernel.runtime, "budget.set", {"limits": {unit: 1000}})
        assert (refusal(outcome).code, refusal(outcome).detail) == (
            "invalid",
            f"a {unit} limit needs an estimate in {unit}",
        )


async def test_partial_usage_of_a_lost_turn_does_not_leak_into_the_next(kernel):
    await spawn(kernel, "bob")
    await set_budget(kernel, limits={"tokens": 1000}, estimate={"tokens": 100})
    await wake(kernel, "bob")
    await start_turn(kernel, "bob")
    await report(kernel, "bob", "usage", tokens=40, label="provider")

    await kernel.recover()

    with kernel._reading() as db:
        assert Budgets(db).turn_usage("bob") == {}


async def test_a_failed_steer_leaves_the_running_turn_its_reservation(kernel):
    await spawn(kernel, "bob", role="steerer", ready={"boundaries": ["tool", "turn"]})
    await set_budget(kernel, limits={"turns": 9})
    await wake(kernel, "bob")
    await settle_effects(kernel, "bob")
    await start_turn(kernel, "bob")
    await wake(kernel, "bob")

    await fail_next_handover(kernel)

    assert limit(kernel, "turns")["held"] == 1
    await end_turn(kernel, "bob")
    assert limit(kernel, "turns")["spent"] == 1


async def test_a_failed_wake_returns_its_reservation(kernel):
    await spawn(kernel, "bob")
    await set_budget(kernel, limits={"turns": 9})
    await wake(kernel, "bob")
    assert limit(kernel, "turns")["held"] == 1

    await fail_next_handover(kernel)

    assert (limit(kernel, "turns")["held"], limit(kernel, "turns")["spent"]) == (0, 0)


async def test_a_failed_spawn_is_charged_nothing_and_blocks_nothing(kernel):
    await set_budget(kernel, limits={"tokens": 1000, "turns": 9}, estimate={"tokens": 100})
    args = {"name": "bob", "child_role": "worker", "goal": "x"}
    result_of(await kernel.submit(kernel.runtime, "agent.spawn", args))

    await report(kernel, "bob", "exited", reason="launch failed")

    row = limit(kernel, "tokens")
    assert (row["spent"], row["unmeasured"], limit(kernel, "turns")["spent"]) == (0, 0, 0)
    result_of(await kernel.submit(kernel.runtime, "agent.spawn", {**args, "name": "carol"}))


async def test_an_agent_ended_between_turns_is_charged_no_turn(kernel, ada):
    await spawn(kernel, "bob")
    await set_budget(kernel, limits={"tokens": 1000, "turns": 9}, estimate={"tokens": 100})
    await wake(kernel, "bob")

    result_of(await kernel.submit(ada, "agent.cancel", {"agent": "bob"}))

    assert (limit(kernel, "tokens")["unmeasured"], limit(kernel, "turns")["spent"]) == (0, 0)


async def test_exhausted_means_spent_and_never_merely_held(kernel):
    await spawn(kernel, "a")
    await spawn(kernel, "b")
    await set_budget(kernel, limits={"tokens": 100}, estimate={"tokens": 40})
    for name in ("a", "b"):
        await wake(kernel, name)
        await settle_effects(kernel, name)
        await start_turn(kernel, name)

    await report(kernel, "a", "usage", tokens=90, usd=0.0, label="provider")
    await end_turn(kernel, "a")

    assert result_of(kernel.query(kernel.runtime, "session.status", {}))["done"] is False


async def test_a_refused_wake_retries_when_a_failed_handover_returns_a_reservation(kernel):
    await spawn(kernel, "alice")
    await spawn(kernel, "bob")
    await set_budget(kernel, limits={"tokens": 100}, estimate={"tokens": 60})
    await wake(kernel, "alice")
    assert await wake(kernel, "bob") is None

    await fail_next_handover(kernel)

    assert "bob" in result_of(kernel.query(kernel.runtime, "delivery.ready", {}))["agents"]


async def test_a_refused_wake_retries_when_a_lost_turn_moves_the_budget(kernel):
    await spawn(kernel, "alice")
    await spawn(kernel, "bob")
    await set_budget(kernel, limits={"tokens": 1000}, estimate={"tokens": 700})
    await wake(kernel, "alice")
    await settle_effects(kernel, "alice")
    await start_turn(kernel, "alice")
    assert await wake(kernel, "bob") is None

    await kernel.recover()

    with kernel._reading() as db:
        assert Deliveries(db).blocked("bob") is None


async def test_measurements_carry_a_label_and_the_weakest_wins(kernel):
    await spawn(kernel, "bob")
    await set_budget(kernel, limits={"tokens": 1000}, estimate={"tokens": 100})
    await wake(kernel, "bob")
    await start_turn(kernel, "bob")
    await report(kernel, "bob", "usage", tokens=10, label="provider")
    await report(kernel, "bob", "usage", tokens=10, label="estimated")

    await end_turn(kernel, "bob")

    row = limit(kernel, "tokens")
    assert (row["spent"], row["label"]) == (20, "estimated")


async def test_a_turn_nobody_measured_leaves_its_session_to_go_on_under_its_limit(kernel):
    """An interrupt cuts a call short, which no harness measures. A live run stopped here."""
    await spawn(kernel, "bob")
    await set_budget(kernel, limits={"usd": 10.0}, estimate={"usd": 1.0})
    await wake(kernel, "bob")
    await start_turn(kernel, "bob")
    await report(kernel, "bob", "usage", label="unavailable")
    await end_turn(kernel, "bob", "interrupted")

    assert await wake(kernel, "bob") is not None
    assert of_type(kernel, "wake.refused") == []


async def test_over_budget_is_policy_and_unavailable_is_infrastructure(kernel):
    """Turns nobody could charge, as none had an estimate when they ran, leave a limit set after them with no amount
    to hold on, so it says what to do."""
    await spawn(kernel, "bob")
    await wake(kernel, "bob")
    await start_turn(kernel, "bob")
    await end_turn(kernel, "bob")
    await set_budget(kernel, limits={"tokens": 1000}, estimate={"tokens": 100})

    assert await wake(kernel, "bob") is None

    refused = of_type(kernel, "wake.refused")[-1]
    assert refused.data["why"] == "unavailable"
    assert refused.data["detail"]["scope"] == "shared" and refused.data["detail"]["unit"] == "tokens"
    assert "however high: remove it" in refused.data["detail"]["detail"]


async def test_what_was_measured_is_charged_beneath_the_estimate_when_a_call_of_the_turn_was_not(kernel):
    await spawn(kernel, "bob")
    await set_budget(kernel, limits={"tokens": 2_000_000, "usd": 10.0}, estimate={"tokens": 100, "usd": 1.0})
    await wake(kernel, "bob")
    await start_turn(kernel, "bob")
    await report(kernel, "bob", "usage", tokens=1_000_000, label="provider", scope="call")
    await report(kernel, "bob", "usage", label="unavailable", scope="call")
    await report(kernel, "bob", "usage", usd=5.0, label="estimated", scope="tree")

    await end_turn(kernel, "bob")

    tokens, usd = limit(kernel, "tokens"), limit(kernel, "usd")
    assert (tokens["spent"], tokens["label"], tokens["unmeasured"]) == (1_000_100, "estimated", 1)
    assert (usd["spent"], usd["label"], usd["unmeasured"]) == (6.0, "estimated", 1)


async def test_a_turn_measured_only_as_a_lower_bound_is_charged_its_estimate_on_top(kernel):
    """A bound is no measure of the whole turn, so the turn is charged as any nobody measured whole, and counted so."""
    await spawn(kernel, "bob")
    await set_budget(kernel, limits={"tokens": 1000}, estimate={"tokens": 100})
    await wake(kernel, "bob")
    await start_turn(kernel, "bob")
    await report(kernel, "bob", "usage", tokens=40, label="lower_bound")

    await end_turn(kernel, "bob")

    row = limit(kernel, "tokens")
    assert (row["spent"], row["label"], row["unmeasured"]) == (140, "estimated", 1)


async def test_a_turn_with_no_usage_report_is_unmeasured_and_not_free(kernel):
    await spawn(kernel, "bob")
    await set_budget(kernel, limits={"usd": 10.0}, estimate={"usd": 1.0})
    await wake(kernel, "bob")
    await start_turn(kernel, "bob")

    await end_turn(kernel, "bob")

    row = limit(kernel, "usd")
    assert (row["spent"], row["label"], row["unmeasured"]) == (1.0, "estimated", 1)


async def test_a_limit_in_a_unit_a_harness_never_measures_holds_on_its_estimates(kernel):
    await spawn(kernel, "bob")
    await set_budget(kernel, limits={"usd": 2.5}, estimate={"usd": 1.0})
    for turn in ("t1", "t2"):
        assert await wake(kernel, "bob") is not None
        await start_turn(kernel, "bob", turn)
        await end_turn(kernel, "bob")

    assert await wake(kernel, "bob") is None
    assert of_type(kernel, "wake.refused")[-1].data["detail"]["unit"] == "usd"


async def test_an_agent_cannot_spend_past_wall_time(kernel, clock):
    await spawn(kernel, "bob")
    await set_budget(kernel, limits={"wall": 60})

    clock.advance(60)

    assert await wake(kernel, "bob") is None
    assert of_type(kernel, "wake.refused")[-1].data["detail"]["unit"] == "wall"


async def test_the_time_spent_against_a_wall_limit_is_the_time_since_it_was_set(kernel, clock):
    await set_budget(kernel, limits={"wall": 60})

    clock.advance(25)

    row = limit(kernel, "wall")
    assert (row["spent"], row["label"], row["limit"]) == (25, "counted", 60)


@pytest.mark.parametrize("ending", ["session.close", "session.cancel"])
async def test_a_session_that_has_ended_spends_no_more_wall_time(kernel, clock, ending):
    """Its wall time is counted up to the stop that ended it, which a stop of an open session, resumable, is not."""
    await set_budget(kernel, limits={"wall": 60})
    clock.advance(10)
    result_of(await kernel.submit(kernel.runtime, "session.stop", {}))
    result_of(await kernel.submit(kernel.runtime, "runtime.start", {}))
    clock.advance(10)
    result_of(await kernel.submit(kernel.runtime, ending, {}))
    clock.advance(5)
    result_of(await kernel.submit(kernel.runtime, "session.stop", {}))

    clock.advance(3600)

    assert limit(kernel, "wall")["spent"] == 25


async def test_usage_unknown_is_not_zero(kernel):
    await spawn(kernel, "bob")

    rows = result_of(kernel.query(kernel.runtime, "view.watch", {"name": "roster"}))["rows"]

    assert rows[0]["usage"] == {}


async def test_budget_set_is_for_humans_and_programs(kernel):
    bob = await spawn(kernel, "bob")
    await kernel.submit(kernel.runtime, "grant.remove", {"who": "agent", "ops": "*", "on": "*"})

    assert refusal(await kernel.submit(bob, "budget.set", {"limits": {"turns": 9}})).code == "not_permitted"


turns = st.lists(st.tuples(st.integers(0, 3), st.integers(0, 500)), min_size=1, max_size=30)


@settings(max_examples=30, deadline=None)
@given(script=turns, cap=st.integers(100, 2000), estimate=st.integers(1, 300))
def test_overshoot_is_bounded_by_the_largest_turn_times_the_live_agents(
    tmp_path_factory, script, cap, estimate
) -> None:
    folder = tmp_path_factory.mktemp("budget") / "session"

    async def body() -> None:
        kernel = Kernel.open(folder, clock=ManualClock(1.0), extensions=PRIMITIVES)
        result_of(await kernel.submit(kernel.runtime, "session.open", {"roles": {"worker": {}}}))
        await grant(kernel, "agent")
        names = [f"a{index}" for index in range(4)]
        for name in names:
            await spawn(kernel, name)
        await set_budget(kernel, limits={"tokens": cap}, estimate={"tokens": estimate})
        running: set[str] = set()
        for index, cost in script:
            name = names[index]
            if name in running:
                await report(kernel, name, "usage", tokens=cost, label="provider")
                await end_turn(kernel, name)
                running.discard(name)
            elif await wake(kernel, name) is not None:
                await report(kernel, name, "turn.started", turn=f"t{kernel.head}")
                running.add(name)
        for name in sorted(running):
            await report(kernel, name, "usage", tokens=500, label="provider")
            await end_turn(kernel, name)
        spent = result_of(kernel.query(kernel.runtime, "budget.status", {}))[0]["spent"]
        assert spent <= cap + 500 * len(names)
        kernel.close()

    asyncio.run(body())


async def test_a_wall_limit_that_runs_out_tells_whoever_sleeps_on_the_journal(kernel, clock):
    await kernel.submit(kernel.runtime, "budget.set", {"limits": {"wall": 60}})
    due = result_of(kernel.query(kernel.runtime, "timer.next", {}))[0]
    assert due["due"] == clock.now() + 60

    clock.advance(60.0)
    result_of(await kernel.submit(kernel.runtime, "budget.lapse", {}))

    assert of_type(kernel, "budget.lapsed")[0].gist == "the wall budget ran out"
    assert result_of(kernel.query(kernel.runtime, "attention.list", {}))[-1]["kind"] == "budget"


async def test_a_wall_limit_that_runs_out_interrupts_every_agent_at_work(kernel, clock):
    for name in ("bob", "eve", "zed"):
        await spawn(kernel, name, goal="")
    await set_budget(kernel, limits={"wall": 60})
    for name in ("bob", "eve"):
        await wake(kernel, name)
        await start_turn(kernel, name)

    clock.advance(60.0)
    result_of(await kernel.submit(kernel.runtime, "budget.lapse", {}))

    ready = result_of(kernel.query(kernel.runtime, "effect.ready", {"kind": "interrupt"}))
    assert sorted(row["agent"] for row in ready) == ["bob", "eve"]
    assert [event.agent for event in of_type(kernel, "agent.ended")] == []


async def test_a_wall_limit_that_was_raised_does_not_lapse_early(kernel, clock):
    await kernel.submit(kernel.runtime, "budget.set", {"limits": {"wall": 60}})
    await kernel.submit(kernel.runtime, "budget.set", {"limits": {"wall": 600}})

    clock.advance(60.0)
    result_of(await kernel.submit(kernel.runtime, "budget.lapse", {}))

    assert of_type(kernel, "budget.lapsed") == []


async def test_a_stale_wall_timer_does_not_lapse_when_another_unit_ran_out(kernel, clock):
    await at_work(kernel, "bob")
    await set_budget(kernel, limits={"wall": 60, "turns": 1})
    await end_turn(kernel, "bob")
    await set_budget(kernel, limits={"wall": 600, "turns": 1})

    clock.advance(60.0)
    result_of(await kernel.submit(kernel.runtime, "budget.lapse", {}))

    assert of_type(kernel, "budget.lapsed") == []


async def at_work(kernel, *names: str, role: str = "worker") -> None:
    """Spawn agents of `role` and start a turn of each."""
    for name in names:
        await spawn(kernel, name, role=role, goal="")
        await wake(kernel, name)
        await start_turn(kernel, name)


async def model_call(kernel, name: str, call_id: str, purpose: str | None = None) -> None:
    await report(kernel, name, "model.call", call_id=call_id, purpose=purpose)


def calls_left(kernel) -> list[tuple[str, str, str]]:
    told = [event for event in of_type(kernel, "message.sent") if "model calls left" in event.gist]
    return [(event.stream, event.gist, event.data["delivery"]) for event in told]


async def test_a_calls_limit_spends_each_model_call_of_a_turn_as_it_is_reported(kernel):
    await set_budget(kernel, limits={"calls": 10})
    await at_work(kernel, "bob")

    await model_call(kernel, "bob", "c1")
    await model_call(kernel, "bob", "c2", purpose="compaction")
    await model_call(kernel, "bob", "c3")

    row = limit(kernel, "calls")
    assert (row["spent"], row["label"]) == (2, "counted")


async def test_agents_are_told_what_is_left_of_a_calls_limit_as_it_runs_down(kernel):
    await set_budget(kernel, limits={"calls": 8})
    await at_work(kernel, "bob", role="steerer")
    await spawn(kernel, "eve", goal="")

    for number in range(4):
        await model_call(kernel, "bob", f"c{number}")

    assert calls_left(kernel) == [
        ("inbox/bob", "This session has 6 of its 8 model calls left.", "steer"),
        ("inbox/eve", "This session has 6 of its 8 model calls left.", "next-turn"),
        ("inbox/bob", "This session has 4 of its 8 model calls left.", "steer"),
        ("inbox/eve", "This session has 4 of its 8 model calls left.", "next-turn"),
    ]


async def test_a_calls_limit_that_runs_out_interrupts_every_agent_at_work(kernel):
    await set_budget(kernel, limits={"calls": 2})
    await at_work(kernel, "bob", "eve")
    await spawn(kernel, "zed", goal="")

    await model_call(kernel, "bob", "c1")
    await model_call(kernel, "eve", "c2")

    ready = result_of(kernel.query(kernel.runtime, "effect.ready", {"kind": "interrupt"}))
    assert sorted(row["agent"] for row in ready) == ["bob", "eve"]
    assert of_type(kernel, "budget.lapsed")[0].gist == "the calls budget ran out"
    assert result_of(kernel.query(kernel.runtime, "attention.list", {}))[-1]["kind"] == "budget"


async def test_a_calls_limit_runs_out_once_however_many_calls_follow(kernel):
    await set_budget(kernel, limits={"calls": 1})
    await at_work(kernel, "bob")

    await model_call(kernel, "bob", "c1")
    await model_call(kernel, "bob", "c2")

    assert len(of_type(kernel, "budget.lapsed")) == 1
    assert limit(kernel, "calls")["spent"] == 2


async def test_a_spent_calls_limit_refuses_the_next_wake(kernel):
    await set_budget(kernel, limits={"calls": 1})
    await at_work(kernel, "bob")
    await model_call(kernel, "bob", "c1")
    await end_turn(kernel, "bob")

    assert await wake(kernel, "bob") is None
    assert of_type(kernel, "wake.refused")[-1].data["detail"]["unit"] == "calls"


async def test_a_role_s_calls_limit_covers_only_its_agents(kernel):
    await set_budget(kernel, scope="role:steerer", limits={"calls": 1})
    await at_work(kernel, "bob", role="steerer")
    await at_work(kernel, "eve")

    await model_call(kernel, "eve", "c1")
    await model_call(kernel, "bob", "c2")

    ready = result_of(kernel.query(kernel.runtime, "effect.ready", {"kind": "interrupt"}))
    assert [row["agent"] for row in ready] == ["bob"]
    assert [event.stream for event in of_type(kernel, "budget.lapsed")] == ["budget/role:steerer"]


async def test_session_status_says_how_many_calls_are_left_of_each_limit_over_its_caller(kernel):
    await set_budget(kernel, limits={"calls": 5})
    await set_budget(kernel, scope="role:steerer", limits={"calls": 3})
    bob = await spawn(kernel, "bob", role="steerer", goal="")
    eve = await spawn(kernel, "eve", goal="")
    await wake(kernel, "bob")
    await start_turn(kernel, "bob")
    await model_call(kernel, "bob", "c1")

    assert result_of(kernel.query(bob, "session.status", {}))["calls"] == {
        "shared": {"limit": 5, "left": 4},
        "role:steerer": {"limit": 3, "left": 2},
    }
    assert result_of(kernel.query(eve, "session.status", {}))["calls"] == {"shared": {"limit": 5, "left": 4}}


async def test_shared_and_role_calls_limits_running_out_together_stop_each_agent_once(kernel):
    await set_budget(kernel, limits={"calls": 1})
    await set_budget(kernel, scope="role:steerer", limits={"calls": 1})
    await at_work(kernel, "bob", role="steerer")

    await model_call(kernel, "bob", "c1")

    ready = result_of(kernel.query(kernel.runtime, "effect.ready", {"kind": "interrupt"}))
    assert [row["agent"] for row in ready] == ["bob"]
    assert [event.stream for event in of_type(kernel, "budget.lapsed")] == ["budget/shared", "budget/role:steerer"]


async def test_a_lapsed_shared_calls_limit_sends_no_role_rundown_notice(kernel):
    await set_budget(kernel, limits={"calls": 1})
    await set_budget(kernel, scope="role:steerer", limits={"calls": 4})
    await at_work(kernel, "bob", role="steerer")

    await model_call(kernel, "bob", "c1")

    assert calls_left(kernel) == []


async def test_a_lapsed_role_calls_limit_still_notifies_other_roles_of_shared_rundown(kernel):
    await set_budget(kernel, limits={"calls": 4})
    await set_budget(kernel, scope="role:steerer", limits={"calls": 1})
    await at_work(kernel, "bob", role="steerer")
    await at_work(kernel, "eve", role="worker")

    await model_call(kernel, "bob", "c1")

    assert calls_left(kernel) == [("inbox/eve", "This session has 3 of its 4 model calls left.", "next-turn")]


async def test_a_calls_notice_does_not_steer_a_spawning_agent(kernel):
    await set_budget(kernel, limits={"calls": 4})
    await at_work(kernel, "bob", role="steerer")
    result_of(await kernel.submit(kernel.runtime, "agent.spawn", {"name": "eve", "child_role": "steerer", "goal": ""}))

    await model_call(kernel, "bob", "c1")

    assert calls_left(kernel) == [
        ("inbox/bob", "This session has 3 of its 4 model calls left.", "steer"),
        ("inbox/eve", "This session has 3 of its 4 model calls left.", "next-turn"),
    ]


async def test_a_steered_calls_notice_reaches_a_full_inbox(kernel):
    await set_budget(kernel, limits={"calls": 4})
    alice = await spawn(kernel, "alice")
    await at_work(kernel, "bob", role="cramped_steerer")
    result_of(await kernel.submit(alice, "message.send", {"to": "@bob", "gist": "m0"}))
    assert (await kernel.submit(alice, "message.send", {"to": "@bob", "gist": "m1"})).refusal.code == "queue_full"

    await model_call(kernel, "bob", "c1")

    assert calls_left(kernel) == [
        ("inbox/alice", "This session has 3 of its 4 model calls left.", "next-turn"),
        ("inbox/bob", "This session has 3 of its 4 model calls left.", "steer"),
    ]


async def test_lowering_a_calls_limit_to_what_is_already_spent_lapses_at_once(kernel):
    await set_budget(kernel, limits={"calls": 10})
    await at_work(kernel, "bob", "eve")
    await model_call(kernel, "bob", "c1")
    await model_call(kernel, "bob", "c2")

    await set_budget(kernel, limits={"calls": 2})
    await set_budget(kernel, limits={"calls": 2, "turns": 50})

    ready = result_of(kernel.query(kernel.runtime, "effect.ready", {"kind": "interrupt"}))
    assert sorted(row["agent"] for row in ready) == ["bob", "eve"]
    assert [event.stream for event in of_type(kernel, "budget.lapsed")] == ["budget/shared"]


async def test_lowering_a_role_calls_limit_to_what_is_already_spent_interrupts_only_that_role(kernel):
    await set_budget(kernel, scope="role:steerer", limits={"calls": 10})
    await at_work(kernel, "bob", role="steerer")
    await at_work(kernel, "eve", role="worker")
    await model_call(kernel, "bob", "c1")

    await set_budget(kernel, scope="role:steerer", limits={"calls": 1})

    ready = result_of(kernel.query(kernel.runtime, "effect.ready", {"kind": "interrupt"}))
    assert [row["agent"] for row in ready] == ["bob"]
    assert [event.stream for event in of_type(kernel, "budget.lapsed")] == ["budget/role:steerer"]
