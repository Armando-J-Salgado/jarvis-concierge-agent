"""The reader of ``WebSearch`` results (plan phase 3, § 1.3 bis and § 6 step 3; D-069).

Only the structured ``{title, url}`` pairs inside the ``dict`` elements of ``results`` count. The
generated summary (a ``str`` element) is ignored, always. Fixtures use placeholder domains.
"""

from typing import Any

import pytest

from jarvis.tools.responses import MAX_TITLE_LENGTH, WebResult, web_search_results


def _ok(response: Any, *, limit: int) -> tuple[WebResult, ...]:
    found = web_search_results(response, limit=limit)
    assert found is not None
    return found


def _response(*results: Any) -> dict[str, Any]:
    return {
        "query": "tennis latest news December 2026",
        "durationSeconds": 1.2,
        "searchCount": 1,
        "results": list(results),
    }


def _block(*items: Any) -> dict[str, Any]:
    return {"tool_use_id": "srvtoolu_placeholder", "content": list(items)}


def _item(title: str, url: str) -> dict[str, str]:
    return {"title": title, "url": url}


def test_reads_title_url_and_source_without_www() -> None:
    response = _response(_block(_item("Open final", "https://www.example.com/tennis/open")))

    results = _ok(response, limit=3)

    assert results == (
        WebResult(
            title="Open final", url="https://www.example.com/tennis/open", source="example.com"
        ),
    )


def test_ignores_string_elements_even_when_they_hold_links() -> None:
    summary = "Summary with https://example.org/only-in-summary and a title"
    response = _response(summary, _block(_item("Real headline", "https://example.org/a")))

    results = _ok(response, limit=5)

    assert [result.title for result in results] == ["Real headline"]


def test_reads_every_dict_element_in_order() -> None:
    response = _response(
        _block(_item("First", "https://example.com/1")),
        "generated summary",
        _block(_item("Second", "https://example.org/2")),
    )

    results = _ok(response, limit=5)

    assert [result.title for result in results] == ["First", "Second"]
    assert [result.source for result in results] == ["example.com", "example.org"]


@pytest.mark.parametrize(
    "url",
    [
        "javascript:alert(1)",
        "data:text/html,<b>x</b>",
        "ftp://example.com/file",
        "https://",
        "https:///path-only",
        "example.com/no-scheme",
    ],
)
def test_drops_urls_that_are_not_http_or_have_no_host(url: str) -> None:
    response = _response(
        _block(_item("Bad link", url), _item("Good link", "https://example.com/ok"))
    )

    results = _ok(response, limit=5)

    assert [result.title for result in results] == ["Good link"]


def test_drops_duplicate_urls() -> None:
    response = _response(
        _block(_item("Same story", "https://example.com/story")),
        _block(_item("Same story again", "https://example.com/story")),
        _block(_item("Other story", "https://example.com/other")),
    )

    results = _ok(response, limit=5)

    assert [result.url for result in results] == [
        "https://example.com/story",
        "https://example.com/other",
    ]


@pytest.mark.parametrize("title", ["", "   ", "\n\t"])
def test_drops_empty_titles(title: str) -> None:
    response = _response(
        _block(_item(title, "https://example.com/x"), _item("Kept", "https://example.com/y"))
    )

    results = _ok(response, limit=5)

    assert [result.title for result in results] == ["Kept"]


def test_cuts_long_titles_to_200_characters() -> None:
    long_title = "a" * (MAX_TITLE_LENGTH + 50)
    response = _response(_block(_item(long_title, "https://example.com/long")))

    results = _ok(response, limit=3)

    assert len(results[0].title) == MAX_TITLE_LENGTH == 200


def test_collapses_line_breaks_and_keeps_markup_as_plain_text() -> None:
    response = _response(_block(_item("Line one\n\nline <b>two</b>", "https://example.com/t")))

    results = _ok(response, limit=3)

    assert results[0].title == "Line one line <b>two</b>"


def test_cuts_the_list_at_the_limit() -> None:
    items = [_item(f"Headline {n}", f"https://example.com/{n}") for n in range(6)]

    results = _ok(_response(_block(*items)), limit=3)

    assert [result.title for result in results] == ["Headline 0", "Headline 1", "Headline 2"]


def test_fewer_results_than_the_limit_are_all_returned() -> None:
    response = _response(_block(_item("Only one", "https://example.com/one")))

    results = _ok(response, limit=5)

    assert len(results) == 1


def test_a_response_with_no_structured_results_is_empty_not_unreadable() -> None:
    response = _response("only a generated summary")

    assert _ok(response, limit=3) == ()


def test_a_block_whose_content_is_not_a_list_is_skipped() -> None:
    response = _response(
        {"tool_use_id": "x", "content": "not a list"}, _block(_item("Ok", "https://example.com/ok"))
    )

    results = _ok(response, limit=3)

    assert [result.title for result in results] == ["Ok"]


@pytest.mark.parametrize(
    "response",
    [
        "plain text, not an object",
        None,
        ["a", "list"],
        {"query": "no results key"},
        {"query": "results is not a list", "results": {"title": "x"}},
    ],
)
def test_an_unexpected_shape_is_unreadable(response: Any) -> None:
    assert web_search_results(response, limit=3) is None


def test_never_raises_on_strange_items() -> None:
    response = _response(
        None, 7, {"content": [None, 3, {"title": 1, "url": "https://example.com"}]}
    )

    assert _ok(response, limit=3) == ()
