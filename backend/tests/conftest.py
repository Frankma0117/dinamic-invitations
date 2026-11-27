"""Temporary data dir and Wompi test keys: must be set before the app is imported."""
import os
import sys
import tempfile
from pathlib import Path

_tmp = tempfile.mkdtemp(prefix="inv-test-")
os.environ["DATA_DIR"] = _tmp
os.environ["WOMPI_PUBLIC_KEY"] = "pub_test_x"
os.environ["WOMPI_INTEGRITY_SECRET"] = "test_integrity_x"
os.environ["WOMPI_EVENTS_SECRET"] = "test_events_x"
os.environ["PAY_WHATSAPP"] = "573001112233"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
