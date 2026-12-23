"""The inbox cleanup by category (plan phase 4, § 7, D-088, D-089): the simulation writes nothing,
the approval freezes it, the execution writes only what was approved in batches of at most 20, and
a batch can be undone. Scripted Gmail answers and a model stub; nothing reaches Gmail (D-012)."""

from pathlib import Path
from typing import Any

import pytest
from support_cleanup import (
    GMAIL,
    PROMOTIONS,
    SOCIAL,
    UPDATES,
    Bench,
    Gmail,
    make_bench,
    page,
    pending_question,
    raw,
)

from jarvis.events.schema import PanelEvent
from jarvis.mail.cleanup import CleanupError
from jarvis.mail.cleanup_store import Category


def promotions_pages() -> dict[str, Any]:
    """60 promotions in two pages: msg0010 from an important sender (kept), msg0060 with the ESEN
    subject (labelled, never trashed). The other 58 go to the trash."""
    numbers = list(range(1, 61))
    first = [raw(n, labels=PROMOTIONS) for n in numbers[:50]]
    second = [raw(n, labels=PROMOTIONS) for n in numbers[50:]]
    first[9] = raw(10, labels=PROMOTIONS, sender="ana@uni.example.edu")
    second[9] = raw(60, labels=PROMOTIONS, subject="[ESEN-TEST] Oferta")
    return {"": page(first, "t1"), "t1": page(second)}


def updates_pages(first_size: int, second_size: int) -> dict[str, Any]:
    first = [raw(n, labels=UPDATES, subject="Tu factura") for n in range(1, first_size + 1)]
    start = first_size + 1
    second = [
        raw(n, labels=UPDATES, subject="Tu factura") for n in range(start, start + second_size)
    ]
    return {"": page(first, "t1"), "t1": page(second)}


def classes_for(numbers: range, klass: str) -> dict[str, str]:
    return {f"msg{n:04d}": klass for n in numbers}


def messages_of(answer: dict[str, Any]) -> list[dict[str, Any]]:
    return [thread["messages"][0] for thread in answer["threads"]]


def run_of(bench: Bench, category: Category) -> dict[str, Any]:
    """The panel entry of one category."""
    return next(run for run in bench.service.panel_data()["runs"] if run["category"] == category)


async def simulate(bench: Bench, category: Category) -> None:
    await bench.service.simulate(category)


@pytest.fixture
def promo(tmp_path: Path) -> Bench:
    return make_bench(tmp_path, Gmail(promotions_pages()))


async def test_simulating_promotions_splits_the_sixty_by_rule_and_category_with_no_write(
    promo: Bench,
) -> None:
    await simulate(promo, "promotions")

    run = run_of(promo, "promotions")
    assert run["status"] == "simulated"
    assert run["counts"] == {"trash": 58, "read": 0, "label": 1, "none": 1}
    assert promo.gmail.writes == []
    assert promo.model.calls == []


async def test_the_simulation_reads_pages_of_fifty_with_the_category_query(promo: Bench) -> None:
    await simulate(promo, "promotions")

    queries = [call.input for call in promo.gmail.reads]
    assert [q["pageSize"] for q in queries] == [50, 50]
    assert queries[1]["pageToken"] == "t1"
    query = str(queries[0]["query"])
    assert "in:inbox is:unread category:promotions" in query
    assert "label:jarvis-test" in query


async def test_an_updates_run_pauses_on_quota_and_resumes_without_asking_again(
    tmp_path: Path,
) -> None:
    gmail = Gmail(updates_pages(25, 5))
    classes = classes_for(range(1, 31), "informational")
    # Quota is read before each model batch: fine for the first, 91 % before the second.
    bench = make_bench(tmp_path, gmail, classes=classes, quota=[10.0, 91.0, 10.0])

    await simulate(bench, "updates")
    paused = run_of(bench, "updates")
    assert (paused["status"], paused["pause_reason"]) == ("paused", "quota")
    assert bench.model.calls == [[f"msg{n:04d}" for n in range(1, 26)]]

    await simulate(bench, "updates")

    assert run_of(bench, "updates")["status"] == "simulated"
    # The resumed run asked the model only for the messages it had not decided.
    assert bench.model.calls[1] == [f"msg{n:04d}" for n in range(26, 31)]
    assert bench.gmail.writes == []


async def test_a_failed_page_pauses_and_retrying_it_decides_the_rest_once(tmp_path: Path) -> None:
    gmail = Gmail(promotions_pages())
    gmail.fail_reads.add("t1")
    bench = make_bench(tmp_path, gmail)

    await simulate(bench, "promotions")
    paused = run_of(bench, "promotions")
    assert (paused["status"], paused["pause_reason"]) == ("paused", "page_error")

    gmail.fail_reads.clear()
    await simulate(bench, "promotions")

    run = run_of(bench, "promotions")
    assert run["status"] == "simulated"
    assert sum(run["counts"].values()) == 60


async def test_a_doubtful_update_has_no_question_and_is_left_alone(tmp_path: Path) -> None:
    bench = make_bench(
        tmp_path,
        Gmail(updates_pages(2, 0)),
        classes=classes_for(range(1, 3), "doubtful"),
    )

    await simulate(bench, "updates")

    assert run_of(bench, "updates")["counts"]["none"] == 2
    assert bench.registry.pending_question_for("msg0001") is None


