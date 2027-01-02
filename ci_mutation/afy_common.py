"""What plan.py and summary.py share."""
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
TOOL = REPO / 'ci_mutation'


def app_of(path):
    return path.split('/')[0]
