"""Copy the bundled trusted fixture into a new local campaign directory."""

from pathlib import Path
import shutil

from .core import Campaign
from .drivers import ScriptedDemoDriver
from .report import render_report


def run_demo(directory: Path) -> tuple[dict, Path]:
    directory = directory.resolve()
    directory.mkdir(parents=True, exist_ok=False)
    task = directory / "task"
    task.mkdir()
    fixtures = Path(__file__).parent / "fixtures"
    for name in ("task.json", "baseline.py", "search_evaluator.py", "final_evaluator.py"):
        shutil.copyfile(fixtures / name, task / name)
    campaign = Campaign.create(task / "task.json", directory / "run")
    campaign.run(ScriptedDemoDriver())
    state = campaign.finalize()
    return state, render_report(campaign)
