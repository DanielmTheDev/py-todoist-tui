import datetime

import pytest
from textual.app import App
from textual.widgets import Static

from todoist_tui.tui.screens.day_picker import DayPickerScreen

_TODAY = datetime.date(2026, 12, 13)


class _Host(App[None]):
    def __init__(self, start: datetime.date, loads: dict[datetime.date, int]) -> None:
        super().__init__()
        self._start = start
        self._loads = loads
        self.results: list[datetime.date | None] = []

    def on_mount(self) -> None:
        self.push_screen(
            DayPickerScreen(_TODAY, self._start, self._loads), self.results.append
        )


async def _pick(*keys: str, start: datetime.date = _TODAY) -> datetime.date | None:
    host = _Host(start, {})
    async with host.run_test() as pilot:
        await pilot.pause()
        for key in keys:
            await pilot.press(key)
        await pilot.pause()
    (result,) = host.results
    return result


@pytest.mark.anyio
async def test_enter_picks_the_day_under_the_cursor() -> None:
    assert await _pick("l", "j", "enter") == datetime.date(2026, 12, 21)


@pytest.mark.anyio
async def test_cursor_opens_on_the_given_day() -> None:
    start = datetime.date(2027, 1, 5)
    assert await _pick("enter", start=start) == start


@pytest.mark.anyio
async def test_brackets_step_whole_months() -> None:
    assert await _pick("]", "enter") == datetime.date(2027, 1, 13)


@pytest.mark.anyio
async def test_t_jumps_back_to_today() -> None:
    assert await _pick("]", "]", "t", "enter") == _TODAY


@pytest.mark.anyio
async def test_escape_cancels() -> None:
    assert await _pick("l", "escape") is None


@pytest.mark.anyio
async def test_shows_the_month_and_the_highlighted_day_load() -> None:
    host = _Host(_TODAY, {_TODAY: 3})
    async with host.run_test() as pilot:
        await pilot.pause()
        rendered = str(host.screen.query_one("#calendar", Static).render())
        assert "Go to day — December 2026" in rendered
        assert "Sun 13 Dec · 3 tasks" in rendered
