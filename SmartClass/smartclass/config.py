import sys
from pathlib import Path


APP_NAME = "SmartClass - Hệ thống quản lý lớp học thông minh"
APP_AUTHOR = "Lê Nắng"
if getattr(sys, "frozen", False):
    BASE_DIR = Path(sys.executable).resolve().parent
else:
    BASE_DIR = Path(__file__).resolve().parent.parent
DB_PATH = BASE_DIR / "smartclass.db"
CLASS_DATA_ROOT = BASE_DIR / "classes"
REPORTS_DIR = BASE_DIR / "reports"
EXCEL_REPORT_PATH = REPORTS_DIR / "smartclass_report.xlsx"

DEFAULT_SLEEP_THRESHOLD_SECONDS = 3
EXAM_SLEEP_THRESHOLD_SECONDS = 1
