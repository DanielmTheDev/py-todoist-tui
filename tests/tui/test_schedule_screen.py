import datetime
from collections.abc import Callable, Mapping

import pytest
from rich.text import Text
from textual.app import App
from textual.widgets import Input, Static

from todoist_tui.domain.day_load import LoadLevel
from todoist_tui.domain.deadline import Deadline
from todoist_tui.domain.due import Due, DueText
from todoist_tui.domain.schedule import Postpone
from todoist_tui.tui.screens.schedule import (
    DueResult,
    Kind,
    ScheduleScreen,
    deadline_start,
    rescheduled,
)
from todoist_tui.tui.screens.scrolling import ScrollBody
from todoist_tui.tui.theme import load_styles

_TUESDAY = datetime.date(2026, 7, 28)
_NOW = datetime.datetime(2026, 7, 28, 14, 27)


class _Host(App[None]):
    def __init__(
        self,
        today: datetime.date,
        on_result: Callable[[DueResult | None], None],
        current: datetime.date | None = None,
        current_time: datetime.time | None = None,
        kind: Kind = "due",
        allow_text: bool = False,
        current_text: str | None = None,
        now: datetime.datetime | None = None,
        loads: Mapping[datetime.date, int] | None = None,
    ) -> None:
        super().__init__()
        self._now = now
        self._loads = loads
        self._today = today
        self._on_result = on_result
        self._current = current
        self._current_time = current_time
        self._kind: Kind = kind
        self._allow_text = allow_text
        self._current_text = current_text

    def on_mount(self) -> None:
        self.push_screen(
            ScheduleScreen(
                self._today,
                self._current,
                self._current_time,
                self._kind,
                allow_text=self._allow_text,
                current_text=self._current_text,
                now=self._now,
                loads=self._loads,
            ),
            self._on_result,
        )


def _keys(text: str) -> list[str]:
    """Textual key names for typing `text` into a field."""
    return ["space" if character == " " else character for character in text]


async def _press(
    *keys: str,
    today: datetime.date = _TUESDAY,
    current: datetime.date | None = None,
    current_time: datetime.time | None = None,
    kind: Kind = "due",
    allow_text: bool = False,
    current_text: str | None = None,
    now: datetime.datetime | None = None,
) -> DueResult | None:
    results: list[DueResult | None] = []
    host = _Host(
        today,
        results.append,
        current,
        current_time,
        kind,
        allow_text,
        current_text,
        now,
    )
    async with host.run_test() as pilot:
        await pilot.pause()
        for key in keys:
            await pilot.press(key)
        await pilot.pause()
    (result,) = results
    return result


@pytest.mark.anyio
async def test_today_key_sets_today() -> None:
    assert await _press("t") == DueResult(Due(date=_TUESDAY))


@pytest.mark.anyio
async def test_tomorrow_key_sets_next_day() -> None:
    assert await _press("m") == DueResult(Due(date=datetime.date(2026, 7, 29)))


@pytest.mark.anyio
async def test_next_week_key_sets_coming_monday() -> None:
    assert await _press("w") == DueResult(Due(date=datetime.date(2026, 8, 3)))


@pytest.mark.anyio
async def test_weekend_key_sets_coming_saturday() -> None:
    assert await _press("e") == DueResult(Due(date=datetime.date(2026, 8, 1)))


@pytest.mark.anyio
async def test_clear_key_dismisses_with_none_due() -> None:
    assert await _press("x") == DueResult(None)


@pytest.mark.anyio
async def test_escape_cancels_with_none_result() -> None:
    assert await _press("escape") is None


@pytest.mark.anyio
async def test_enter_picks_the_cursor_which_starts_at_today() -> None:
    assert await _press("enter") == DueResult(Due(date=_TUESDAY))


@pytest.mark.anyio
async def test_cursor_starts_at_current_due_when_given() -> None:
    current = datetime.date(2026, 9, 10)
    assert await _press("enter", current=current) == DueResult(Due(date=current))


