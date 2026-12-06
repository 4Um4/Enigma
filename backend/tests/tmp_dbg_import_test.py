import sys
import os


def test_dbg_data_import():
    print("DBG sys.path[0:6]=", sys.path[0:6])
    import data
    print("DBG data file:", getattr(data, "__file__", None))
    print("DBG data path:", list(getattr(data, "__path__", [])))
    import data.runtime_ports
    assert data.runtime_ports is not None
