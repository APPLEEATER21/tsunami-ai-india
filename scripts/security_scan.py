"""Run Bandit SAST + pip-audit and write a report."""

import subprocess  # nosec B404 - fixed local scanner commands only
import sys
import os

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def run(cmd):
    print("$", " ".join(cmd), flush=True)
    p = subprocess.run(cmd, cwd=BASE, capture_output=True, text=True)  # nosec B603 - fixed args
    print(p.stdout[-4000:])
    print(p.stderr[-2000:])
    return p.returncode


def main():
    rc1 = run([sys.executable, "-m", "bandit", "-r", ".", "-x",
               "./tests,./.github,./data,./__pycache__,./app/__pycache__,./models/__pycache__",
               "-f", "txt", "-o", "bandit_report.txt"])
    rc2 = run([sys.executable, "-m", "pip_audit", "-r", "requirements.txt"])
    print("\nReports: bandit_report.txt")
    return rc1 or rc2


if __name__ == "__main__":
    sys.exit(main())