@pytest.mark.anyio
async def test_right_and_left_move_by_one_day() -> None:
    assert await _press("l", "enter") == DueResult(Due(date=datetime.date(2026, 7, 29)))
    assert await _press("h", "enter") == DueResult(Due(date=datetime.date(2026, 7, 27)))


@pytest.mark.anyio
async def test_down_and_up_move_by_one_week() -> None:
    assert await _press("j", "enter") == DueResult(Due(date=datetime.date(2026, 8, 4)))
    assert await _press("k", "enter") == DueResult(Due(date=datetime.date(2026, 7, 21)))


@pytest.mark.anyio
async def test_arrow_keys_move_like_hjkl() -> None:
    assert await _press("right", "enter") == DueResult(
        Due(date=datetime.date(2026, 7, 29))
    )
    assert await _press("left", "enter") == DueResult(
        Due(date=datetime.date(2026, 7, 27))
    )
    assert await _press("down", "enter") == DueResult(
        Due(date=datetime.date(2026, 8, 4))
    )
    assert await _press("up", "enter") == DueResult(
        Due(date=datetime.date(2026, 7, 21))
    )


@pytest.mark.anyio
async def test_bracket_keys_move_by_one_month() -> None:
    assert await _press("]", "enter") == DueResult(Due(date=datetime.date(2026, 8, 28)))
    assert await _press("[", "enter") == DueResult(Due(date=datetime.date(2026, 6, 28)))


@pytest.mark.anyio
async def test_month_step_clamps_to_shorter_month() -> None:
    result = await _press("]", "enter", current=datetime.date(2026, 1, 31))
    assert result == DueResult(Due(date=datetime.date(2026, 2, 28)))


@pytest.mark.anyio
async def test_typed_digits_set_time_on_enter() -> None:
    assert await _press("9", "3", "0", "enter") == DueResult(
        Due(date=_TUESDAY, time=datetime.time(9, 30))
    )


@pytest.mark.anyio
async def test_empty_time_buffer_stays_all_day() -> None:
    assert await _press("enter") == DueResult(Due(date=_TUESDAY))


@pytest.mark.anyio
async def test_backspace_edits_the_time_buffer() -> None:
    # 1430 -> backspace -> 143 (H:MM = 1:43)
    assert await _press("1", "4", "3", "0", "backspace", "enter") == DueResult(
        Due(date=_TUESDAY, time=datetime.time(1, 43))
    )


@pytest.mark.anyio
async def test_quick_key_ignores_typed_time() -> None:
    assert await _press("9", "3", "0", "t") == DueResult(Due(date=_TUESDAY))


@pytest.mark.anyio
async def test_r_removes_time_keeping_the_date() -> None:
    result = await _press(
        "9", "3", "0", "r", "enter", current=datetime.date(2026, 9, 10)
    )
    assert result == DueResult(Due(date=datetime.date(2026, 9, 10)))


@pytest.mark.anyio
async def test_r_clears_a_prefilled_time() -> None:
    result = await _press("r", "enter", current_time=datetime.time(9, 30))
    assert result == DueResult(Due(date=_TUESDAY))


@pytest.mark.anyio
async def test_current_time_prefills_the_buffer() -> None:
    # Pre-filled 09:30; enter without typing keeps it.
    result = await _press("enter", current_time=datetime.time(9, 30))
    assert result == DueResult(Due(date=_TUESDAY, time=datetime.time(9, 30)))


@pytest.mark.anyio
async def test_digit_overwrites_a_prefilled_time() -> None:
    # 0930 is a full buffer, so typing starts over instead of being dropped.
    result = await _press("8", "1", "5", "enter", current_time=datetime.time(9, 30))
    assert result == DueResult(Due(date=_TUESDAY, time=datetime.time(8, 15)))


@pytest.mark.anyio
async def test_fifth_digit_restarts_the_buffer() -> None:
    result = await _press("1", "4", "3", "0", "8", "enter")
    assert result == DueResult(Due(date=_TUESDAY, time=datetime.time(8, 0)))


