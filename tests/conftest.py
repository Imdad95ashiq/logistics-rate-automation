import copy
import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.utils import load_config  # noqa: E402


@pytest.fixture
def config():
    return copy.deepcopy(load_config())


def rate(**over):
    """One raw record as the loader returns it."""
    row = {"contract_no": "0012345", "origin": "Hamburg", "destination": "Munich", "service": "Door-to-Port",
           "mode": "Truck", "container_type": "40HC", "depot": "DPT-HAM-01", "route_code": "R00001",
           "currency": "EUR", "rate_basis": "Per Container", "base_amount": 1000.0, "additional_charges": 100.0,
           "valid_from": "01.01.2027", "valid_to": "31.12.2027",
           "source_file": "test.xlsx", "source_sheet": "S1", "source_row": 8}
    row.update(over)
    return row


def frame(*rows):
    return pd.DataFrame(list(rows))
