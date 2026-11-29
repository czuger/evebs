"""Shared queries for the buy and sell order tables."""

import logging
import time
from types import SimpleNamespace

from sqlalchemy import bindparam, text

from evebs.core.config import PER_PAGE
from evebs.core.db import db
from evebs.core.models.tables.associations import user_blueprints
from evebs.core.models.tables.blueprint import Blueprint
from evebs.core.models.tables.industry_job import IndustryJob
from evebs.core.models.tables.user_asset import UserAsset
from evebs.core.models.tables.user_sale_order import UserSaleOrder
from evebs.web.utils import SimplePagination, active_job_item_sets


def load_order_page(
    sql: str,
    params: dict[str, int | float | list[int]],
    expanding_parameters: tuple[str, ...],
    page: int,
    logger: logging.Logger,
    log_prefix: str,
) -> tuple[list[SimpleNamespace], SimplePagination | None]:
    """Count and fetch a page of orders using the same filters for both queries.

    Args:
        sql: Ordered query for the matching orders.
        params: Values for the query's bind parameters.
        expanding_parameters: Parameters containing lists for SQL IN clauses.
        page: One-based page number requested by the user.
        logger: Logger for query timings.
        log_prefix: Route name attached to each timing event.

    Returns:
        Template-ready orders and pagination when any orders match.
    """
    bindings = [bindparam(name, expanding=True) for name in expanding_parameters]
    count_statement = text(f'SELECT COUNT(*) FROM ({sql}) t').bindparams(*bindings)
    page_statement = text(sql + ' LIMIT :limit OFFSET :offset').bindparams(*bindings)

    start = time.perf_counter()
    total = db.session.execute(count_statement, params).scalar() or 0
    logger.info(f'{log_prefix}.count_query', extra={
        'duration_ms': (time.perf_counter() - start) * 1000,
        'total': total,
    })

    start = time.perf_counter()
    page_params = {**params, 'limit': PER_PAGE, 'offset': (page - 1) * PER_PAGE}
    results = db.session.execute(page_statement, page_params).mappings().all()
    logger.info(f'{log_prefix}.main_query', extra={
        'duration_ms': (time.perf_counter() - start) * 1000,
        'n_rows': len(results),
    })

    rows = [SimpleNamespace(**result) for result in results]
    pagination = SimplePagination(page, PER_PAGE, total) if total else None
    return rows, pagination


def load_order_badges(
    user_id: int, logger: logging.Logger, log_prefix: str,
) -> dict[str, set[int]]:
    """Load the item IDs behind the ownership, stock, and activity badges.

    Args:
        user_id: Character whose assets, orders, and jobs are displayed.
        logger: Logger for query timings.
        log_prefix: Route name attached to the timing event.

    """
    start = time.perf_counter()
    potential_assets = (
        db.session.query(UserAsset.eve_item_id, UserAsset.potential_type)
        .filter(UserAsset.user_id == user_id, UserAsset.is_potential.is_(True))
        .all()
    )
    owned_blueprints = (
        db.session.query(Blueprint.produced_type_id)
        .join(user_blueprints, user_blueprints.c.blueprint_id == Blueprint.id)
        .filter(user_blueprints.c.user_id == user_id)
    )
    owned_bp_ids = {row.produced_type_id for row in owned_blueprints}
    logger.info(f'{log_prefix}.badge_queries', extra={
        'duration_ms': (time.perf_counter() - start) * 1000,
    })
    stock = (
        db.session.query(UserAsset.eve_item_id)
        .filter(UserAsset.user_id == user_id, UserAsset.is_potential.is_(False))
    )
    sales = db.session.query(UserSaleOrder.eve_item_id).filter_by(user_id=user_id)
    jobs = (
        db.session.query(IndustryJob.activity_id, IndustryJob.product_type_id, IndustryJob.blueprint_type_id)
        .filter(IndustryJob.user_id == user_id, IndustryJob.status.in_(('active', 'paused')))
        .all()
    )
    active_item_ids, copying_item_ids, inventing_item_ids = active_job_item_sets(jobs)
    return {
        'owned_bp_ids': owned_bp_ids,
        'potential_copy_ids': {row.eve_item_id for row in potential_assets if row.potential_type == 'copy'},
        'potential_invent_ids': {row.eve_item_id for row in potential_assets if row.potential_type == 'invent'},
        'potential_copy_invent_ids': {
            row.eve_item_id for row in potential_assets if row.potential_type == 'copy_invent'
        },
        'in_stock_item_ids': {row.eve_item_id for row in stock},
        'sale_order_item_ids': {row.eve_item_id for row in sales},
        'active_job_item_ids': active_item_ids,
        'copying_item_ids': copying_item_ids,
        'inventing_item_ids': inventing_item_ids,
    }
