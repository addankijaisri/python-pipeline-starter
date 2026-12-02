import pandas as pd
from load_with_rejects import validate

def test_empty_created_goes_to_rejects():
    row = pd.Series({
        "TICKET_ID": "TEST_EMPTY_DATE",
        "CREATED": "",
        "CLOSED": "",
        "ISSUE": "NO INTERNET",
    })
    code, detail, created, closed = validate(row)
    assert code == "CREATED_MISSING"
    assert detail is not None
    assert "CREATED is empty" in detail
    assert created is None
