import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
from calculator import add_numbers

def test_add():
    assert add_numbers(2, 3) == 5
    assert add_numbers(10, 20) == 30