@pytest.mark.anyio
async def test_invalid_time_keeps_modal_open_then_recovers() -> None:
    results: list[DueResult | None] = []
    host = _Host(_TUESDAY, results.append)
    async with host.run_test() as pilot:
        await pilot.pause()
        await pilot.press("2", "5", "enter")  # hour 25 -> invalid
        await pilot.pause()
        assert results == []  # not dismissed
        assert isinstance(host.screen, ScheduleScreen)
        rendered = str(host.screen.query_one("#schedule", Static).render())
        assert "25" in rendered  # buffer preserved, shown with an error
        await pilot.press("backspace", "backspace", "9", "enter")  # fix to 09:00
        await pilot.pause()
    assert results == [DueResult(Due(date=_TUESDAY, time=datetime.time(9, 0)))]


@pytest.mark.anyio
async def test_calendar_renders_the_cursor_month_label() -> None:
    results: list[DueResult | None] = []
    host = _Host(_TUESDAY, results.append)
    async with host.run_test() as pilot:
        await pilot.pause()
        rendered = str(host.screen.query_one("#schedule", Static).render())
        assert "July 2026" in rendered


@pytest.mark.anyio
async def test_deadline_mode_titles_and_hides_time() -> None:
    results: list[DueResult | None] = []
    host = _Host(_TUESDAY, results.append, kind="deadline")
    async with host.run_test() as pilot:
        await pilot.pause()
        rendered = str(host.screen.query_one("#schedule", Static).render())
        assert "Set deadline" in rendered
        assert "Time:" not in rendered
        assert "digits time" not in rendered


@pytest.mark.anyio
async def test_deadline_mode_ignores_typed_digits() -> None:
    # Digits would set a time in due mode; deadlines are date-only, so enter
    # yields the cursor date with no time.
    assert await _press("9", "3", "0", "enter", kind="deadline") == DueResult(
        Due(date=_TUESDAY)
    )


@pytest.mark.anyio
async def test_deadline_mode_quick_key_and_clear_still_work() -> None:
    assert await _press("t", kind="deadline") == DueResult(Due(date=_TUESDAY))
    assert await _press("x", kind="deadline") == DueResult(None)


@pytest.mark.anyio
async def test_deadline_mode_navigates_and_picks() -> None:
    assert await _press("l", "enter", kind="deadline") == DueResult(
        Due(date=datetime.date(2026, 7, 29))
    )


@pytest.mark.anyio
async def test_typed_text_dismisses_with_the_phrase_for_the_server_to_parse() -> None:
    result = await _press(
        "s", *_keys("every mon until Dec 31"), "enter", allow_text=True
    )

    assert result == DueResult(text="every mon until Dec 31")


@pytest.mark.anyio
async def test_quick_keys_still_work_while_the_text_field_is_unfocused() -> None:
    assert await _press("t", allow_text=True) == DueResult(Due(date=_TUESDAY))


@pytest.mark.anyio
async def test_escape_leaves_the_text_field_for_the_calendar() -> None:
    result = await _press(
        "s", "1", "escape", "0", "9", "3", "0", "enter", allow_text=True
    )

    assert result == DueResult(Due(date=_TUESDAY, time=datetime.time(9, 30)))


@pytest.mark.anyio
async def test_text_field_is_prefilled_with_the_current_rule() -> None:
    result = await _press("s", "enter", allow_text=True, current_text="every day")

    assert result == DueResult(text="every day")


@pytest.mark.anyio
async def test_blank_text_keeps_the_picker_open() -> None:
    results: list[DueResult | None] = []
    host = _Host(_TUESDAY, results.append, allow_text=True)
    async with host.run_test() as pilot:
        await pilot.pause()
        await pilot.press("s", "enter")
        await pilot.pause()

        assert results == []


@pytest.mark.anyio
async def test_no_text_field_when_text_is_not_allowed() -> None:
    host = _Host(_TUESDAY, lambda _result: None)
    async with host.run_test() as pilot:
        await pilot.pause()

        assert not host.screen.query(Input)


