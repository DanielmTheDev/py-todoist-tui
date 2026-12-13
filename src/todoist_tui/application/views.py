import asyncio
import datetime
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field, replace

from todoist_tui.domain.arrange import Arrangement, Field
from todoist_tui.domain.deadline import Deadline
from todoist_tui.domain.due import Due
from todoist_tui.domain.filter import Filter
from todoist_tui.domain.priority import Priority
from todoist_tui.domain.project import Project
from todoist_tui.domain.reminder import Reminder
from todoist_tui.domain.repository import TaskRepository
from todoist_tui.domain.search import SearchTerm, parse_search
from todoist_tui.domain.section import Section, sections_by_project
from todoist_tui.domain.task import UNSET_DAY_ORDER, Task, TaskId
from todoist_tui.domain.tree import with_descendants


@dataclass(frozen=True, slots=True)
class TaskRow:
    """A task ready to render: project resolved to its name.

    `matched` is False for a row the view's query did not return — it is here only
    as the subtask of one that did, so it neither counts towards the view nor is
    subject to its membership rule.
    """

    id: TaskId
    content: str
    priority: Priority
    due: Due | None
    project_name: str | None
    project_id: str | None = None
    section_id: str | None = None
    section_name: str | None = None
    section_order: int = 0
    labels: tuple[str, ...] = ()
    description: str = ""
    deadline: Deadline | None = None
    parent_id: str | None = None
    child_order: int = 0
    day_order: int = UNSET_DAY_ORDER
    reminders: tuple[Reminder, ...] = ()
    note_count: int = 0
    matched: bool = True


@dataclass(frozen=True, slots=True)
class View:
    """A named list of tasks and how to fetch it from the repository.

    `key` is a stable identity used to persist this view's arrangement and folds.
    `keeps` client-side tests whether a (possibly just-edited) row still belongs
    in this view, so an edit can drop the row without waiting for a resync. None
    when membership is fixed (Inbox) or only the server can decide (saved filters).
    """

    title: str
    key: str
    fetch: Callable[[TaskRepository], Awaitable[list[Task]]]
    keeps: Callable[[TaskRow, datetime.date], bool] | None = None
    # applied until the user saves an arrangement for this view
    default_arrangement: Arrangement = field(default_factory=Arrangement)
    # the project every task here belongs to, when the view has one — where a
    # task added to an empty view lands. None means "no one project".
    project_id: str | None = None
    # True where the view mixes projects, so `child_order` — a place among
    # siblings — cannot order it and Todoist's day order does instead.
    day_ordered: bool = False
    # the section group the cursor opens on when this view was reached by picking
    # a section. The key stays the project's, so arrangement, folds and jump
    # slots are shared with it — a section is a place, not a view of its own.
    land_section: str | None = None


def _due_today(row: TaskRow, today: datetime.date) -> bool:
    # mirrors FilterQuery("today"): a task belongs to Today iff due on `today`
    return row.due is not None and row.due.date == today


_SEARCH_PREFIX = "search:"

TODAY = View(
    "Today", "today", lambda repo: repo.today(), keeps=_due_today, day_ordered=True
)
INBOX = View("Inbox", "inbox", lambda repo: repo.inbox())
# not a browsable view: the pool a picker chooses from, straight off the snapshot
ALL = View("All", "all", lambda repo: repo.all_tasks())


_DAY_PREFIX = "day:"


def day_view(day: datetime.date) -> View:
    """One calendar day's tasks, like Today but for any date — for planning ahead."""

    async def due_that_day(repo: TaskRepository) -> list[Task]:
        return [t for t in await repo.all_tasks() if t.due and t.due.date == day]

    return View(
        f"{day:%a %d %b}",
        f"{_DAY_PREFIX}{day.isoformat()}",
        due_that_day,
        keeps=lambda row, _today: row.due is not None and row.due.date == day,
        day_ordered=True,
    )


def day_in(key: str) -> datetime.date | None:
    """The date a day view's key names, or None for any other view."""
    if not key.startswith(_DAY_PREFIX):
        return None
    try:
        return datetime.date.fromisoformat(key[len(_DAY_PREFIX) :])
    except ValueError:  # a hand-edited or corrupt stored key
        return None


def filter_view(f: Filter) -> View:
    """A view backed by a saved filter, evaluated server-side by its query."""
    return View(
        f.name,
        f"filter:{f.id}",
        lambda repo: repo.filtered(f.query),
        day_ordered=True,
    )


def search_view(term: SearchTerm) -> View:
    """A view of every task matching free text, evaluated server-side.

    Unlike a saved filter, membership *is* reproducible locally, so an edit that
    cannot change what the term matches keeps its row instead of flickering out.
    """
    return View(
        f"Search: {term.text}",
        f"{_SEARCH_PREFIX}{term.text}",
        lambda repo: repo.filtered(term.query),
        keeps=lambda row, _today: term.matches(row.content, row.description),
        day_ordered=True,
    )


def project_view(p: Project) -> View:
    """A view of one project's tasks; a move drops the row without a resync."""
    return View(
        p.name,
        f"project:{p.id}",
        lambda repo: repo.by_project(p.id),
        keeps=lambda row, _today: row.project_id == p.id,
        default_arrangement=Arrangement(group_by=(Field.SECTION,)),  # like Todoist
        project_id=p.id,
    )


