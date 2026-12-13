import datetime

import pytest

from todoist_tui.domain.day_load import LoadLevel, day_loads, load_level
from todoist_tui.domain.due import Due
from todoist_tui.domain.priority import Priority
from todoist_tui.domain.task import Task, TaskId

_MONDAY = datetime.date(2026, 12, 14)
_TUESDAY = datetime.date(2026, 12, 15)


def _task(
    task_id: str, due: datetime.date | None, parent_id: str | None = None
) -> Task:
    return Task(
        id=TaskId(task_id),
        content=task_id,
        priority=Priority.P4,
        due=Due(due) if due else None,
        project_id="p",
        parent_id=parent_id,
    )


def test_counts_tasks_per_due_date() -> None:
    tasks = [_task("a", _MONDAY), _task("b", _MONDAY), _task("c", _TUESDAY)]
    assert day_loads(tasks) == {_MONDAY: 2, _TUESDAY: 1}


def test_skips_undated_tasks_and_subtasks() -> None:
    tasks = [_task("a", None), _task("b", _MONDAY, parent_id="x")]
    assert day_loads(tasks) == {}


def test_excluded_tasks_do_not_count() -> None:
    # the tasks being rescheduled must not weigh on the day they are leaving
    tasks = [_task("a", _MONDAY), _task("b", _MONDAY)]
    assert day_loads(tasks, excluding={TaskId("a")}) == {_MONDAY: 1}


@pytest.mark.parametrize(
    ("count", "level"),
    [
        (0, LoadLevel.FREE),
        (1, LoadLevel.LIGHT),
        (3, LoadLevel.LIGHT),
        (4, LoadLevel.BUSY),
        (7, LoadLevel.BUSY),
        (8, LoadLevel.HEAVY),
    ],
)
def test_load_level_bands(count: int, level: LoadLevel) -> None:
    assert load_level(count) is level