@pytest.mark.anyio
async def test_the_calendar_scrolls_on_a_short_terminal() -> None:
    host = _Host(_TUESDAY, lambda _result: None, allow_text=True)

    async with host.run_test(size=(80, 10)) as pilot:
        await pilot.pause()
        body = host.screen.query_one(ScrollBody)
        assert body.region.bottom <= 10
        assert body.max_scroll_y > 0

        await pilot.press("pagedown")
        await pilot.pause()
        assert body.scroll_y > 0

        await pilot.press("s")  # the phrase box is inside the body, so it comes
        await pilot.pause()  # into view instead of sitting off the bottom edge
        field = host.screen.query_one(Input)
        assert field.region.bottom <= 10
        assert host.screen.focused is field


def _postponed(minutes: int) -> DueResult:
    return DueResult(postpone=Postpone(datetime.timedelta(minutes=minutes), _NOW))


@pytest.mark.anyio
async def test_plus_climbs_the_postpone_ladder() -> None:
    assert await _press("plus", "plus", "enter", now=_NOW) == _postponed(30)


@pytest.mark.anyio
async def test_minus_steps_back_down_the_ladder() -> None:
    result = await _press("plus", "plus", "minus", "enter", now=_NOW)
    assert result == _postponed(15)


@pytest.mark.anyio
async def test_minus_to_zero_returns_to_the_calendar_pick() -> None:
    result = await _press("plus", "minus", "minus", "enter", now=_NOW)
    assert result == DueResult(Due(date=_TUESDAY))


@pytest.mark.anyio
async def test_plus_stops_at_the_top_of_the_ladder() -> None:
    result = await _press(*["plus"] * 20, "enter", now=_NOW)
    assert result == _postponed(480)


@pytest.mark.anyio
async def test_typing_a_time_drops_the_postpone() -> None:
    result = await _press("plus", "9", "enter", now=_NOW)
    assert result == DueResult(Due(date=_TUESDAY, time=datetime.time(9, 0)))


@pytest.mark.anyio
async def test_moving_the_calendar_drops_the_postpone() -> None:
    result = await _press("plus", "l", "enter", now=_NOW)
    assert result == DueResult(Due(date=datetime.date(2026, 7, 29)))


@pytest.mark.anyio
async def test_deadline_mode_ignores_plus() -> None:
    result = await _press("plus", "enter", kind="deadline", now=_NOW)
    assert result == DueResult(Due(date=_TUESDAY))


@pytest.mark.anyio
async def test_plus_without_a_clock_is_ignored() -> None:
    assert await _press("plus", "enter") == DueResult(Due(date=_TUESDAY))


@pytest.mark.anyio
async def test_postpone_previews_the_offset_and_landing_time() -> None:
    results: list[DueResult | None] = []
    host = _Host(_TUESDAY, results.append, now=_NOW)
    async with host.run_test() as pilot:
        await pilot.pause()
        assert "+/- in" in str(host.screen.query_one("#schedule", Static).render())
        await pilot.press("plus", "plus", "plus", "plus", "plus")
        await pilot.pause()
        rendered = str(host.screen.query_one("#schedule", Static).render())
        assert "in 1h30m" in rendered
        assert "→ 16:00 today" in rendered


@pytest.mark.anyio
async def test_postpone_preview_counts_from_the_tasks_future_time() -> None:
    results: list[DueResult | None] = []
    host = _Host(
        _TUESDAY,
        results.append,
        current=datetime.date(2026, 7, 29),
        current_time=datetime.time(9, 0),
        now=_NOW,
    )
    async with host.run_test() as pilot:
        await pilot.pause()
        await pilot.press("plus")
        await pilot.pause()
        rendered = str(host.screen.query_one("#schedule", Static).render())
        assert "→ 09:15 Wed 29 Jul" in rendered