async def test_a_message_with_a_pending_question_is_never_written(tmp_path: Path) -> None:
    bench = make_bench(tmp_path, Gmail(promotions_pages()))
    pending_question(bench, "msg0002")

    await simulate(bench, "promotions")
    listing = bench.service.messages("promotions", action="none", offset=0, limit=50)
    assert "msg0002" in [item["id"] for item in listing["items"]]
    bench.service.approve("promotions")
    await bench.service.execute("promotions")

    assert "msg0002" not in bench.gmail.written_ids()


async def test_exclusions_and_approval_write_only_the_approved_messages(promo: Bench) -> None:
    await simulate(promo, "promotions")
    promo.service.exclude("promotions", ["msg0001", "msg0002"], True)
    promo.service.approve("promotions")
    # A message that arrives after the simulation is not approved, so it is never written.
    first = messages_of(promo.gmail.pages[""])
    promo.gmail.pages[""] = page([raw(999), *first], "t1")

    await promo.service.execute("promotions")

    written = promo.gmail.written_ids()
    assert "msg0001" not in written and "msg0002" not in written
    assert "msg0999" not in written
    assert all(size <= 20 for size in promo.gmail.batch_sizes)
    assert sum(promo.gmail.batch_sizes) == len(written) == 57
    run = run_of(promo, "promotions")
    assert run["status"] == "executed"
    assert run["results"]["done"] == 57


async def test_a_message_read_meanwhile_is_skipped_and_counted_as_gone(promo: Bench) -> None:
    await simulate(promo, "promotions")
    promo.service.approve("promotions")
    kept = [m for m in messages_of(promo.gmail.pages[""]) if m["id"] != "msg0005"]
    promo.gmail.pages[""] = page(kept, "t1")

    await promo.service.execute("promotions")

    assert run_of(promo, "promotions")["results"]["gone"] == 1
    assert "msg0005" not in promo.gmail.written_ids()


async def test_a_failed_write_is_noted_and_never_repeated(promo: Bench) -> None:
    promo.gmail.fail_writes.add("msg0003")
    await simulate(promo, "promotions")
    promo.service.approve("promotions")

    await promo.service.execute("promotions")

    assert "msg0003" not in promo.gmail.written_ids()
    assert run_of(promo, "promotions")["results"]["failed"] == 1


async def test_quota_pauses_the_execution_between_batches_and_resume_writes_each_once(
    tmp_path: Path,
) -> None:
    gmail = Gmail(promotions_pages())
    # Quota is read before each write batch: two batches fine, the third at 91 %.
    bench = make_bench(tmp_path, gmail, quota=[10.0, 10.0, 91.0, 10.0])
    await simulate(bench, "promotions")
    bench.service.approve("promotions")

    await bench.service.execute("promotions")
    paused = run_of(bench, "promotions")
    assert (paused["status"], paused["phase"], paused["pause_reason"]) == (
        "paused",
        "execute",
        "quota",
    )
    assert len(gmail.writes) == 40

    await bench.service.execute("promotions")

    assert run_of(bench, "promotions")["status"] == "executed"
    written = gmail.written_ids()
    assert len(written) == len(set(written)) == 59


async def test_a_batch_is_recorded_and_its_trashes_can_be_undone(promo: Bench) -> None:
    await simulate(promo, "promotions")
    promo.service.approve("promotions")
    await promo.service.execute("promotions")
    batch = run_of(promo, "promotions")["batches"][0]
    assert batch["changes"] == 20
    rows = promo.conn.execute(
        "SELECT DISTINCT description, mail_reason FROM actions WHERE batch_id = ?",
        (batch["batch_id"],),
    ).fetchall()
    assert [tuple(row) for row in rows] == [("Moved to trash", "Promotions")]

    await promo.service.undo(batch["batch_id"])

    names = [call.name for request in promo.undo.requests for call in request.exact_calls]
    assert names.count(GMAIL + "untrash_message") == 20
    assert all(request.undo for request in promo.undo.requests)
    assert run_of(promo, "promotions")["batches"][0]["status"] == "undone"


async def test_production_without_mail_released_refuses_the_execution_and_calls_nothing(
    tmp_path: Path,
) -> None:
    bench = make_bench(
        tmp_path,
        Gmail(promotions_pages()),
        writes_allowed=False,
        profile="production",
    )
    await simulate(bench, "promotions")
    bench.service.approve("promotions")

    with pytest.raises(CleanupError) as refused:
        bench.service.check_execute("promotions")
    await bench.service.execute("promotions")

    assert refused.value.code == "mail_not_released"
    assert bench.gmail.writes == []


async def test_approve_and_execute_need_their_states(promo: Bench) -> None:
    with pytest.raises(CleanupError) as no_run:
        promo.service.approve("promotions")
    with pytest.raises(CleanupError) as not_approved:
        promo.service.check_execute("promotions")

    assert no_run.value.code == "invalid_state"
    assert not_approved.value.code == "invalid_state"


async def test_the_simulation_publishes_the_cleanup_panel(promo: Bench) -> None:
    await simulate(promo, "promotions")

    panels = [
        event.payload.data
        for event in promo.events
        if isinstance(event, PanelEvent) and event.payload.panel == "mail_cleanup"
    ]
    assert panels
    assert panels[-1]["runs"][0]["status"] == "simulated"


async def test_social_is_informational_and_marked_read_without_the_model(tmp_path: Path) -> None:
    social = [raw(n, labels=SOCIAL, subject="Te etiquetó") for n in range(1, 4)]
    bench = make_bench(tmp_path, Gmail({"": page(social)}))

    await simulate(bench, "social")

    assert run_of(bench, "social")["counts"]["read"] == 3
    assert bench.model.calls == []
