import datetime
from collections import Counter
from collections.abc import Collection, Iterable
from enum import Enum

from todoist_tui.domain.task import Task, TaskId


class LoadLevel(Enum):
    FREE = "free"
    LIGHT = "light"
    BUSY = "busy"
    HEAVY = "heavy"


# bands sized to the real account: most days carry 0-3 tasks, peaks 5-14
_BUSY_FROM = 4
_HEAVY_FROM = 8


def day_loads(
    tasks: Iterable[Task], excluding: Collection[TaskId] = ()
) -> dict[datetime.date, int]:
    """Open top-level tasks per due date. Subtasks ride with their parent, and a
    recurring task counts only on its next date."""
    return dict(
        Counter(
            task.due.date
            for task in tasks
            if task.due is not None
            and task.parent_id is None
            and task.id not in excluding
        )
    )


def load_level(count: int) -> LoadLevel:
    if count == 0:
        return LoadLevel.FREE
    if count < _BUSY_FROM:
        return LoadLevel.LIGHT
    if count < _HEAVY_FROM:
        return LoadLevel.BUSY
    return LoadLevel.HEAVY
