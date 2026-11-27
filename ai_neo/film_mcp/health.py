"""Observe transport health without masking a successful billable response."""

from contextlib import contextmanager
import logging
import sqlite3
from .config import FilmMCPError


def record_health(store, owner_id, company_id, error=None):
    try:
        store.record_film_health(owner_id, company_id, error)
    except sqlite3.Error:
        logging.getLogger(__name__).warning('Could not persist Film Studio connection health')


@contextmanager
def observe_connection(store, owner_id, company_id):
    try:
        yield
    except (FilmMCPError, OSError, ValueError) as error:
        record_health(store, owner_id, company_id, error)
        if isinstance(error, FilmMCPError):
            raise
        raise FilmMCPError('Film Studio không phản hồi hoặc trả dữ liệu không hợp lệ.') from error
    else:
        record_health(store, owner_id, company_id)
