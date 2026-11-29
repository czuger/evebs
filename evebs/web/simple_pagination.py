from collections.abc import Iterator


class SimplePagination:
    """Pagination helper compatible with shared/pagination.html."""

    def __init__(self, page: int, per_page: int, total: int) -> None:
        """Build navigation state from an already counted result set.

        Args:
            page: Current one-based page number.
            per_page: Maximum rows displayed on one page.
            total: Total matching rows across all pages.
        """
        self.page = page
        self.per_page = per_page
        self.total = total
        self.pages = max(1, (total + per_page - 1) // per_page)
        self.has_prev = page > 1
        self.has_next = page < self.pages
        self.prev_num = page - 1
        self.next_num = page + 1

    def iter_pages(
        self, left_edge: int = 2, right_edge: int = 2,
        left_current: int = 2, right_current: int = 3,
    ) -> Iterator[int | None]:
        """Yield visible page numbers with a gap marker for skipped pages.

        Args:
            left_edge: Pages shown at the beginning.
            right_edge: Pages shown at the end.
            left_current: Pages shown before the current page.
            right_current: Size of the right-side window including the current page.

        Yields:
            Page numbers and None for each gap.
        """
        last = 0
        for num in range(1, self.pages + 1):
            if (num <= left_edge
                    or self.page - left_current - 1 < num < self.page + right_current
                    or num > self.pages - right_edge):
                if last + 1 != num:
                    yield None
                yield num
                last = num
