"""Unit tests for evebs/helpers.py."""
from datetime import datetime, timedelta

from flask import Flask
from flask_sqlalchemy import SQLAlchemy

from evebs.core.models import LastUpdate
from evebs.web.helpers import (
    _current_page,
    _to_small_number,
    meta_title,
    print_isk,
    print_pcent,
    print_volume,
    safe_multiply,
    show_last_update,
)


def test_matches_current_path(app: Flask) -> None:
    """Cover matches current path."""
    with app.test_request_context('/my-path'):
        assert _current_page('/my-path') is True
        assert _current_page('/other') is False


def test_to_small_number_none_returns_na() -> None:
    """Cover to small number none returns na."""
    assert _to_small_number(None) == 'N/D'


def test_to_small_number_inf_returns_na() -> None:
    """Cover to small number inf returns na."""
    assert _to_small_number(float('inf')) == 'N/D'


def test_billions_under_10() -> None:
    """Cover billions under 10."""
    assert _to_small_number(1_500_000_000) == '1.50B'


def test_billions_tens() -> None:
    """Cover billions tens."""
    assert _to_small_number(15_000_000_000) == '15.0B'


def test_billions_hundreds() -> None:
    """Cover billions hundreds."""
    assert _to_small_number(150_000_000_000) == '150B'


def test_millions_under_10() -> None:
    """Cover millions under 10."""
    assert _to_small_number(1_500_000) == '1.50M'


def test_millions_tens() -> None:
    """Cover millions tens."""
    assert _to_small_number(15_000_000) == '15.0M'


def test_millions_hundreds() -> None:
    """Cover millions hundreds."""
    assert _to_small_number(150_000_000) == '150M'


def test_thousands_under_10() -> None:
    """Cover thousands under 10."""
    assert _to_small_number(1_500) == '1.50K'


def test_thousands_tens() -> None:
    """Cover thousands tens."""
    assert _to_small_number(15_000) == '15.0K'


def test_thousands_hundreds() -> None:
    """Cover thousands hundreds."""
    assert _to_small_number(500_000) == '500K'


def test_small_under_10() -> None:
    """Cover small under 10."""
    assert _to_small_number(5.5) == '5.50'


def test_small_tens() -> None:
    """Cover small tens."""
    assert _to_small_number(55.5) == '55.5'


def test_small_hundreds() -> None:
    """Cover small hundreds."""
    assert _to_small_number(555) == '555'


def test_negative_millions() -> None:
    """Cover negative millions."""
    result = _to_small_number(-1_500_000)
    assert result == '-1.50M'


def test_print_isk_none_returns_na() -> None:
    """Cover print isk none returns na."""
    assert print_isk(None) == 'N/D'


def test_print_isk_inf_returns_na() -> None:
    """Cover print isk inf returns na."""
    assert print_isk(float('inf')) == 'N/D'


def test_print_isk_normal_value() -> None:
    """Cover print isk normal value."""
    assert print_isk(1_000_000) == '1.00M'


def test_print_pcent_none_returns_na() -> None:
    """Cover print pcent none returns na."""
    assert print_pcent(None) == 'N/D'


def test_multiply_true() -> None:
    """Cover multiply true."""
    assert print_pcent(0.15, multiply=True) == '15.00 %'


def test_multiply_false() -> None:
    """Cover multiply false."""
    assert print_pcent(15.0, multiply=False) == '15.00 %'


def test_print_volume_none_returns_na() -> None:
    """Cover print volume none returns na."""
    assert print_volume(None) == 'N/D'


def test_print_volume_normal_value() -> None:
    """Cover print volume normal value."""
    assert print_volume(1_000_000) == '1.00M'


def test_none_first_arg() -> None:
    """Cover none first arg."""
    assert safe_multiply(None, 10) == float('inf')


def test_none_second_arg() -> None:
    """Cover none second arg."""
    assert safe_multiply(10, None) == float('inf')


def test_both_none() -> None:
    """Cover both none."""
    assert safe_multiply(None, None) == float('inf')


def test_normal() -> None:
    """Cover normal."""
    assert safe_multiply(3, 4) == 12


def test_no_record_returns_empty(db: SQLAlchemy) -> None:
    """Cover the case with no record returns empty."""
    result = show_last_update('nonexistent_type')
    assert result == ''


def test_today(db: SQLAlchemy) -> None:
    """Cover today."""
    lu = LastUpdate(update_type='test_today', updated_at=datetime.utcnow())
    db.session.add(lu)
    db.session.commit()
    result = show_last_update('test_today')
    assert 'aujourd’hui' in result


def test_yesterday(db: SQLAlchemy) -> None:
    """Cover yesterday."""
    lu = LastUpdate(update_type='test_yesterday',
                    updated_at=datetime.utcnow() - timedelta(days=1))
    db.session.add(lu)
    db.session.commit()
    result = show_last_update('test_yesterday')
    assert 'hier' in result


def test_days_ago(db: SQLAlchemy) -> None:
    """Cover days ago."""
    lu = LastUpdate(update_type='test_daysago',
                    updated_at=datetime.utcnow() - timedelta(days=5))
    db.session.add(lu)
    db.session.commit()
    result = show_last_update('test_daysago')
    assert 'il y a 5 jours' in result


def test_with_title() -> None:
    """Cover with title."""
    result = meta_title('My Page')
    assert 'My Page' in result
    assert 'EVE Online' in result


def test_without_title() -> None:
    """Cover without title."""
    result = meta_title()
    assert 'EveBusinessServer' in result
    assert 'EVE Online' in result
