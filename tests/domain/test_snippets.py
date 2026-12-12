from todoist_tui.domain.snippets import snippets


def test_inline_code_is_a_snippet() -> None:
    assert snippets("Run `uv run ruff format` before commit.") == ["uv run ruff format"]


def test_snippets_come_in_reading_order() -> None:
    assert snippets("`a` then `b`") == ["a", "b"]


def test_a_fenced_block_is_one_snippet_with_its_lines_kept() -> None:
    text = "Sync:\n```\ngit fetch\ngit rebase origin/main\n```\nthen `push`"

    assert snippets(text) == ["git fetch\ngit rebase origin/main", "push"]


def test_a_fence_s_language_tag_is_not_part_of_the_snippet() -> None:
    assert snippets("```bash\nls -la\n```") == ["ls -la"]


def test_a_fence_on_one_line_is_a_snippet() -> None:
    assert snippets("```make test```") == ["make test"]


def test_backticks_inside_a_fence_are_not_snippets_of_their_own() -> None:
    assert snippets("```\necho `date`\n```") == ["echo `date`"]


def test_a_lone_tick_and_an_empty_pair_are_ordinary_text() -> None:
    assert snippets("it`s fine") == []
    assert snippets("an empty `` pair") == []


def test_inline_code_does_not_span_lines() -> None:
    assert snippets("`half\nline`") == []


def test_a_longer_fence_closes_only_on_its_own_length() -> None:
    assert snippets("````\nls\n```\n````") == ["ls\n```"]


def test_inline_code_drops_its_padding_spaces() -> None:
    assert snippets("` ls `") == ["ls"]