def section_view(project: Project, section: Section) -> View:
    """The project view, opened at one of its sections."""
    return replace(
        project_view(project),
        title=f"{project.name} / {section.name}",
        land_section=section.name,
    )


def all_views(
    projects: list[Project], filters: list[Filter], sections: list[Section]
) -> list[View]:
    """Every view the Views screen lists, in order.

    Saved filters lead, then each project followed by its sections; Today and
    Inbox come last because they already have keys of their own. The Inbox
    project is skipped, INBOX covers it — its sections go with it.
    """
    by_project = sections_by_project(sections)
    return [
        *(filter_view(f) for f in filters),
        *(
            view
            for p in projects
            if not p.is_inbox
            for view in (
                project_view(p),
                *(section_view(p, s) for s in by_project.get(p.id, [])),
            )
        ),
        TODAY,
        INBOX,
    ]


def view_from_key(
    key: str, projects: list[Project], filters: list[Filter]
) -> View | None:
    """Rebuild the View a stored key names, or None if its target is gone.

    Inverse of the `View.key` the factories above emit. `None` lets the caller
    fall back (e.g. to TODAY) when a saved project/filter has since vanished.
    """
    if key == TODAY.key:
        return TODAY
    if key == INBOX.key:
        return INBOX
    if key.startswith("project:"):
        target = key[len("project:") :]
        project = next((p for p in projects if p.id == target), None)
        return project_view(project) if project is not None else None
    if key.startswith("filter:"):
        target = key[len("filter:") :]
        found = next((f for f in filters if f.id == target), None)
        return filter_view(found) if found is not None else None
    term = _term_in(key)
    if term is not None:
        return search_view(term)
    day = day_in(key)
    return day_view(day) if day is not None else None


def query_for_key(key: str, filters: list[Filter]) -> str | None:
    """The server-side query a stored key's view re-runs to stay live, if any.

    Companion to `view_from_key`, so knowledge of the key format stays here.
    """
    term = _term_in(key)
    if term is not None:
        return term.query
    return next((f.query for f in filters if f"filter:{f.id}" == key), None)


def _term_in(key: str) -> SearchTerm | None:
    """The search term a key carries, or None — including when a hand-edited or
    stale key carries one the API would reject."""
    if not key.startswith(_SEARCH_PREFIX):
        return None
    term = parse_search(key[len(_SEARCH_PREFIX) :])
    return term if isinstance(term, SearchTerm) else None


def prune(rows: list[TaskRow], leaving: Callable[[TaskRow], bool]) -> list[TaskRow]:
    """Drop the view's own rows `leaving` marks, and the subtasks they carried.

    A pulled-in row is not a member, so `leaving` never decides its fate: it stays
    exactly as long as the task it hangs under does.
    """
    result = [row for row in rows if not (row.matched and leaving(row))]
    while True:  # a departing parent takes its subtree, however deep, with it
        present = {str(row.id) for row in result}
        kept = [row for row in result if row.matched or row.parent_id in present]
        if len(kept) == len(result):
            return kept
        result = kept


def with_subtrees(rows: list[TaskRow], ids: set[str]) -> set[str]:
    """`ids` plus every row beneath them — Todoist closes a subtree with its root."""
    result = set(ids)
    while True:  # a subtask's own subtasks come along too, however deep
        grown = result | {str(r.id) for r in rows if r.parent_id in result}
        if grown == result:  # a parent cycle would otherwise never settle
            return result
        result = grown


async def load_view(repo: TaskRepository, view: View) -> list[TaskRow]:
    matches, pool, projects, sections, reminders = await asyncio.gather(
        view.fetch(repo),
        repo.all_tasks(),
        repo.projects(),
        repo.sections(),
        repo.reminders(),
    )
    # a query returns only what matches it, so a match's subtasks come from the pool
    tasks, pulled_in = with_descendants(matches, pool)
    names = {project.id: project.name for project in projects}
    sections_by_id = {section.id: section for section in sections}
    reminders_by_item: dict[str, list[Reminder]] = {}
    for reminder in reminders:
        reminders_by_item.setdefault(reminder.item_id, []).append(reminder)
    return [
        TaskRow(
            id=task.id,
            content=task.content,
            priority=task.priority,
            due=task.due,
            project_name=names.get(task.project_id),
            project_id=task.project_id,
            section_id=task.section_id,
            section_name=(
                sections_by_id[task.section_id].name
                if task.section_id and task.section_id in sections_by_id
                else None
            ),
            section_order=(
                sections_by_id[task.section_id].order
                if task.section_id and task.section_id in sections_by_id
                else 0
            ),
            labels=task.labels,
            description=task.description,
            deadline=task.deadline,
            parent_id=task.parent_id,
            child_order=task.child_order,
            day_order=task.day_order,
            reminders=tuple(reminders_by_item.get(str(task.id), ())),
            note_count=task.note_count,
            matched=task.id not in pulled_in,
        )
        for task in tasks
    ]
