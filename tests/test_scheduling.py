import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_nightly_wrapper_and_cron_template():
    script = ROOT / "scripts" / "eval_nightly.sh"
    cron = ROOT / "deploy" / "cron" / "eval-suite.crontab"
    assert script.exists() and cron.exists()
    subprocess.run(["bash", "-n", str(script)], check=True)
    assert "eval_suite.py" in script.read_text(encoding="utf-8")
    assert "eval_nightly.sh" in cron.read_text(encoding="utf-8")
    assert "EVAL_ALERT_WEBHOOK" in script.read_text(encoding="utf-8")
