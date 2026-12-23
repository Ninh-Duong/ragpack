import pytest
from tally.ledger import Ledger


def test_totals_group_by_category():
    ledger = Ledger()
    ledger.add_entry(10, "Food")
    ledger.add_entry(5, "food")
    assert ledger.total_by_category() == {"food": 15}


def test_rejects_negative_amount():
    with pytest.raises(ValueError):
        Ledger().add_entry(-1, "food")