def test_rescheduled_postpones_from_the_tasks_own_time() -> None:
    result = DueResult(postpone=Postpone(datetime.timedelta(hours=1), _NOW))
    current = Due(date=datetime.date(2026, 7, 28), time=datetime.time(18, 0))
    assert rescheduled(result, current) == Due(
        date=datetime.date(2026, 7, 28), time=datetime.time(19, 0)
    )


def test_rescheduled_postpones_a_typed_phrase_due_from_now() -> None:
    result = DueResult(postpone=Postpone(datetime.timedelta(hours=1), _NOW))
    assert rescheduled(result, DueText("tomorrow")) == Due(
        date=datetime.date(2026, 7, 28), time=datetime.time(15, 30)
    )


@pytest.mark.anyio
async def test_removing_or_erasing_the_time_drops_the_postpone() -> None:
    plain = DueResult(Due(date=_TUESDAY))
    assert await _press("plus", "r", "enter", now=_NOW) == plain
    assert await _press("plus", "backspace", "enter", now=_NOW) == plain


_AUG_5 = datetime.date(2026, 8, 5)


@pytest.mark.parametrize(
    ("deadline", "due", "expected"),
    [
        (Deadline(date=_AUG_5), Due(date=_TUESDAY), _AUG_5),  # deadline wins
        (None, Due(date=_AUG_5), _AUG_5),
        (None, DueText("every mon"), None),  # an unparsed phrase has no date
        (None, None, None),
    ],
)
def test_deadline_start_falls_back_to_the_due_date(
    deadline: Deadline | None,
    due: Due | DueText | None,
    expected: datetime.date | None,
) -> None:
    assert deadline_start(deadline, due) == expected


def _calendar_text(host: App[None]) -> Text:
    content = host.screen.query_one("#schedule", Static).content
    assert isinstance(content, Text)
    return content


@pytest.mark.anyio
async def test_loads_summarise_the_highlighted_day() -> None:
    loads = {_TUESDAY: 2, _TUESDAY + datetime.timedelta(days=2): 1}
    host = _Host(_TUESDAY, lambda _: None, loads=loads)
    async with host.run_test() as pilot:
        await pilot.pause()
        assert "Tue 28 Jul · 2 tasks" in _calendar_text(host).plain
        await pilot.press("l")
        assert "Wed 29 Jul · no tasks" in _calendar_text(host).plain
        await pilot.press("l")
        assert "Thu 30 Jul · 1 task" in _calendar_text(host).plain


@pytest.mark.anyio
async def test_without_loads_no_summary_line() -> None:
    host = _Host(_TUESDAY, lambda _: None)
    async with host.run_test() as pilot:
        await pilot.pause()
        assert "task" not in _calendar_text(host).plain


@pytest.mark.anyio
async def test_loads_tint_each_day_by_its_level() -> None:
    heavy_day = datetime.date(2026, 7, 14)
    host = _Host(_TUESDAY, lambda _: None, loads={heavy_day: 9})
    async with host.run_test() as pilot:
        await pilot.pause()
        text = _calendar_text(host)
        styles = load_styles(host.screen.query_one("#schedule", Static))

        def color_of(day: int) -> object:
            start = text.plain.index(f"{day:2d} ", text.plain.index("Mo Tu"))
            return text.get_style_at_offset(host.console, start).color

        assert color_of(14) == styles[LoadLevel.HEAVY].color
        assert color_of(15) == styles[LoadLevel.FREE].color


@pytest.mark.anyio
async def test_the_cursor_day_keeps_its_load_tint() -> None:
    host = _Host(_TUESDAY, lambda _: None, loads={_TUESDAY: 5})
    async with host.run_test() as pilot:
        await pilot.pause()
        text = _calendar_text(host)
        busy = load_styles(host.screen.query_one("#schedule", Static))[LoadLevel.BUSY]
        start = text.plain.index("28", text.plain.index("Mo Tu"))
        style = text.get_style_at_offset(host.console, start)
        assert style.color == busy.color
        assert style.reverse
