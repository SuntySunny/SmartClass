import html
import io
import json
import math
import random
import re
import shutil
import threading
import time
import unicodedata
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta
from pathlib import Path
import tkinter as tk
from tkinter import messagebox, ttk
from urllib import error, parse, request

try:
    import winsound
except ImportError:  # pragma: no cover - non-Windows fallback
    winsound = None

from smartclass.ai_rules import AIContext, answer_question, normalize_text
from smartclass.config import (
    APP_NAME,
    APP_AUTHOR,
    CLASS_DATA_ROOT,
    DB_PATH,
    DEFAULT_SLEEP_THRESHOLD_SECONDS,
    EXAM_SLEEP_THRESHOLD_SECONDS,
    EXCEL_REPORT_PATH,
)
from smartclass.database import Database
from smartclass.models import Student, StudentState


class SmartClassApp(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title(APP_NAME)
        self.geometry(self._initial_geometry())
        self.minsize(900, 620)

        self.db = Database(DB_PATH)
        self.exam_mode = tk.BooleanVar(value=False)
        self.random_window_enabled = tk.BooleanVar(value=False)
        self.db.set_setting("exam_mode", "0")
        self.countdown_minutes = tk.IntVar(
            value=int(self.db.get_setting("countdown_minutes", "30") or "30")
        )
        self.countdown_remaining = 0
        self.countdown_running = False
        self.countdown_after_id: str | None = None
        self.exam_alarm_after_id: str | None = None
        self.exam_alarm_active = False
        self.exam_timer_window = None
        self.exam_timer_label = None
        self.exam_timer_status = None
        self.camera_connected = False
        self.camera_capture = None
        self.camera_capture_backend = ""
        self.camera_after_id: str | None = None
        self.camera_photo = None
        self.face_detector = None
        self.profile_face_detector = None
        self.known_face_templates = None
        self.camera_connecting = False
        self.camera_scanning = False
        self.camera_connect_token = 0
        self.camera_frame_failures = 0
        self.camera_last_analysis_time = 0.0
        self.camera_last_tilt_analysis_time = 0.0
        self.camera_analysis_interval = 0.5
        self.camera_last_face_boxes: list[tuple[int, int, int, int]] = []
        self.camera_last_recognized: dict[tuple[int, int, int, int], object] = {}
        self.camera_source = tk.StringVar(value=self.db.get_setting("camera_source", "0") or "0")
        self.camera_backend_mode = tk.StringVar(value=self.db.get_setting("camera_backend_mode", "Auto") or "Auto")
        self.camera_devices: dict[str, str] = {}
        self.camera_device_backends: dict[str, str] = {}
        self.selected_camera_device = tk.StringVar()
        self.camera_class_filter = tk.StringVar(value="")
        self.tab_class_filter = tk.StringVar(value="")
        self.ui_language = tk.StringVar(value=self.db.get_setting("ui_language", "vi") or "vi")
        self.ui_font_px = tk.IntVar(value=int(self.db.get_setting("ui_font_px", "10") or "10"))
        self.settings_popover = None
        self.settings_popover_close_after_id: str | None = None
        self.closing = False
        self.random_wheel_items: list[Student] = []
        self.random_wheel_index = 0
        self.random_wheel_angle = 0.0
        self.random_spinning = False
        self.random_after_id: str | None = None
        self._selected_random_student: Student | None = None
        self.random_excluded_student_ids: set[int] = set()
        self.random_window = None
        self.random_window_canvas = None
        self.random_window_result = None
        self.random_window_status = None
        self._suppress_tab_guard = False
        self._last_allowed_tab_id = ""
        self._last_text_scale_mode: tuple[str, int] = ("", 0)
        self.selected_class_name = ""
        self.selected_student_id: int | None = None
        self.student_list_status = None
        self.student_preview_photo = None
        self.student_form_preview_photo = None
        self.pending_student_images: list[bytes] = []
        self.roster_sync_after_id: str | None = None
        self.last_roster_signature = self.db.get_setting("roster_signature", "")
        self._last_layout_mode: tuple[str, str, str] | None = None

        self._build_style()
        self._build_layout()
        self.migrate_file_images_to_sqlite()
        self.refresh_all()
        self.local_autosave("startup")
        self.protocol("WM_DELETE_WINDOW", self.on_close)

    def _initial_geometry(self) -> str:
        screen_w = self.winfo_screenwidth()
        screen_h = self.winfo_screenheight()
        width = min(1360, max(1040, screen_w - 100))
        height = min(940, max(760, screen_h - 100))
        return f"{width}x{height}"

    def _build_style(self) -> None:
        self.configure(bg="#eef2f7")
        style = ttk.Style(self)
        self.ui_style = style
        style.theme_use("clam")
        base_font = ("Segoe UI", 11)
        style.configure(".", font=base_font)
        style.configure("TFrame", background="#eef2f7")
        style.configure("Surface.TFrame", background="#eef2f7")
        style.configure("Header.TFrame", background="#0f172a")
        style.configure("Panel.TFrame", background="#ffffff", relief="flat", borderwidth=0)
        style.configure("TLabel", background="#eef2f7", foreground="#172033")
        style.configure("Panel.TLabel", background="#ffffff", foreground="#263244")
        style.configure("Title.TLabel", background="#0f172a", foreground="#f8fafc", font=("Segoe UI", 20, "bold"))
        style.configure("Header.TLabel", background="#ffffff", foreground="#0f172a", font=("Segoe UI", 14, "bold"))
        style.configure("Muted.TLabel", background="#ffffff", foreground="#64748b", font=("Segoe UI", 11))
        style.configure("Footer.TLabel", background="#eef2f7", foreground="#64748b", font=("Segoe UI", 11))

        style.configure(
            "TButton",
            background="#fbf3df",
            foreground="#3f3524",
            borderwidth=0,
            focusthickness=0,
            focuscolor="#fbf3df",
            padding=(14, 10),
            relief="flat",
        )
        button_layout = [
            (
                "Button.padding",
                {
                    "sticky": "nswe",
                    "children": [("Button.label", {"sticky": "nswe"})],
                },
            )
        ]
        style.layout("TButton", button_layout)
        style.layout("Primary.TButton", button_layout)
        style.layout("Danger.TButton", button_layout)
        style.layout("Success.TButton", button_layout)
        style.map(
            "TButton",
            background=[("active", "#f6e8c8"), ("pressed", "#ead7ad"), ("disabled", "#f8f1e3")],
            foreground=[("disabled", "#b8aa90")],
            relief=[("pressed", "flat"), ("!pressed", "flat")],
        )
        style.configure(
            "Primary.TButton",
            background="#fbf3df",
            foreground="#174ea6",
            borderwidth=0,
            focusthickness=0,
            focuscolor="#fbf3df",
            padding=(14, 10),
            relief="flat",
        )
        style.map(
            "Primary.TButton",
            background=[("active", "#f6e8c8"), ("pressed", "#ead7ad"), ("disabled", "#f8f1e3")],
            foreground=[("disabled", "#9bb4df")],
        )
        style.configure(
            "Danger.TButton",
            background="#fbf3df",
            foreground="#a21c1c",
            borderwidth=0,
            focusthickness=0,
            focuscolor="#fbf3df",
            padding=(14, 10),
            relief="flat",
        )
        style.map(
            "Danger.TButton",
            background=[("active", "#f6e8c8"), ("pressed", "#ead7ad"), ("disabled", "#f8f1e3")],
            foreground=[("disabled", "#d7a8a8")],
        )
        style.configure(
            "Success.TButton",
            background="#fbf3df",
            foreground="#166534",
            borderwidth=0,
            focusthickness=0,
            focuscolor="#fbf3df",
            padding=(14, 10),
            relief="flat",
        )
        style.map("Success.TButton", background=[("active", "#f6e8c8"), ("pressed", "#ead7ad")])

        style.configure(
            "TEntry",
            fieldbackground="#ffffff",
            foreground="#111827",
            bordercolor="#cbd5e1",
            lightcolor="#cbd5e1",
            darkcolor="#cbd5e1",
            padding=(9, 7),
        )
        style.map("TEntry", bordercolor=[("focus", "#2563eb")], lightcolor=[("focus", "#2563eb")])
        style.configure(
            "TCombobox",
            fieldbackground="#ffffff",
            background="#ffffff",
            foreground="#111827",
            bordercolor="#cbd5e1",
            lightcolor="#cbd5e1",
            darkcolor="#cbd5e1",
            padding=(9, 7),
            arrowsize=18,
        )
        style.map("TCombobox", bordercolor=[("focus", "#2563eb")], lightcolor=[("focus", "#2563eb")])
        style.configure("TCheckbutton", background="#ffffff", foreground="#263244", padding=(0, 6), font=base_font)
        style.map("TCheckbutton", background=[("active", "#ffffff")], foreground=[("active", "#0f172a")])

        style.configure(
            "Treeview",
            background="#ffffff",
            fieldbackground="#ffffff",
            foreground="#1f2937",
            borderwidth=0,
            rowheight=34,
            relief="flat",
        )
        style.map("Treeview", background=[("selected", "#dbeafe")], foreground=[("selected", "#0f172a")])
        style.configure(
            "Treeview.Heading",
            background="#f1f5f9",
            foreground="#334155",
            relief="flat",
            borderwidth=0,
            padding=(9, 8),
            font=("Segoe UI", 11, "bold"),
        )
        style.map("Treeview.Heading", background=[("active", "#e2e8f0")])
        style.configure("Dense.Treeview", rowheight=30)

        style.configure("TNotebook", background="#eef2f7", borderwidth=0, tabmargins=(0, 0, 0, 0))
        style.configure(
            "TNotebook.Tab",
            background="#e2e8f0",
            foreground="#475569",
            borderwidth=0,
            focusthickness=0,
            focuscolor="#e2e8f0",
            padding=(12, 10),
            relief="flat",
            expand=(0, 0, 0, 0),
            font=("Segoe UI", 10, "bold"),
        )
        tab_layout = [
            (
                "Notebook.tab",
                {
                    "sticky": "nswe",
                    "children": [
                        (
                            "Notebook.padding",
                            {
                                "side": "top",
                                "sticky": "nswe",
                                "children": [("Notebook.label", {"side": "top", "sticky": ""})],
                            },
                        )
                    ],
                },
            )
        ]
        style.layout("TNotebook.Tab", tab_layout)
        style.map(
            "TNotebook.Tab",
            background=[("selected", "#fbf3df"), ("active", "#f6e8c8"), ("pressed", "#f6e8c8")],
            foreground=[("selected", "#1f2937"), ("active", "#1f2937"), ("pressed", "#1f2937")],
            padding=[
                ("selected", (18, 12)),
                ("active", (18, 12)),
                ("pressed", (18, 12)),
                ("focus", (18, 12)),
                ("!selected", (18, 12)),
            ],
            expand=[
                ("selected", (0, 0, 0, 0)),
                ("active", (0, 0, 0, 0)),
                ("pressed", (0, 0, 0, 0)),
                ("focus", (0, 0, 0, 0)),
                ("!selected", (0, 0, 0, 0)),
            ],
            borderwidth=[
                ("selected", 0),
                ("active", 0),
                ("pressed", 0),
                ("focus", 0),
                ("!selected", 0),
            ],
            relief=[
                ("selected", "flat"),
                ("active", "flat"),
                ("pressed", "flat"),
                ("focus", "flat"),
                ("!selected", "flat"),
            ],
        )
        style.configure("Vertical.TScrollbar", background="#cbd5e1", troughcolor="#f1f5f9", borderwidth=0, arrowcolor="#64748b")
        style.configure("Horizontal.TScrollbar", background="#cbd5e1", troughcolor="#f1f5f9", borderwidth=0, arrowcolor="#64748b")

    def _build_layout(self) -> None:
        self._init_form_variables()

        header = ttk.Frame(self, style="Header.TFrame", padding=(26, 18))
        header.pack(fill="x")
        ttk.Label(header, text=APP_NAME, style="Title.TLabel").pack(side="left")
        header_actions = ttk.Frame(header, style="Header.TFrame")
        header_actions.pack(side="right", anchor="e")
        self.exam_badge = ttk.Label(
            header_actions,
            text="",
            background="#0f172a",
            foreground="#fbbf24",
            font=("Segoe UI", 11, "bold"),
        )
        self.exam_badge.pack(side="right", padx=(10, 0))
        self.settings_gear = ttk.Label(header_actions, text="⚙", style="Header.TLabel", cursor="hand2")
        self.settings_gear.pack(side="right")
        self.settings_gear.bind("<Enter>", lambda _event: self.show_settings_popover())
        self.settings_gear.bind("<Leave>", lambda _event: self.schedule_hide_settings_popover())
        header_actions.bind("<Enter>", lambda _event: self.cancel_hide_settings_popover())
        header_actions.bind("<Leave>", lambda _event: self.schedule_hide_settings_popover())

        self.tab_bar = ttk.Frame(self, style="Header.TFrame", padding=(14, 0, 14, 6))
        self.tab_bar.pack(fill="x")
        self.tab_class_label = ttk.Label(self.tab_bar, text="Lớp hiện tại", style="Header.TLabel")
        self.tab_class_label.pack(side="left")
        self.tab_class_combo = ttk.Combobox(self.tab_bar, textvariable=self.tab_class_filter, width=18, state="readonly")
        self.tab_class_combo.pack(side="right")
        self.tab_class_combo.bind("<<ComboboxSelected>>", self.on_tab_class_select)

        self.tabs = ttk.Notebook(self)
        self.tabs.pack(fill="both", expand=True, padx=14, pady=(8, 8))

        footer = ttk.Label(
            self,
            text=f"{APP_NAME} | Tác giả: {APP_AUTHOR}",
            style="Footer.TLabel",
            anchor="center",
        )
        footer.pack(fill="x", padx=14, pady=(0, 10))

        self.attendance_tab = self._scrollable_tab("Điểm danh", add_to_tabs=False)
        self.camera_tab = self._scrollable_tab("CAMERA")
        self.setting_tab = self._scrollable_tab("THÔNG TIN")
        self.subject_review_tab = self._scrollable_tab("NHẬN XÉT")
        self.exam_tab = self._scrollable_tab("CHẾ ĐỘ THI")
        self.random_tab = self._scrollable_tab("VÒNG QUAY")
        self.ai_tab = self._scrollable_tab("TRỢ LÝ")
        self.admin_tab = self._scrollable_tab("CÀI ĐẶT")

        self._build_camera_tab()
        self._build_attendance_tab()
        self._build_setting_tab()
        self._build_subject_review_tab()
        self._build_exam_tab()
        self._build_random_tab()
        self._build_ai_tab()
        self._build_admin_tab()
        self._disable_tab_scrolling(self.camera_tab)
        self._last_allowed_tab_id = self.tabs.select()
        self.tabs.bind("<<NotebookTabChanged>>", self.on_tab_changed)
        self.after_idle(lambda: self.on_tab_changed(None))
        self._apply_text_scale(self.winfo_width())
        self.bind("<Configure>", self._on_root_resize)

    def _init_form_variables(self) -> None:
        self.class_name = tk.StringVar()
        self.teacher_name = tk.StringVar()
        self.student_name = tk.StringVar()
        self.student_role = tk.StringVar()
        self.student_image = tk.StringVar()
        self.student_search = tk.StringVar()
        self.admin_password = tk.StringVar()
        self.admin_old_password = tk.StringVar()
        self.admin_new_password = tk.StringVar()
        self.subject_teacher = tk.StringVar()
        self.subject_name = tk.StringVar()
        self.subject_score = tk.StringVar()
        self.subject_absent = tk.StringVar()
        self.subject_session = tk.StringVar(value="Morning")
        self.subject_period_vars: list[tk.BooleanVar] = []

    def _on_root_resize(self, event: tk.Event) -> None:
        if event.widget is not self:
            return
        self._apply_text_scale(event.width)
        self._apply_responsive_layout(event.width)

    def _apply_text_scale(self, width: int) -> None:
        font_px = max(8, min(14, int(self.ui_font_px.get() or 10)))
        if width < 1060:
            mode = "compact"
            scale = 0.92
            button_pad, entry_pad, tab_pad = (10, 7), (7, 5), (8, 8)
            tab_scale, tree_row, dense_row, heading_scale = 0.92, 29, 25, 0.92
        elif width < 1240:
            mode = "medium"
            scale = 1.0
            button_pad, entry_pad, tab_pad = (12, 8), (8, 6), (10, 9)
            tab_scale, tree_row, dense_row, heading_scale = 1.0, 32, 28, 1.0
        else:
            mode = "wide"
            scale = 1.08
            button_pad, entry_pad, tab_pad = (14, 10), (9, 7), (12, 10)
            tab_scale, tree_row, dense_row, heading_scale = 1.08, 34, 30, 1.08
        scale_key = (mode, font_px)
        if scale_key == self._last_text_scale_mode:
            return
        self._last_text_scale_mode = scale_key

        style = getattr(self, "ui_style", ttk.Style(self))
        base_size = max(8, int(round(font_px * scale)))
        title_size = max(base_size + 6, int(round((font_px + 5) * scale)))
        header_size = max(base_size + 2, int(round((font_px + 1) * scale)))
        muted_size = max(8, base_size - 1)
        tab_font = max(8, int(round(font_px * tab_scale)))
        heading_size = max(8, int(round((font_px + 1) * heading_scale)))
        base_font = ("Segoe UI", base_size)
        style.configure(".", font=base_font)
        style.configure("TLabel", font=base_font)
        style.configure("Panel.TLabel", font=base_font)
        style.configure("Muted.TLabel", font=("Segoe UI", muted_size))
        style.configure("Footer.TLabel", font=("Segoe UI", max(9, muted_size - 1)))
        style.configure("Title.TLabel", font=("Segoe UI", title_size, "bold"))
        style.configure("Header.TLabel", font=("Segoe UI", header_size, "bold"))
        for button_style in ("TButton", "Primary.TButton", "Danger.TButton", "Success.TButton"):
            style.configure(button_style, padding=button_pad, font=("Segoe UI", base_size, "bold"))
        style.configure("TEntry", padding=entry_pad, font=base_font)
        style.configure("TCombobox", padding=entry_pad, font=base_font, arrowsize=max(14, base_size + 5))
        style.configure("TCheckbutton", font=base_font, padding=(0, max(4, base_size - 6)))
        style.configure("Treeview", rowheight=tree_row, font=base_font)
        style.configure("Dense.Treeview", rowheight=dense_row, font=("Segoe UI", max(9, base_size - 1)))
        style.configure("Treeview.Heading", font=("Segoe UI", heading_size, "bold"), padding=(8, 7))
        style.configure("TNotebook.Tab", font=("Segoe UI", tab_font, "bold"), padding=tab_pad)
        style.map(
            "TNotebook.Tab",
            padding=[
                ("selected", tab_pad),
                ("active", tab_pad),
                ("pressed", tab_pad),
                ("focus", tab_pad),
                ("!selected", tab_pad),
            ],
        )
        self.apply_ui_language()

    def _apply_responsive_layout(self, width: int | None = None) -> None:
        width = width or self.winfo_width()
        camera_mode = "wide" if width >= 980 else "stack"
        attendance_mode = "wide" if width >= 860 else "stack"
        if width >= 1160:
            setting_mode = "wide"
        elif width >= 860:
            setting_mode = "medium"
        else:
            setting_mode = "stack"
        admin_mode = "wide" if width >= 1120 else "stack"
        mode = (camera_mode, attendance_mode, setting_mode, admin_mode)
        if mode == self._last_layout_mode:
            return
        self._last_layout_mode = mode
        self._layout_camera_tab(camera_mode)
        self._layout_attendance_tab(attendance_mode)
        self._layout_setting_tab(setting_mode)
        self._layout_admin_tab(admin_mode)
        self.after_idle(self.draw_camera_frame)

    def _reset_grid(self, parent: tk.Widget, rows: int, columns: int) -> None:
        for index in range(4):
            parent.rowconfigure(index, weight=0)
            parent.columnconfigure(index, weight=0)
        for row in range(rows):
            parent.rowconfigure(row, weight=1)
        for column in range(columns):
            parent.columnconfigure(column, weight=1)

    def _layout_camera_tab(self, mode: str) -> None:
        if not hasattr(self, "camera_left_panel"):
            return
        if mode == "wide":
            self._reset_grid(self.camera_tab, 1, 2)
            self.camera_tab.columnconfigure(0, weight=14)
            self.camera_tab.columnconfigure(1, weight=2, minsize=260)
            self.camera_left_panel.grid(row=0, column=0, columnspan=1, sticky="nsew", padx=(0, 8), pady=0)
            self.camera_right_panel.grid(row=0, column=1, columnspan=1, sticky="nsew", padx=0, pady=0)
        else:
            self._reset_grid(self.camera_tab, 2, 1)
            self.camera_tab.rowconfigure(0, weight=5)
            self.camera_tab.rowconfigure(1, weight=1)
            self.camera_left_panel.grid(row=0, column=0, columnspan=1, sticky="nsew", padx=0, pady=(0, 12))
            self.camera_right_panel.grid(row=1, column=0, columnspan=1, sticky="nsew", padx=0, pady=0)

    def _layout_attendance_tab(self, mode: str) -> None:
        if not hasattr(self, "attendance_left_panel"):
            return
        if mode == "wide":
            self._reset_grid(self.attendance_tab, 1, 2)
            self.attendance_tab.columnconfigure(0, weight=2)
            self.attendance_tab.columnconfigure(1, weight=3)
            self.attendance_left_panel.grid(row=0, column=0, columnspan=1, sticky="nsew", padx=(0, 12), pady=0)
            self.attendance_right_panel.grid(row=0, column=1, columnspan=1, sticky="nsew", padx=0, pady=0)
        else:
            self._reset_grid(self.attendance_tab, 2, 1)
            self.attendance_left_panel.grid(row=0, column=0, columnspan=1, sticky="nsew", padx=0, pady=(0, 12))
            self.attendance_right_panel.grid(row=1, column=0, columnspan=1, sticky="nsew", padx=0, pady=0)

    def _layout_setting_tab(self, mode: str) -> None:
        if not hasattr(self, "setting_left_panel"):
            return
        self._layout_student_preview(mode)
        if mode == "wide":
            self._reset_grid(self.setting_tab, 1, 2)
            self.setting_tab.columnconfigure(0, weight=1)
            self.setting_tab.columnconfigure(1, weight=2)
            self.setting_left_panel.grid(row=0, column=0, columnspan=1, sticky="nsew", padx=(0, 12), pady=0)
            self.setting_middle_panel.grid(row=0, column=1, columnspan=1, sticky="nsew", padx=0, pady=0)
            self.setting_right_panel.grid_forget()
        elif mode == "medium":
            self._reset_grid(self.setting_tab, 2, 2)
            self.setting_tab.columnconfigure(0, weight=1)
            self.setting_tab.columnconfigure(1, weight=2)
            self.setting_left_panel.grid(row=0, column=0, columnspan=1, sticky="nsew", padx=(0, 12), pady=(0, 12))
            self.setting_middle_panel.grid(row=0, column=1, columnspan=1, sticky="nsew", padx=0, pady=(0, 12))
            self.setting_right_panel.grid_forget()
        else:
            self._reset_grid(self.setting_tab, 2, 1)
            self.setting_left_panel.grid(row=0, column=0, columnspan=1, sticky="nsew", padx=0, pady=(0, 12))
            self.setting_middle_panel.grid(row=1, column=0, columnspan=1, sticky="nsew", padx=0, pady=0)
            self.setting_right_panel.grid_forget()

    def _layout_student_preview(self, mode: str) -> None:
        if not hasattr(self, "student_layout"):
            return
        if mode == "stack":
            self._reset_grid(self.student_layout, 2, 1)
            self.student_layout.columnconfigure(0, weight=1, minsize=0)
            self.student_layout.rowconfigure(0, weight=1)
            self.student_layout.rowconfigure(1, weight=0)
            self.student_list_box.grid(row=0, column=0, sticky="nsew", padx=0, pady=(0, 12))
            self.student_preview_box.grid(row=1, column=0, sticky="w")
        else:
            self._reset_grid(self.student_layout, 1, 2)
            self.student_layout.columnconfigure(0, weight=1, minsize=0)
            self.student_layout.columnconfigure(1, weight=0, minsize=150)
            self.student_layout.rowconfigure(0, weight=1)
            self.student_list_box.grid(row=0, column=0, sticky="nsew", padx=(0, 12), pady=0)
            self.student_preview_box.grid(row=0, column=1, sticky="n")

    def _layout_admin_tab(self, mode: str) -> None:
        if not hasattr(self, "admin_class_panel"):
            return
        if mode == "wide":
            self._reset_grid(self.admin_content, 2, 2)
            self.admin_content.columnconfigure(0, weight=0, minsize=300)
            self.admin_content.columnconfigure(1, weight=5)
            self.admin_content.rowconfigure(0, weight=0)
            self.admin_content.rowconfigure(1, weight=1)
            self.admin_class_panel.grid(row=1, column=0, sticky="nsew", padx=(0, 12), pady=0)
            self.admin_student_panel.grid(row=1, column=1, sticky="nsew", padx=0, pady=0)
        else:
            self._reset_grid(self.admin_content, 3, 1)
            self.admin_content.columnconfigure(0, weight=1, minsize=0)
            self.admin_content.rowconfigure(0, weight=0)
            self.admin_content.rowconfigure(1, weight=0)
            self.admin_content.rowconfigure(2, weight=1)
            self.admin_class_panel.grid(row=1, column=0, sticky="nsew", padx=0, pady=(0, 12))
            self.admin_student_panel.grid(row=2, column=0, sticky="nsew", padx=0, pady=0)

    def _scrollable_tab(self, title: str, add_to_tabs: bool = True) -> ttk.Frame:
        container = ttk.Frame(self.tabs)
        container.rowconfigure(0, weight=1)
        container.columnconfigure(0, weight=1)

        canvas = tk.Canvas(container, bg="#eef2f7", highlightthickness=0)
        y_scroll = ttk.Scrollbar(container, orient="vertical", command=canvas.yview)
        x_scroll = ttk.Scrollbar(container, orient="horizontal", command=canvas.xview)
        canvas.configure(yscrollcommand=y_scroll.set, xscrollcommand=x_scroll.set)

        content = ttk.Frame(canvas, style="Surface.TFrame", padding=14)
        window_id = canvas.create_window((0, 0), window=content, anchor="nw")

        canvas.grid(row=0, column=0, sticky="nsew")
        y_scroll.grid(row=0, column=1, sticky="ns")
        x_scroll.grid(row=1, column=0, sticky="ew")
        if add_to_tabs:
            self.tabs.add(container, text=title)

        def sync_scroll_region(_event: tk.Event | None = None) -> None:
            canvas.configure(scrollregion=canvas.bbox("all"))
            requested_width = content.winfo_reqwidth()
            viewport_width = canvas.winfo_width()
            canvas.itemconfigure(
                window_id,
                width=max(requested_width, viewport_width),
            )

        def on_mousewheel(event: tk.Event) -> None:
            if event.state & 0x0001:
                canvas.xview_scroll(int(-1 * (event.delta / 120)), "units")
            else:
                canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")

        content.bind("<Configure>", sync_scroll_region)
        canvas.bind("<Configure>", sync_scroll_region)
        canvas.bind("<Enter>", lambda _event: canvas.bind_all("<MouseWheel>", on_mousewheel))
        canvas.bind("<Leave>", lambda _event: canvas.unbind_all("<MouseWheel>"))
        content.bind("<Enter>", lambda _event: canvas.bind_all("<MouseWheel>", on_mousewheel))
        content.bind("<Leave>", lambda _event: canvas.unbind_all("<MouseWheel>"))
        container.after_idle(sync_scroll_region)
        return content

    def _disable_tab_scrolling(self, content: ttk.Frame) -> None:
        container = content.master.master if content.master is not None else None
        if container is None:
            return
        try:
            for child in container.winfo_children():
                if isinstance(child, ttk.Scrollbar):
                    child.grid_remove()
        except tk.TclError:
            pass

    def tab_id_for_content(self, content: ttk.Frame) -> str:
        canvas = content.master
        container = canvas.master if canvas is not None else None
        return str(container or "")

    def ui_locale(self) -> str:
        return "en" if self.ui_language.get().strip().lower().startswith("en") else "vi"

    def localized_text(self, vi: str, en: str) -> str:
        return en if self.ui_locale() == "en" else vi

    def localized_tab_titles(self) -> dict[str, str]:
        if self.ui_locale() == "en":
            return {
                "attendance": "Attendance",
                "camera": "CAMERA",
                "setting": "CLASS INFO",
                "subject_review": "REVIEW",
                "exam": "EXAM MODE",
                "random": "WHEEL",
                "ai": "ASSISTANT",
                "admin": "SETTINGS",
            }
        return {
            "attendance": "Điểm danh",
            "camera": "CAMERA",
            "setting": "THÔNG TIN",
            "subject_review": "NHẬN XÉT",
            "exam": "CHẾ ĐỘ THI",
            "random": "VÒNG QUAY",
            "ai": "TRỢ LÝ",
            "admin": "CÀI ĐẶT",
        }

    def exam_locked_tab_labels(self) -> dict[str, str]:
        return {}

    def update_exam_locked_tab_titles(self) -> None:
        titles = self.localized_tab_titles()
        for content, key in (
            (getattr(self, "random_tab", None), "random"),
            (getattr(self, "ai_tab", None), "ai"),
        ):
            if content is None:
                continue
            try:
                self.tabs.tab(self.tab_id_for_content(content), text=titles[key])
            except tk.TclError:
                pass

    def apply_ui_language(self) -> None:
        titles = self.localized_tab_titles()
        if hasattr(self, "tab_class_label"):
            self.tab_class_label.configure(
                text=self.localized_text("Lớp hiện tại", "Current class")
            )
        if hasattr(self, "tab_class_combo"):
            values = ["Tất cả lớp"] + self.db.list_classes() if self.ui_locale() == "vi" else ["All classes"] + self.db.list_classes()
            self.tab_class_combo["values"] = values
            current = self.selected_class_name if self.selected_class_name in self.db.list_classes() else ""
            self.tab_class_filter.set(current if current else values[0])
        tab_map = (
            (getattr(self, "attendance_tab", None), "attendance"),
            (getattr(self, "camera_tab", None), "camera"),
            (getattr(self, "setting_tab", None), "setting"),
            (getattr(self, "subject_review_tab", None), "subject_review"),
            (getattr(self, "exam_tab", None), "exam"),
            (getattr(self, "random_tab", None), "random"),
            (getattr(self, "ai_tab", None), "ai"),
            (getattr(self, "admin_tab", None), "admin"),
        )
        for content, key in tab_map:
            if content is None:
                continue
            try:
                self.tabs.tab(self.tab_id_for_content(content), text=titles[key])
            except tk.TclError:
                pass
        if hasattr(self, "settings_gear"):
            self.settings_gear.configure(takefocus=False)
        self.update_exam_locked_tab_titles()

    def schedule_hide_settings_popover(self) -> None:
        if getattr(self, "settings_popover_close_after_id", None) is not None:
            try:
                self.after_cancel(self.settings_popover_close_after_id)
            except tk.TclError:
                pass
        self.settings_popover_close_after_id = self.after(180, self.hide_settings_popover)

    def cancel_hide_settings_popover(self) -> None:
        if getattr(self, "settings_popover_close_after_id", None) is not None:
            try:
                self.after_cancel(self.settings_popover_close_after_id)
            except tk.TclError:
                pass
            self.settings_popover_close_after_id = None

    def hide_settings_popover(self) -> None:
        self.cancel_hide_settings_popover()
        popover = getattr(self, "settings_popover", None)
        if popover is not None:
            try:
                popover.destroy()
            except tk.TclError:
                pass
        self.settings_popover = None

    def save_ui_preferences(self) -> None:
        self.db.set_setting("ui_language", self.ui_language.get().strip() or "vi")
        self.db.set_setting("ui_font_px", str(max(8, min(14, int(self.ui_font_px.get() or 10)))))
        self.apply_ui_language()
        self._last_text_scale_mode = ("", 0)
        self._apply_text_scale(self.winfo_width())

    def show_settings_popover(self) -> None:
        if getattr(self, "settings_popover", None) is not None:
            try:
                if self.settings_popover.winfo_exists():
                    self.settings_popover.lift()
                    self.cancel_hide_settings_popover()
                    return
            except tk.TclError:
                pass
        self.hide_settings_popover()
        popover = tk.Toplevel(self)
        self.settings_popover = popover
        popover.overrideredirect(True)
        popover.attributes("-topmost", True)
        popover.configure(bg="#0f172a")
        popover.bind("<Enter>", lambda _event: self.cancel_hide_settings_popover())
        popover.bind("<Leave>", lambda _event: self.schedule_hide_settings_popover())
        x = self.settings_gear.winfo_rootx() - 230
        y = self.settings_gear.winfo_rooty() + self.settings_gear.winfo_height() + 8
        popover.geometry(f"330x250+{max(10, x)}+{max(10, y)}")
        popover.resizable(False, False)

        shell = ttk.Frame(popover, style="Header.TFrame", padding=(12, 10))
        shell.pack(fill="both", expand=True)
        shell.columnconfigure(0, weight=1)
        shell.columnconfigure(1, weight=1)

        ttk.Label(shell, text=self.localized_text("Chỉnh sửa nhanh", "Quick settings"), style="Header.TLabel").grid(
            row=0, column=0, columnspan=2, sticky="w", pady=(0, 8)
        )

        ttk.Label(shell, text=self.localized_text("Ngôn ngữ", "Language"), style="Panel.TLabel").grid(
            row=1, column=0, columnspan=2, sticky="w", pady=(0, 4)
        )

        lang_row = ttk.Frame(shell, style="Header.TFrame")
        lang_row.grid(row=2, column=0, columnspan=2, sticky="ew")
        lang_row.columnconfigure(0, weight=1, uniform="lang")
        lang_row.columnconfigure(1, weight=1, uniform="lang")
        ttk.Radiobutton(
            lang_row,
            text=self.localized_text("Tiếng Việt", "Vietnamese"),
            value="vi",
            variable=self.ui_language,
            command=self.save_ui_preferences,
        ).grid(row=0, column=0, sticky="ew", padx=(0, 6))
        ttk.Radiobutton(
            lang_row,
            text=self.localized_text("Tiếng Anh", "English"),
            value="en",
            variable=self.ui_language,
            command=self.save_ui_preferences,
        ).grid(row=0, column=1, sticky="ew")

        ttk.Label(shell, text=self.localized_text("Cỡ chữ (px)", "Font size (px)"), style="Panel.TLabel").grid(
            row=3, column=0, columnspan=2, sticky="w", pady=(10, 4)
        )

        font_box = ttk.Frame(shell, style="Header.TFrame")
        font_box.grid(row=4, column=0, columnspan=2, sticky="ew")
        for column in range(4):
            font_box.columnconfigure(column, weight=1, uniform="font")

        font_value = ttk.Label(font_box, text=f"{int(self.ui_font_px.get() or 10)} px", style="Header.TLabel")
        font_value.grid(row=0, column=3, sticky="e", padx=(6, 0), pady=(0, 6))

        def set_font_size(px: int) -> None:
            self.ui_font_px.set(px)
            font_value.configure(text=f"{px} px")
            self.save_ui_preferences()

        font_sizes = (8, 9, 10, 11, 12, 13, 14)
        for index, px in enumerate(font_sizes):
            row = 0 if index < 4 else 1
            column = index if index < 4 else index - 4
            btn = ttk.Button(font_box, text=str(px), width=4, command=lambda px=px: set_font_size(px))
            btn.grid(row=row, column=column, sticky="ew", padx=2, pady=2)
        ttk.Label(shell, text=self.localized_text("Lia chuột ra ngoài để ẩn.", "Move away to hide."), style="Muted.TLabel").grid(
            row=5, column=0, columnspan=2, sticky="w", pady=(10, 0)
        )

    def on_tab_changed(self, _event: tk.Event) -> None:
        self._last_allowed_tab_id = self.tabs.select()

    def _panel(self, parent: tk.Widget, title: str) -> ttk.Frame:
        frame = ttk.Frame(parent, style="Panel.TFrame", padding=18)
        ttk.Label(frame, text=title, style="Header.TLabel").pack(anchor="w", pady=(0, 14))
        return frame

    def resize_camera_canvas(self, width: int | None = None) -> None:
        if not hasattr(self, "camera_canvas"):
            return
        canvas_width = max(width or self.camera_canvas.winfo_width(), 360)
        canvas_height = max(260, min(430, int(canvas_width * 9 / 16)))
        try:
            self.camera_canvas.configure(height=canvas_height)
        except tk.TclError:
            return

    def _build_camera_tab(self) -> None:
        self.camera_tab.columnconfigure(0, weight=14)
        self.camera_tab.columnconfigure(1, weight=2, minsize=260)
        self.camera_tab.rowconfigure(0, weight=1)

        left = self._panel(self.camera_tab, "Camera thông minh thời gian thực")
        self.camera_left_panel = left
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 12))
        left.bind("<Configure>", lambda event: self.resize_camera_canvas(event.width))

        self.camera_canvas = tk.Canvas(left, bg="#111827", highlightthickness=0, height=360)
        self.camera_canvas.pack(fill="x", expand=False)
        self.camera_canvas.bind(
            "<Configure>",
            lambda _event: hasattr(self, "state_tree") and self.draw_camera_frame(),
        )

        connection_row = ttk.Frame(left, style="Panel.TFrame")
        connection_row.pack(fill="x", pady=(12, 0))
        for index in range(3):
            connection_row.columnconfigure(index, weight=1 if index == 1 else 0)
        main_actions = ttk.Frame(connection_row, style="Panel.TFrame")
        main_actions.grid(row=0, column=0, columnspan=3, sticky="ew", pady=(0, 8))
        main_actions.columnconfigure(0, weight=1)
        ttk.Button(main_actions, text="Quét camera", command=self.scan_cameras).grid(
            row=0, column=0, sticky="ew"
        )
        ttk.Separator(connection_row).grid(row=1, column=0, columnspan=3, sticky="ew", pady=(0, 8))
        ttk.Label(connection_row, text="Camera khả dụng", style="Panel.TLabel").grid(
            row=2, column=0, sticky="w", pady=(0, 6)
        )
        self.camera_combo = ttk.Combobox(
            connection_row,
            textvariable=self.selected_camera_device,
            state="readonly",
            width=28,
        )
        self.camera_combo.grid(row=2, column=1, sticky="ew", padx=8, pady=(0, 6))
        self.set_default_camera_device()
        ttk.Button(
            connection_row,
            text="Kết nối camera đã chọn",
            style="Primary.TButton",
            command=self.use_selected_camera,
        ).grid(row=2, column=2, sticky="ew", pady=(0, 6))
        self.camera_status = ttk.Label(connection_row, text="Camera: chưa có camera", style="Panel.TLabel")
        self.camera_status.grid(row=3, column=0, columnspan=3, sticky="w", pady=(8, 0))

        right = self._panel(self.camera_tab, "Dashboard")
        self.camera_right_panel = right
        right.grid(row=0, column=1, sticky="nsew")
        right.rowconfigure(2, weight=1)
        right.columnconfigure(0, weight=1)

        ttk.Label(right, text="Trạng thái học sinh", style="Header.TLabel").pack(anchor="w", pady=(0, 8))
        self.state_tree = ttk.Treeview(
            right,
            columns=("name", "sleeping", "focus"),
            show="headings",
            height=16,
            style="Dense.Treeview",
        )
        self.state_tree.heading("name", text="Khuôn mặt")
        self.state_tree.heading("sleeping", text="Buồn ngủ")
        self.state_tree.heading("focus", text="Tập trung")
        self.state_tree.column("name", width=80)
        self.state_tree.column("sleeping", width=70, anchor="center")
        self.state_tree.column("focus", width=70, anchor="center")
        self.state_tree.pack(fill="x")

        self.draw_camera_frame()

    def _build_random_tab(self) -> None:
        self.random_tab.columnconfigure(0, weight=1)
        self.random_tab.rowconfigure(0, weight=1)

        random_box = self._panel(self.random_tab, "Vòng quay may mắn")
        random_box.grid(row=0, column=0, sticky="nsew")
        random_box.columnconfigure(0, weight=1)
        random_box.rowconfigure(1, weight=1)
        self.random_window_check = ttk.Checkbutton(
            random_box,
            text="Hiện cửa sổ chọn",
            variable=self.random_window_enabled,
            command=self.save_random_window_mode,
        )
        self.random_window_check.pack(anchor="w", pady=(0, 8))
        self.random_result = ttk.Label(
            random_box,
            text="Chưa chọn",
            style="Panel.TLabel",
            font=("Segoe UI", 18, "bold"),
        )
        self.random_result.pack(fill="x", pady=(10, 8))
        self.wheel_canvas = tk.Canvas(
            random_box,
            bg="#f9fafb",
            height=360,
            highlightthickness=1,
            highlightbackground="#d1d5db",
        )
        self.wheel_canvas.pack(fill="both", expand=True, pady=(0, 10))
        self.wheel_canvas.bind("<Configure>", lambda _event: self.draw_wheel_idle())
        self.random_button = ttk.Button(
            random_box,
            text="Bắt đầu chọn",
            style="Primary.TButton",
            command=self.random_student,
        )
        self.random_button.pack(fill="x", pady=(0, 10))
        ttk.Button(random_box, text="Xem thống kê hôm nay", command=self.show_random_daily_stats).pack(
            fill="x",
            pady=(0, 10),
        )
        action_row = ttk.Frame(random_box, style="Panel.TFrame")
        action_row.pack(fill="x")
        self.correct_button = ttk.Button(action_row, text="Đúng", style="Success.TButton", command=self.congrats)
        self.correct_button.pack(side="left", fill="x", expand=True)
        self.wrong_button = ttk.Button(action_row, text="Sai", style="Danger.TButton", command=self.fail)
        self.wrong_button.pack(side="left", fill="x", expand=True, padx=(8, 0))
        self.remove_random_button = ttk.Button(
            action_row,
            text="Loại học sinh",
            style="Danger.TButton",
            command=self.remove_selected_random_student,
        )
        self.remove_random_button.pack(side="left", fill="x", expand=True, padx=(8, 0))
        self.reset_random_button = ttk.Button(action_row, text="Đặt lại vòng quay", command=self.reset_random_wheel)
        self.reset_random_button.pack(side="left", fill="x", expand=True, padx=(8, 0))
        self.set_answer_buttons_state(False)
        self.draw_wheel_idle()

    def _build_attendance_tab(self) -> None:
        self.attendance_tab.columnconfigure(0, weight=2)
        self.attendance_tab.columnconfigure(1, weight=3)
        self.attendance_tab.rowconfigure(0, weight=1)

        left = self._panel(self.attendance_tab, "Face Recognition")
        self.attendance_left_panel = left
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 12))
        self.attendance_student = tk.StringVar()
        self.attendance_combo = ttk.Combobox(left, textvariable=self.attendance_student, state="readonly")
        self.attendance_combo.pack(fill="x", pady=(0, 12))

        self.blink_var = tk.BooleanVar()
        self.left_var = tk.BooleanVar()
        self.right_var = tk.BooleanVar()
        ttk.Checkbutton(left, text="Chớp mắt", variable=self.blink_var).pack(anchor="w")
        ttk.Checkbutton(left, text="Nhìn trái", variable=self.left_var).pack(anchor="w")
        ttk.Checkbutton(left, text="Nhìn phải", variable=self.right_var).pack(anchor="w")
        ttk.Button(left, text="Xác nhận điểm danh", command=self.mark_attendance).pack(
            fill="x", pady=(14, 6)
        )
        ttk.Button(left, text="Đặt lại kiểm tra", command=self.reset_anti_spoof).pack(fill="x")
        self.anti_spoof_status = ttk.Label(left, text="", style="Panel.TLabel")
        self.anti_spoof_status.pack(fill="x", pady=(14, 0))

        right = self._panel(self.attendance_tab, "Dữ liệu điểm danh")
        self.attendance_right_panel = right
        right.grid(row=0, column=1, sticky="nsew")
        self.attendance_tree = ttk.Treeview(
            right,
            columns=("id", "name", "class", "attendance"),
            show="headings",
            height=18,
        )
        for col, text in (
            ("id", "ID"),
            ("name", "Họ tên"),
            ("class", "Lớp"),
            ("attendance", "Điểm danh"),
        ):
            self.attendance_tree.heading(col, text=text)
        self.attendance_tree.column("id", width=60, stretch=False)
        self.attendance_tree.pack(fill="both", expand=True)

    def _build_exam_tab(self) -> None:
        self.exam_tab.columnconfigure(0, weight=1)
        self.exam_tab.rowconfigure(0, weight=1)
        self.build_exam_controls(self.exam_tab)

    def _build_ai_tab(self) -> None:
        self.ai_tab.columnconfigure(0, weight=1)
        self.ai_tab.rowconfigure(0, weight=1)
        panel = self._panel(self.ai_tab, "Trợ lý SmartClass")
        panel.grid(row=0, column=0, sticky="nsew")
        body = ttk.Frame(panel, style="Panel.TFrame")
        body.pack(fill="both", expand=True)
        body.rowconfigure(1, weight=1)
        body.columnconfigure(0, weight=1)

        quick_row = ttk.Frame(body, style="Panel.TFrame")
        quick_row.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        self.ai_quick_buttons = []
        for index, (label, prompt) in enumerate(
            (
                ("Tổng quan", "phân tích lớp"),
                ("Điểm danh", "attendance statistics"),
                ("ĐG hôm nay", "Đánh giá lớp trong ngày hôm nay"),
                ("ĐG tuần", "Đánh giá lớp trong tuần này"),
                ("Việc cần làm", "việc tiếp theo"),
            )
        ):
            quick_row.columnconfigure(index, weight=1)
            button = ttk.Button(
                quick_row,
                text=label,
                command=lambda prompt=prompt: self.ask_ai_with_prompt(prompt),
            )
            button.grid(row=0, column=index, sticky="ew", padx=(0, 8) if index < 2 else 0)
            self.ai_quick_buttons.append(button)

        chat_frame = ttk.Frame(body, style="Panel.TFrame")
        chat_frame.grid(row=1, column=0, sticky="nsew")
        chat_frame.rowconfigure(0, weight=1)
        chat_frame.columnconfigure(0, weight=1)
        self.ai_answer = tk.Text(
            chat_frame,
            wrap="word",
            height=18,
            bg="#ffffff",
            fg="#111827",
            insertbackground="#2563eb",
            relief="flat",
            borderwidth=0,
            highlightthickness=1,
            highlightbackground="#cbd5e1",
            highlightcolor="#2563eb",
            state="disabled",
            padx=12,
            pady=12,
        )
        ai_scroll = ttk.Scrollbar(chat_frame, orient="vertical", command=self.ai_answer.yview)
        self.ai_answer.configure(yscrollcommand=ai_scroll.set, font=("Segoe UI", 12))
        self.ai_answer.grid(row=0, column=0, sticky="nsew")
        ai_scroll.grid(row=0, column=1, sticky="ns")
        self.ai_answer.tag_configure("user", foreground="#1d4ed8", font=("Segoe UI", 12, "bold"))
        self.ai_answer.tag_configure("assistant", foreground="#14532d", font=("Segoe UI", 12, "bold"))
        self.ai_answer.tag_configure("body", foreground="#111827", spacing3=8)

        input_row = ttk.Frame(body, style="Panel.TFrame")
        input_row.grid(row=2, column=0, sticky="ew", pady=(8, 0))
        input_row.columnconfigure(0, weight=1)
        self.ai_question = tk.StringVar()
        self.ai_entry = ttk.Entry(input_row, textvariable=self.ai_question)
        self.ai_entry.grid(row=0, column=0, sticky="ew", padx=(0, 8))
        self.ai_entry.bind("<Return>", lambda _event: self.ask_ai())
        self.ai_button = ttk.Button(input_row, text="Gửi", style="Primary.TButton", command=self.ask_ai)
        self.ai_button.grid(row=0, column=1)
        self.append_ai_message(
            "Trợ lý SmartClass",
            (
                "Xin chào. Tôi là Trợ lý SmartClass, chạy trực tiếp trong ứng dụng và dùng dữ liệu SQLite cục bộ.\n"
                "Tôi có thể hỗ trợ quản lý lớp: thống kê học sinh, điểm danh, ảnh nhận diện, chọn ngẫu nhiên, chế độ thi và hướng dẫn sử dụng.\n"
                "Tôi cũng có thể trả lời câu hỏi học tập cơ bản và tìm kiếm online khi cần thông tin mới."
            ),
            "assistant",
        )

    def build_exam_controls(self, parent: tk.Widget) -> None:
        exam_box = ttk.Frame(parent, style="Panel.TFrame")
        exam_box.pack(fill="x", pady=(14, 0))
        ttk.Label(exam_box, text="Chế độ thi", style="Header.TLabel").pack(anchor="w", pady=(0, 8))
        ttk.Checkbutton(
            exam_box,
            text="Bật chế độ thi",
            variable=self.exam_mode,
            command=self.save_exam_mode,
        ).pack(anchor="w")

        minutes = ttk.Frame(exam_box, style="Panel.TFrame")
        minutes.pack(fill="x", pady=(10, 8))
        ttk.Label(minutes, text="Thời gian", style="Panel.TLabel").pack(side="left")
        ttk.Spinbox(minutes, from_=1, to=240, textvariable=self.countdown_minutes, width=8).pack(
            side="left", padx=8
        )
        ttk.Label(minutes, text="phút", style="Panel.TLabel").pack(side="left")

        self.countdown_label = ttk.Label(
            exam_box,
            text="00:00:00",
            style="Panel.TLabel",
            font=("Consolas", 26, "bold"),
        )
        self.countdown_label.pack(fill="x", pady=(0, 8))

        timer_row = ttk.Frame(exam_box, style="Panel.TFrame")
        timer_row.pack(fill="x")
        ttk.Button(timer_row, text="Bắt đầu", command=self.start_countdown).pack(side="left", expand=True, fill="x")
        ttk.Button(timer_row, text="Dừng", command=self.stop_countdown).pack(
            side="left", expand=True, fill="x", padx=8
        )
        ttk.Button(timer_row, text="Đặt lại", command=self.reset_countdown).pack(side="left", expand=True, fill="x")

        self.exam_status = ttk.Label(exam_box, text="", style="Panel.TLabel", wraplength=280)
        self.exam_status.pack(fill="x", pady=(10, 0))

    def _build_setting_tab(self) -> None:
        self.setting_tab.columnconfigure(0, weight=1)
        self.setting_tab.columnconfigure(1, weight=2)
        self.setting_tab.rowconfigure(0, weight=1)

        left = self._panel(self.setting_tab, "Thông tin lớp")
        self.setting_left_panel = left
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 12))

        self.class_info_label = ttk.Label(left, text="Lớp: chưa chọn", style="Header.TLabel", wraplength=320)
        self.class_info_label.pack(fill="x", pady=(0, 10))

        self.class_tree = ttk.Treeview(
            left,
            columns=("name", "teacher"),
            show="headings",
            height=4,
        )
        self.class_tree.heading("name", text="Lớp")
        self.class_tree.heading("teacher", text="Giáo viên")
        self.class_tree.column("name", width=120)
        self.class_tree.column("teacher", width=120)
        self.class_tree.pack(fill="x")
        self.class_tree.bind("<<TreeviewSelect>>", self.on_class_select)


        middle = self._panel(self.setting_tab, "Danh sách học sinh")
        self.setting_middle_panel = middle
        middle.grid(row=0, column=1, sticky="nsew")
        self.student_list_status = ttk.Label(middle, text="", style="Panel.TLabel")
        self.student_list_status.pack(fill="x", pady=(0, 8))

        self.student_layout = ttk.Frame(middle, style="Panel.TFrame")
        self.student_layout.pack(fill="both", expand=True)
        self.student_layout.columnconfigure(0, weight=1)
        self.student_layout.columnconfigure(1, weight=0, minsize=230)
        self.student_layout.rowconfigure(0, weight=1)

        self.student_list_box = ttk.Frame(self.student_layout, style="Panel.TFrame")
        self.student_list_box.grid(row=0, column=0, sticky="nsew", padx=(0, 12))
        self.student_list_box.rowconfigure(0, weight=1)
        self.student_list_box.columnconfigure(0, weight=1)

        students_table = ttk.Frame(self.student_list_box, style="Panel.TFrame")
        students_table.grid(row=0, column=0, sticky="nsew")
        students_table.rowconfigure(0, weight=1)
        students_table.columnconfigure(0, weight=1)
        self.students_tree = ttk.Treeview(
            students_table,
            columns=("id", "stt", "name", "role", "class", "image_status", "image"),
            displaycolumns=("id", "stt", "name", "role", "class", "image_status"),
            show="headings",
            height=14,
        )
        students_y_scroll = ttk.Scrollbar(students_table, orient="vertical", command=self.students_tree.yview)
        self.students_tree.configure(yscrollcommand=students_y_scroll.set)
        for col, text in (
            ("id", "ID"),
            ("stt", "STT"),
            ("name", "Họ tên"),
            ("role", "Vai trò"),
            ("class", "Lớp"),
            ("image_status", "Ảnh"),
        ):
            self.students_tree.heading(col, text=text)
        self.students_tree.column("id", width=50, stretch=False)
        self.students_tree.column("stt", width=55, stretch=False, anchor="center")
        self.students_tree.column("name", width=180)
        self.students_tree.column("role", width=140)
        self.students_tree.column("class", width=110)
        self.students_tree.column("image_status", width=80, stretch=False, anchor="center")
        self.students_tree.column("image", width=260)
        self.students_tree.grid(row=0, column=0, sticky="nsew")
        students_y_scroll.grid(row=0, column=1, sticky="ns")
        self.students_tree.bind("<<TreeviewSelect>>", self.on_student_select)
        self.students_tree.bind("<MouseWheel>", self.on_students_tree_mousewheel)
        student_actions = ttk.Frame(self.student_list_box, style="Panel.TFrame")
        student_actions.grid(row=1, column=0, sticky="ew", pady=(8, 0))
        ttk.Button(student_actions, text="Làm mới danh sách", command=self.refresh_all).pack(side="left")

        self.student_preview_box = ttk.Frame(self.student_layout, style="Panel.TFrame")
        self.student_preview_box.grid(row=0, column=1, sticky="n")
        ttk.Label(self.student_preview_box, text="Ảnh đại diện", style="Header.TLabel").pack(anchor="w", pady=(0, 8))
        self.student_preview_frame = tk.Frame(self.student_preview_box, bg="#020617", width=132, height=154)
        self.student_preview_frame.pack(fill="x")
        self.student_preview_frame.pack_propagate(False)
        self.student_preview_label = tk.Label(
            self.student_preview_frame,
            text="Chọn học sinh để xem ảnh",
            bg="#020617",
            fg="#d1d5db",
            font=("Segoe UI", 12),
        )
        self.student_preview_label.pack(fill="both", expand=True)
        self.setting_right_panel = ttk.Frame(self.setting_tab)

    def _build_subject_review_tab(self) -> None:
        self.subject_review_tab.columnconfigure(0, weight=1)
        self.subject_review_tab.rowconfigure(0, weight=1)

        review_box = self._panel(self.subject_review_tab, "Nhận xét tiết học")
        review_box.grid(row=0, column=0, sticky="nsew")
        review_box.columnconfigure(0, weight=1)

        self.subject_review_class_label = ttk.Label(
            review_box,
            text="Lớp hiện tại: chưa chọn",
            style="Muted.TLabel",
            font=("Segoe UI", 11, "bold"),
        )
        self.subject_review_class_label.pack(fill="x", pady=(0, 10))

        review_grid = ttk.Frame(review_box, style="Panel.TFrame")
        review_grid.pack(fill="x")
        review_grid.columnconfigure(1, weight=1)
        review_grid.columnconfigure(3, weight=1)
        ttk.Label(review_grid, text="* GVBM", style="Panel.TLabel").grid(row=0, column=0, sticky="w", padx=(0, 8), pady=(0, 8))
        ttk.Entry(review_grid, textvariable=self.subject_teacher).grid(row=0, column=1, sticky="ew", pady=(0, 8))
        ttk.Label(review_grid, text="* Tiết học", style="Panel.TLabel").grid(row=0, column=2, sticky="w", padx=(12, 8), pady=(0, 8))
        ttk.Entry(review_grid, textvariable=self.subject_name).grid(row=0, column=3, sticky="ew", pady=(0, 8))
        ttk.Label(review_grid, text="* Điểm yêu cầu", style="Panel.TLabel").grid(row=1, column=0, sticky="w", padx=(0, 8), pady=(0, 8))
        ttk.Entry(review_grid, textvariable=self.subject_score).grid(row=1, column=1, columnspan=3, sticky="ew", pady=(0, 8))
        ttk.Label(review_grid, text="Buổi học", style="Panel.TLabel").grid(row=2, column=0, sticky="w", padx=(0, 8), pady=(0, 8))
        session_box = ttk.Frame(review_grid, style="Panel.TFrame")
        session_box.grid(row=2, column=1, columnspan=3, sticky="w", pady=(0, 8))
        ttk.Radiobutton(session_box, text="Sáng", variable=self.subject_session, value="Morning").pack(side="left", padx=(0, 12))
        ttk.Radiobutton(session_box, text="Chiều", variable=self.subject_session, value="Afternoon").pack(side="left")
        ttk.Label(review_grid, text="Tiết dạy", style="Panel.TLabel").grid(row=3, column=0, sticky="nw", padx=(0, 8), pady=(0, 8))
        periods_box = ttk.Frame(review_grid, style="Panel.TFrame")
        periods_box.grid(row=3, column=1, columnspan=3, sticky="ew", pady=(0, 8))
        for period in range(1, 11):
            var = tk.BooleanVar(value=False)
            self.subject_period_vars.append(var)
            check = ttk.Checkbutton(periods_box, text=str(period), variable=var)
            check.grid(row=(period - 1) // 5, column=(period - 1) % 5, sticky="w", padx=(0, 14), pady=(0, 4))
        ttk.Label(review_grid, text="Vắng", style="Panel.TLabel").grid(row=4, column=0, sticky="w", padx=(0, 8))
        ttk.Entry(review_grid, textvariable=self.subject_absent).grid(row=4, column=1, columnspan=3, sticky="ew")
        ttk.Label(review_box, text="Ghi chú buổi học", style="Panel.TLabel").pack(anchor="w", pady=(10, 4))
        self.subject_comment = tk.Text(
            review_box,
            wrap="word",
            height=10,
            bg="#ffffff",
            fg="#111827",
            insertbackground="#2563eb",
            relief="flat",
            borderwidth=0,
            highlightthickness=1,
            highlightbackground="#cbd5e1",
            highlightcolor="#2563eb",
            padx=12,
            pady=10,
            font=("Segoe UI", 12),
        )
        self.subject_comment.pack(fill="both", expand=True, pady=(4, 8))
        review_actions = ttk.Frame(review_box, style="Panel.TFrame")
        review_actions.pack(fill="x")
        ttk.Button(review_actions, text="Xem nhận xét cũ", command=self.show_subject_reviews).pack(side="left")
        ttk.Button(
            review_actions,
            text="ĐG hôm nay",
            command=lambda: self.ask_ai_with_prompt("Đánh giá lớp trong ngày hôm nay"),
        ).pack(side="left", padx=(8, 0))
        ttk.Button(
            review_actions,
            text="ĐG tuần",
            command=lambda: self.ask_ai_with_prompt("Đánh giá lớp trong tuần này"),
        ).pack(side="left", padx=(8, 0))
        ttk.Button(review_actions, text="Lưu nhận xét", style="Primary.TButton", command=self.save_subject_review).pack(side="right")

    def _build_admin_tab(self) -> None:
        self.admin_tab.columnconfigure(0, weight=1)
        self.admin_tab.rowconfigure(1, weight=1)

        self.admin_lock_panel = self._panel(self.admin_tab, "Mật khẩu cài đặt")
        self.admin_lock_panel.grid(row=0, column=0, sticky="ew", pady=(0, 12))
        lock_row = ttk.Frame(self.admin_lock_panel, style="Panel.TFrame")
        lock_row.pack(fill="x")
        ttk.Label(lock_row, text="Mật khẩu", style="Panel.TLabel").pack(side="left", padx=(0, 8))
        ttk.Entry(lock_row, textvariable=self.admin_password, show="*").pack(
            side="left",
            fill="x",
            expand=True,
            padx=(0, 8),
        )
        ttk.Button(
            lock_row,
            text="Mở khóa cài đặt",
            style="Primary.TButton",
            command=self.unlock_admin_settings,
        ).pack(side="left")

        self.admin_content = ttk.Frame(self.admin_tab)
        self.admin_content.columnconfigure(0, weight=0, minsize=300)
        self.admin_content.columnconfigure(1, weight=5)
        self.admin_content.rowconfigure(1, weight=1)

        password_box = self._panel(self.admin_content, "Đổi mật khẩu")
        password_box.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 12))
        password_row = ttk.Frame(password_box, style="Panel.TFrame")
        password_row.pack(fill="x")
        ttk.Label(password_row, text="Mật khẩu cũ", style="Panel.TLabel").pack(side="left", padx=(0, 8))
        ttk.Entry(password_row, textvariable=self.admin_old_password, show="*").pack(
            side="left",
            fill="x",
            expand=True,
            padx=(0, 12),
        )
        ttk.Label(password_row, text="Mật khẩu mới", style="Panel.TLabel").pack(side="left", padx=(0, 8))
        ttk.Entry(password_row, textvariable=self.admin_new_password, show="*").pack(
            side="left",
            fill="x",
            expand=True,
            padx=(0, 12),
        )
        ttk.Button(password_row, text="Đổi mật khẩu", command=self.change_admin_password).pack(side="left")

        class_box = self._panel(self.admin_content, "Thêm / sửa lớp")

        self.admin_class_panel = class_box
        class_box.grid(row=1, column=0, sticky="nsew", padx=(0, 12))
        class_box.columnconfigure(0, weight=1)
        self.class_reset_button = ttk.Button(class_box, text="↻", width=3, command=self.clear_class_form)
        self.class_reset_button.place(relx=1.0, x=-10, y=9, anchor="ne")
        self._labeled_entry(class_box, "Tên lớp", self.class_name)
        self._labeled_entry(class_box, "Giáo viên", self.teacher_name)
        class_buttons = ttk.Frame(class_box, style="Panel.TFrame")
        class_buttons.pack(fill="x", pady=(0, 8))
        class_buttons.columnconfigure(0, weight=1)
        class_buttons.columnconfigure(1, weight=1)
        ttk.Button(class_buttons, text="Lưu lớp", style="Primary.TButton", command=self.save_or_update_class).grid(
            row=0, column=0, columnspan=2, sticky="ew", pady=(0, 8)
        )
        ttk.Button(class_buttons, text="Xóa lớp", style="Danger.TButton", command=self.delete_selected_class).grid(
            row=1, column=0, columnspan=2, sticky="ew"
        )

        self.admin_class_tree = ttk.Treeview(class_box, columns=("name", "teacher"), show="headings", height=7)
        self.admin_class_tree.heading("name", text="Lớp")
        self.admin_class_tree.heading("teacher", text="Giáo viên")
        self.admin_class_tree.column("name", width=120)
        self.admin_class_tree.column("teacher", width=120)
        self.admin_class_tree.pack(fill="both", expand=True)
        self.admin_class_tree.bind("<<TreeviewSelect>>", self.on_admin_class_select)

        student_box = self._panel(self.admin_content, "Thêm / sửa học sinh")
        self.admin_student_panel = student_box
        student_box.grid(row=1, column=1, sticky="nsew")
        student_box.columnconfigure(0, weight=1)
        self.student_reset_button = ttk.Button(student_box, text="↻", width=3, command=self.clear_student_form)
        self.student_reset_button.place(relx=1.0, x=-10, y=9, anchor="ne")
        student_form = ttk.Frame(student_box, style="Panel.TFrame")
        student_form.pack(fill="x", pady=(0, 8))
        student_form.columnconfigure(1, weight=2)
        student_form.columnconfigure(3, weight=1)
        student_form.columnconfigure(4, weight=0, minsize=86)
        ttk.Label(student_form, text="Tên học sinh *", style="Panel.TLabel").grid(row=0, column=0, sticky="w", padx=(0, 8), pady=(0, 6))
        ttk.Entry(student_form, textvariable=self.student_name).grid(row=0, column=1, columnspan=3, sticky="ew", pady=(0, 6))
        ttk.Label(student_form, text="Lớp *", style="Panel.TLabel").grid(row=1, column=0, sticky="w", padx=(0, 8), pady=(0, 6))
        ttk.Entry(student_form, textvariable=self.class_name).grid(row=1, column=1, sticky="ew", padx=(0, 12), pady=(0, 6))
        ttk.Label(student_form, text="Vai trò", style="Panel.TLabel").grid(row=1, column=2, sticky="w", padx=(0, 8), pady=(0, 6))
        ttk.Entry(student_form, textvariable=self.student_role).grid(row=1, column=3, sticky="ew", pady=(0, 6))
        self.student_image_status = ttk.Label(student_form, text="Ảnh: chưa chụp", style="Panel.TLabel", wraplength=360)
        self.student_image_status.grid(row=2, column=0, columnspan=2, sticky="w", pady=(0, 2))
        ttk.Button(
            student_form,
            text="Chụp ảnh học sinh",
            style="Primary.TButton",
            command=self.open_student_camera_capture,
        ).grid(row=2, column=2, columnspan=2, sticky="ew", pady=(0, 2))
        self.student_form_preview_frame = tk.Frame(student_form, bg="#020617", width=76, height=76)
        self.student_form_preview_frame.grid(row=0, column=4, rowspan=3, sticky="ne", padx=(10, 0), pady=(0, 2))
        self.student_form_preview_frame.grid_propagate(False)
        self.student_form_preview_label = tk.Label(
            self.student_form_preview_frame,
            text="Chưa\ncó ảnh",
            bg="#020617",
            fg="#d1d5db",
            font=("Segoe UI", 8),
            justify="center",
        )
        self.student_form_preview_label.pack(fill="both", expand=True)
        student_buttons = ttk.Frame(student_box, style="Panel.TFrame")
        student_buttons.pack(fill="x", pady=(0, 8))
        student_buttons.columnconfigure(0, weight=1)
        student_buttons.columnconfigure(1, weight=1)
        ttk.Button(student_buttons, text="Lưu học sinh", style="Primary.TButton", command=self.save_or_update_student).grid(
            row=0, column=0, columnspan=2, sticky="ew", pady=(0, 8)
        )
        ttk.Button(student_buttons, text="Xóa học sinh", style="Danger.TButton", command=self.delete_selected_student).grid(
            row=1, column=0, columnspan=2, sticky="ew"
        )

        search_row = ttk.Frame(student_box, style="Panel.TFrame")
        search_row.pack(fill="x", pady=(0, 8))
        ttk.Label(search_row, text="Tìm kiếm", style="Panel.TLabel").pack(side="left", padx=(0, 8))
        ttk.Entry(search_row, textvariable=self.student_search).pack(side="left", fill="x", expand=True, padx=(0, 8))
        ttk.Button(search_row, text="Xóa", width=6, command=self.clear_student_search).pack(side="left")
        self.student_search.trace_add("write", lambda *_args: self.refresh_students())

        student_table = ttk.Frame(student_box, style="Panel.TFrame")
        student_table.pack(fill="both", expand=True)
        student_table.rowconfigure(0, weight=1)
        student_table.columnconfigure(0, weight=1)
        self.admin_students_tree = ttk.Treeview(
            student_table,
            columns=("id", "stt", "name", "role", "class", "image_status", "image"),
            displaycolumns=("id", "name", "role", "class", "image_status"),
            show="headings",
            height=16,
            style="Dense.Treeview",
        )
        admin_students_y_scroll = ttk.Scrollbar(student_table, orient="vertical", command=self.admin_students_tree.yview)
        self.admin_students_tree.configure(yscrollcommand=admin_students_y_scroll.set)
        for col, text in (
            ("id", "ID"),
            ("name", "Họ tên"),
            ("role", "Vai trò"),
            ("class", "Lớp"),
            ("image_status", "Ảnh"),
        ):
            self.admin_students_tree.heading(col, text=text)
        self.admin_students_tree.column("id", width=50, stretch=False)
        self.admin_students_tree.column("stt", width=55, stretch=False)
        self.admin_students_tree.column("name", width=220)
        self.admin_students_tree.column("role", width=120)
        self.admin_students_tree.column("class", width=100)
        self.admin_students_tree.column("image_status", width=80, stretch=False, anchor="center")
        self.admin_students_tree.column("image", width=260)
        self.admin_students_tree.grid(row=0, column=0, sticky="nsew")
        admin_students_y_scroll.grid(row=0, column=1, sticky="ns")
        self.admin_students_tree.bind("<<TreeviewSelect>>", self.on_admin_student_select)
        self.admin_students_tree.bind("<MouseWheel>", lambda event: self.admin_students_tree.yview_scroll(int(-1 * (event.delta / 120)), "units"))

    def _labeled_entry(self, parent: tk.Widget, label: str, variable: tk.StringVar) -> None:
        ttk.Label(parent, text=label, style="Panel.TLabel").pack(anchor="w")
        ttk.Entry(parent, textvariable=variable).pack(fill="x", pady=(3, 10))

    def refresh_all(self) -> None:
        self.refresh_students()
        self.update_class_info_label()
        self.draw_camera_frame()
        if hasattr(self, "wheel_canvas"):
            self.draw_wheel_idle()
        self.apply_exam_ui()

    def clear_student_search(self) -> None:
        self.student_search.set("")

    def refresh_students(self) -> None:
        self.known_face_templates = None
        all_students = self.db.list_students()
        for tree_name in ("students_tree", "admin_students_tree", "attendance_tree", "state_tree"):
            tree = getattr(self, tree_name, None)
            if tree is not None:
                tree.delete(*tree.get_children())
        for tree_name in ("class_tree", "admin_class_tree"):
            tree = getattr(self, tree_name, None)
            if tree is not None:
                tree.delete(*tree.get_children())

        class_names = []
        class_teacher_map: dict[str, str] = {}
        for class_row in self.db.list_class_rows():
            class_name = str(class_row["name"])
            teacher_name = str(class_row["teacher_name"])
            class_names.append(class_name)
            class_teacher_map[class_name] = teacher_name
            for tree_name in ("class_tree", "admin_class_tree"):
                tree = getattr(self, tree_name, None)
                if tree is not None:
                    tree.insert(
                        "",
                        "end",
                        values=(class_name, teacher_name),
                    )

        self._class_teacher_map = class_teacher_map

        if self.selected_class_name and self.selected_class_name not in class_names:
            self.selected_class_name = ""

        if hasattr(self, "tab_class_combo"):
            all_label = self.localized_text("Tất cả lớp", "All classes")
            self.tab_class_combo["values"] = [all_label] + class_names
            self.tab_class_filter.set(self.selected_class_name if self.selected_class_name in class_names else all_label)

        setting_students = (
            self.db.list_students(self.selected_class_name)
            if self.selected_class_name
            else all_students
        )

        if self.student_list_status is not None:
            class_label = self.selected_class_name or "Tất cả lớp"
            self.student_list_status.configure(
                text=f"Đang xem: {class_label} | {len(setting_students)} học sinh"
            )

        self.attendance_combo["values"] = [f"{student.id} - {student.name}" for student in all_students]
        attendance_labels = {
            "present": "Có mặt",
            "absent": "Vắng",
            "suspected_2d": "Nghi ảnh 2D",
        }
        search_text = self.student_search.get().strip().lower() if hasattr(self, "student_search") else ""
        for student in setting_students:
            image_status = "Có ảnh" if self.student_has_images(student) else "Thiếu"
            values = (
                student.id,
                student.student_number,
                student.name,
                student.role,
                student.class_name,
                image_status,
                student.image_path,
            )
            if hasattr(self, "students_tree"):
                self.students_tree.insert("", "end", values=values)
            searchable_text = " ".join(
                (
                    str(student.id),
                    student.name,
                    student.class_name,
                    student.role,
                    student.student_number,
                )
            ).lower()
            if hasattr(self, "admin_students_tree") and (
                not search_text or search_text in searchable_text
            ):
                self.admin_students_tree.insert("", "end", values=values)
        for student in all_students:
            self.attendance_tree.insert(
                "",
                "end",
                values=(
                    student.id,
                    student.name,
                    student.class_name,
                    attendance_labels.get(student.attendance, student.attendance),
                ),
            )
        self.update_class_info_label()

    def on_students_tree_mousewheel(self, event: tk.Event) -> str:
        self.students_tree.yview_scroll(int(-1 * (event.delta / 120)), "units")
        return "break"

    def update_class_info_label(self) -> None:
        class_name = self.selected_class_name.strip()
        if not class_name:
            if hasattr(self, "class_info_label"):
                self.class_info_label.configure(text="Thông tin lớp: chưa chọn")
            if hasattr(self, "subject_review_class_label"):
                self.subject_review_class_label.configure(text="Lớp hiện tại: chưa chọn")
            return
        count = len(self.db.list_students(class_name))
        if hasattr(self, "class_info_label"):
            self.class_info_label.configure(text=f"Thông tin lớp <{class_name}> | {count} học sinh")
        if hasattr(self, "subject_review_class_label"):
            self.subject_review_class_label.configure(text=f"Lớp hiện tại: {class_name} | {count} học sinh")

    def student_states(self) -> list[StudentState]:
        students = self.random_students_for_current_class()
        if not students:
            demo_names = ["Nguyen Van A", "Tran Van B", "Le Thi C"]
            students = [
                Student(0, name, "Demo", "", "", "absent")
                for name in demo_names
            ]
        states = []
        for index, student in enumerate(students[:8]):
            sleeping = index % 4 == 1 or (self.exam_mode.get() and index % 3 == 1)
            focus = 45 if sleeping else max(70, 100 - index * 5)
            bbox = (45 + (index % 2) * 270, 55 + (index // 2) * 95, 210, 70)
            states.append(StudentState(student.name, sleeping, focus, bbox))
        return states

    def draw_camera_frame(self) -> None:
        if not hasattr(self, "state_tree"):
            return
        if self.camera_connected and self.camera_capture is not None:
            self.draw_live_camera_frame()
            return
        self.draw_no_camera_frame()

    def draw_no_camera_frame(self) -> None:
        self.camera_canvas.delete("all")
        self.state_tree.delete(*self.state_tree.get_children())
        width = max(self.camera_canvas.winfo_width(), 320)
        height = max(self.camera_canvas.winfo_height(), 220)
        self.camera_canvas.create_rectangle(18, 54, width - 18, height - 18, outline="#374151", width=2)
        self.camera_canvas.create_text(
            width // 2,
            28,
            text="Chưa có camera",
            fill="#f87171",
            font=("Segoe UI", 16, "bold"),
        )
        self.camera_canvas.create_text(
            width // 2,
            height // 2,
            text="Chưa có camera",
            fill="#f9fafb",
            font=("Segoe UI", max(28, min(44, width // 18)), "bold"),
        )
        self.camera_canvas.create_text(
            width // 2,
            height // 2 + 48,
            text="Không tìm thấy camera ngoài hoặc camera tích hợp",
            fill="#9ca3af",
            font=("Segoe UI", max(9, min(12, width // 54))),
        )

    def draw_mock_camera_frame(self) -> None:
        self.camera_canvas.delete("all")
        self.state_tree.delete(*self.state_tree.get_children())
        width = max(self.camera_canvas.winfo_width(), 320)
        height = max(self.camera_canvas.winfo_height(), 260)
        mode = "CAMERA TRỰC TIẾP" if self.camera_connected else "CAMERA MÔ PHỎNG"
        status_color = "#38bdf8" if self.camera_connected else "#fbbf24"
        self.camera_canvas.create_rectangle(18, 54, width - 18, height - 18, outline="#374151", width=2)
        self.camera_canvas.create_text(
            width // 2,
            28,
            text=f"{mode} | Nhận diện khuôn mặt -> Theo dõi mắt -> Phát hiện ngủ gật -> Khung phát hiện",
            fill=status_color,
            font=("Segoe UI", 12),
        )

        states = self.student_states()
        columns = 3 if width >= 1100 else 2 if width >= 700 else 1
        margin_x = 42 if width >= 700 else 24
        start_y = 82
        gap_x = 24
        gap_y = 22
        box_w = int((width - margin_x * 2 - gap_x * (columns - 1)) / columns)
        box_w = max(210, min(box_w, 330))
        box_h = 78 if width < 700 else 82

        for index, state in enumerate(states):
            row = index // columns
            col = index % columns
            x = margin_x + col * (box_w + gap_x)
            y = start_y + row * (box_h + gap_y)
            w = box_w
            h = box_h
            state.bbox = (x, y, w, h)
            color = "#ef4444" if state.sleeping else "#22c55e"
            label = f"{state.name} | focus {state.focus_score}"
            if state.sleeping:
                label += " | SLEEPING"
            self.camera_canvas.create_rectangle(x + 6, y + 6, x + w + 6, y + h + 6, outline="#030712")
            self.camera_canvas.create_rectangle(x, y, x + w, y + h, outline=color, width=3)
            face_size = min(58, h - 22)
            face_x = x + 12
            face_y = y + 14
            self.camera_canvas.create_oval(
                face_x,
                face_y,
                face_x + face_size,
                face_y + face_size,
                outline=color,
                width=3,
            )
            self.camera_canvas.create_rectangle(
                face_x - 5,
                face_y - 5,
                face_x + face_size + 5,
                face_y + face_size + 5,
                outline=color,
                width=2,
            )
            self.camera_canvas.create_text(x + 84, y + 22, text=state.name, anchor="w", fill="#f9fafb", font=("Segoe UI", 11, "bold"))
            self.camera_canvas.create_text(x + 84, y + 46, text=label, anchor="w", fill=color)
            self.camera_canvas.create_text(
                x + 84,
                y + h - 18,
                text="phát hiện ngủ gật tối đa" if self.exam_mode.get() else "đang theo dõi",
                anchor="w",
                fill="#9ca3af",
            )
            self.state_tree.insert(
                "",
                "end",
                values=(state.name, state.sleeping, state.focus_score),
            )

    def draw_live_camera_frame(self) -> None:
        if not self.camera_capture:
            return

        try:
            import cv2  # type: ignore
            from PIL import Image, ImageTk  # type: ignore
        except ImportError:
            self.disconnect_camera()
            return

        try:
            ok, frame = self.camera_capture.read()
        except Exception as exc:
            self.handle_camera_error(f"Camera: lỗi đọc khung hình - {exc}")
            return
        if not ok:
            self.camera_frame_failures += 1
            self.camera_status.configure(text="CAM: connected but no frames yet")
            if self.camera_frame_failures >= 12:
                self.handle_camera_error("Camera: mất khung hình")
            else:
                self.schedule_camera_frame()
            return
        self.camera_frame_failures = 0

        try:
            canvas_w = max(self.camera_canvas.winfo_width(), 320)
            canvas_h = max(self.camera_canvas.winfo_height(), 240)
            frame_h, frame_w = frame.shape[:2]
            scale = min(canvas_w / frame_w, canvas_h / frame_h)
            display_w = max(1, int(frame_w * scale))
            display_h = max(1, int(frame_h * scale))
            offset_x = (canvas_w - display_w) // 2
            offset_y = (canvas_h - display_h) // 2

            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            face_boxes = self.analyze_camera_faces(cv2, gray)

            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            image = Image.fromarray(rgb).resize((display_w, display_h), Image.Resampling.BILINEAR)
            self.camera_photo = ImageTk.PhotoImage(image)
        except Exception as exc:
            self.handle_camera_error(f"Camera: lỗi nhận diện khuôn mặt - {exc}")
            return

        self.camera_canvas.delete("all")
        self.state_tree.delete(*self.state_tree.get_children())
        self.camera_canvas.create_rectangle(0, 0, canvas_w, canvas_h, fill="#020617", outline="")
        self.camera_canvas.create_image(offset_x, offset_y, anchor="nw", image=self.camera_photo)
        self.camera_canvas.create_text(
            18,
            18,
            text=f"Camera: đã kết nối nguồn {self.camera_source.get().strip() or '0'} | nhận diện thời gian thực",
            anchor="w",
            fill="#38bdf8",
            font=("Segoe UI", 12, "bold"),
        )

        if len(face_boxes) == 0:
            self.camera_canvas.create_text(
                canvas_w // 2,
                canvas_h - 28,
                text="Không phát hiện khuôn mặt",
                fill="#fbbf24",
                font=("Segoe UI", 12, "bold"),
            )

        drawn_faces: list[tuple[str, tuple[int, int, int, int]]] = []
        for _index, (x, y, w, h) in enumerate(face_boxes, start=1):
            sx = offset_x + int(x * scale)
            sy = offset_y + int(y * scale)
            sw = int(w * scale)
            sh = int(h * scale)
            name = self.recognize_camera_face(cv2, gray, (x, y, w, h))
            display_box = (sx, sy, sw, sh)
            if self.is_duplicate_recognized_face(name, display_box, drawn_faces):
                continue
            drawn_faces.append((name, display_box))
            focus_score = min(100, max(35, int((w * h) / max(frame_w * frame_h, 1) * 900)))
            color = "#22c55e"
            self.camera_canvas.create_rectangle(sx, sy, sx + sw, sy + sh, outline=color, width=3)
            self.camera_canvas.create_rectangle(sx, max(0, sy - 24), sx + max(92, sw), sy, fill="#052e16", outline=color)
            self.camera_canvas.create_text(
                sx + 8,
                max(12, sy - 12),
                text=f"{name} | focus {focus_score}",
                anchor="w",
                fill="#dcfce7",
                font=("Segoe UI", 10, "bold"),
            )
            self.state_tree.insert(
                "",
                "end",
                values=(name, False, focus_score),
            )

        if face_boxes:
            self.camera_status.configure(
                text=f"Camera: đã kết nối nguồn {self.camera_source.get().strip() or '0'} | {len(drawn_faces)} khuôn mặt"
            )
        self.schedule_camera_frame()

    def analyze_camera_faces(self, cv2: object, gray: object) -> list[tuple[int, int, int, int]]:
        now = time.monotonic()
        if now - self.camera_last_analysis_time < self.camera_analysis_interval:
            return self.camera_last_face_boxes

        frame_h, frame_w = gray.shape[:2]
        max_analysis_w = 480
        analysis_scale = min(1.0, max_analysis_w / max(frame_w, 1))
        if analysis_scale < 1.0:
            analysis_gray = cv2.resize(
                gray,
                (int(frame_w * analysis_scale), int(frame_h * analysis_scale)),
                interpolation=cv2.INTER_AREA,
            )
        else:
            analysis_gray = gray

        include_rotations = now - self.camera_last_tilt_analysis_time >= 1.25
        if include_rotations:
            self.camera_last_tilt_analysis_time = now
        min_size = (max(32, int(48 * analysis_scale)), max(32, int(48 * analysis_scale)))
        boxes = self.detect_faces(
            cv2,
            analysis_gray,
            min_size=min_size,
            include_rotations=include_rotations,
            include_profiles=include_rotations,
        )
        if analysis_scale < 1.0:
            mapped_boxes = []
            for x, y, w, h in boxes:
                mapped_boxes.append(
                    (
                        int(x / analysis_scale),
                        int(y / analysis_scale),
                        int(w / analysis_scale),
                        int(h / analysis_scale),
                    )
                )
            boxes = mapped_boxes

        self.camera_last_analysis_time = now
        self.camera_last_face_boxes = boxes
        return boxes

    def recognize_camera_face(self, cv2: object, gray: object, box: tuple[int, int, int, int]) -> str:
        name = self.recognize_student_face(cv2, gray, box)
        key = tuple(int(value / 32) * 32 for value in box)
        now = time.monotonic()

        stale_keys = [
            cache_key
            for cache_key, entry in self.camera_last_recognized.items()
            if isinstance(entry, dict) and now - float(entry.get("time", 0.0)) > 1.2
        ]
        for cache_key in stale_keys:
            self.camera_last_recognized.pop(cache_key, None)

        if name == "noname":
            self.camera_last_recognized.pop(key, None)
            return "noname"

        entry = self.camera_last_recognized.get(key)
        if isinstance(entry, dict) and entry.get("name") == name:
            count = int(entry.get("count", 0)) + 1
        else:
            count = 1
        self.camera_last_recognized[key] = {"name": name, "count": count, "time": now}
        if len(self.camera_last_recognized) > 60:
            self.camera_last_recognized.clear()
        return name if count >= 2 else "noname"

    def handle_camera_error(self, status_text: str) -> None:
        self.disconnect_camera(redraw=False, status_text=status_text)
        self.draw_no_camera_frame()

    def filter_face_boxes(self, faces: object) -> list[tuple[int, int, int, int]]:
        boxes = [tuple(map(int, face)) for face in faces]
        boxes.sort(key=lambda box: box[2] * box[3], reverse=True)
        kept: list[tuple[int, int, int, int]] = []
        for box in boxes:
            if any(self.face_boxes_overlap(box, kept_box) for kept_box in kept):
                continue
            kept.append(box)
        return kept

    def face_boxes_overlap(self, box_a: tuple[int, int, int, int], box_b: tuple[int, int, int, int]) -> bool:
        ax, ay, aw, ah = box_a
        bx, by, bw, bh = box_b
        inter_x = max(0, min(ax + aw, bx + bw) - max(ax, bx))
        inter_y = max(0, min(ay + ah, by + bh) - max(ay, by))
        inter_area = inter_x * inter_y
        min_area = max(1, min(aw * ah, bw * bh))
        if inter_area / min_area >= 0.18:
            return True

        acx = ax + aw / 2
        acy = ay + ah / 2
        bcx = bx + bw / 2
        bcy = by + bh / 2
        center_distance = math.hypot(acx - bcx, acy - bcy)
        larger_side = max(aw, ah, bw, bh)
        size_ratio = min(aw * ah, bw * bh) / max(aw * ah, bw * bh, 1)
        return center_distance < larger_side * 0.72 and size_ratio > 0.35

    def is_duplicate_recognized_face(
        self,
        name: str,
        box: tuple[int, int, int, int],
        drawn_faces: list[tuple[str, tuple[int, int, int, int]]],
    ) -> bool:
        if name == "noname":
            return False
        for drawn_name, drawn_box in drawn_faces:
            if drawn_name != name:
                continue
            if self.face_boxes_overlap(box, drawn_box):
                return True

            x, y, w, h = box
            dx, dy, dw, dh = drawn_box
            center_distance = math.hypot((x + w / 2) - (dx + dw / 2), (y + h / 2) - (dy + dh / 2))
            if center_distance < max(w, h, dw, dh) * 1.1:
                return True
        return False

    def get_face_detector(self, cv2: object) -> object:
        if self.face_detector is None:
            cascade_path = cv2.data.haarcascades + "haarcascade_frontalface_default.xml"
            self.face_detector = cv2.CascadeClassifier(cascade_path)
        return self.face_detector

    def get_profile_face_detector(self, cv2: object) -> object:
        if self.profile_face_detector is None:
            cascade_path = cv2.data.haarcascades + "haarcascade_profileface.xml"
            self.profile_face_detector = cv2.CascadeClassifier(cascade_path)
        return self.profile_face_detector

    def detector_is_ready(self, detector: object) -> bool:
        try:
            return not bool(detector.empty())
        except AttributeError:
            return True

    def rotate_image_for_detection(self, cv2: object, gray: object, angle: int) -> tuple[object, object | None]:
        if angle == 0:
            return gray, None
        height, width = gray.shape[:2]
        center = (width / 2, height / 2)
        matrix = cv2.getRotationMatrix2D(center, angle, 1.0)
        rotated = cv2.warpAffine(gray, matrix, (width, height), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        return rotated, cv2.invertAffineTransform(matrix)

    def map_rotated_box_to_original(
        self,
        cv2: object,
        box: tuple[int, int, int, int],
        inverse_matrix: object | None,
        image_width: int,
        image_height: int,
    ) -> tuple[int, int, int, int]:
        x, y, w, h = box
        if inverse_matrix is None:
            return x, y, w, h
        points = [
            (x, y),
            (x + w, y),
            (x, y + h),
            (x + w, y + h),
        ]
        mapped = []
        for px, py in points:
            ox = inverse_matrix[0][0] * px + inverse_matrix[0][1] * py + inverse_matrix[0][2]
            oy = inverse_matrix[1][0] * px + inverse_matrix[1][1] * py + inverse_matrix[1][2]
            mapped.append((ox, oy))
        xs = [point[0] for point in mapped]
        ys = [point[1] for point in mapped]
        left = max(0, int(min(xs)))
        top = max(0, int(min(ys)))
        right = min(image_width, int(max(xs)))
        bottom = min(image_height, int(max(ys)))
        return left, top, max(1, right - left), max(1, bottom - top)

    def detect_faces(
        self,
        cv2: object,
        gray: object,
        min_size: tuple[int, int] = (48, 48),
        include_rotations: bool = True,
        include_profiles: bool = True,
    ) -> list[tuple[int, int, int, int]]:
        image_height, image_width = gray.shape[:2]
        detections: list[tuple[int, int, int, int]] = []
        detectors = [(self.get_face_detector(cv2), False, (0, -12, 12) if include_rotations else (0,))]
        if include_profiles:
            detectors.extend(
                (
                    (self.get_profile_face_detector(cv2), False, (0, -18, 18) if include_rotations else (0,)),
                    (self.get_profile_face_detector(cv2), True, (0, -18, 18) if include_rotations else (0,)),
                )
            )
        for detector, flipped, angles in detectors:
            if not self.detector_is_ready(detector):
                continue
            source = cv2.flip(gray, 1) if flipped else gray
            for angle in angles:
                rotated, inverse_matrix = self.rotate_image_for_detection(cv2, source, angle)
                faces = detector.detectMultiScale(
                    rotated,
                    scaleFactor=1.08,
                    minNeighbors=5,
                    minSize=min_size,
                )
                for face in faces:
                    box = tuple(map(int, face))
                    x, y, w, h = self.map_rotated_box_to_original(
                        cv2,
                        box,
                        inverse_matrix,
                        image_width,
                        image_height,
                    )
                    if flipped:
                        x = image_width - x - w
                    box = self.clamp_face_box((x, y, w, h), image_width, image_height)
                    if self.face_box_score(cv2, gray, box) > 0:
                        detections.append(box)
        filtered = self.filter_face_boxes(detections)
        return self.refine_face_boxes(cv2, gray, filtered)

    def refine_face_boxes(self, cv2: object, gray: object, boxes: list[tuple[int, int, int, int]]) -> list[tuple[int, int, int, int]]:
        if len(boxes) <= 1:
            return boxes
        image_height, image_width = gray.shape[:2]
        image_area = max(image_width * image_height, 1)
        scored = [(self.face_box_score(cv2, gray, box), box) for box in boxes]
        scored = [(score, box) for score, box in scored if score > 0]
        if not scored:
            return []
        max_area = max(box[2] * box[3] for _score, box in scored)
        max_area_ratio = max_area / image_area
        refined: list[tuple[int, int, int, int]] = []
        for score, box in scored:
            area = box[2] * box[3]
            if max_area_ratio > 0.025 and area < max_area * 0.35 and score < 0.89:
                continue
            refined.append(box)
        refined.sort(key=lambda box: box[2] * box[3], reverse=True)
        return refined[:8]

    def clamp_face_box(
        self,
        box: tuple[int, int, int, int],
        image_width: int,
        image_height: int,
    ) -> tuple[int, int, int, int]:
        x, y, w, h = box
        x = max(0, min(x, image_width - 1))
        y = max(0, min(y, image_height - 1))
        w = max(1, min(w, image_width - x))
        h = max(1, min(h, image_height - y))
        return x, y, w, h

    def padded_face_crop(self, gray: object, box: tuple[int, int, int, int], padding_ratio: float = 0.18) -> object:
        image_height, image_width = gray.shape[:2]
        x, y, w, h = box
        pad_x = int(w * padding_ratio)
        pad_y = int(h * padding_ratio)
        left = max(0, x - pad_x)
        top = max(0, y - pad_y)
        right = min(image_width, x + w + pad_x)
        bottom = min(image_height, y + h + pad_y)
        return gray[top:bottom, left:right]

    def face_box_score(self, cv2: object, gray: object, box: tuple[int, int, int, int]) -> float:
        image_height, image_width = gray.shape[:2]
        x, y, w, h = box
        if w <= 0 or h <= 0:
            return 0.0
        aspect_ratio = w / max(h, 1)
        if aspect_ratio < 0.55 or aspect_ratio > 1.65:
            return 0.0
        area_ratio = (w * h) / max(image_width * image_height, 1)
        if area_ratio < 0.0012:
            return 0.0
        gray_face = self.padded_face_crop(gray, box)
        quality = self.face_image_quality(cv2, gray_face)
        if quality <= 0:
            return 0.0
        area_score = min(area_ratio / 0.08, 1.0)
        return quality * 0.72 + area_score * 0.28

    def normalize_face_image(self, cv2: object, gray_face: object) -> object:
        resized = cv2.resize(gray_face, (80, 80))
        return cv2.equalizeHist(resized)

    def face_lbp_histogram(self, cv2: object, gray_face: object) -> object:
        import numpy as np  # type: ignore

        image = self.normalize_face_image(cv2, gray_face)
        center = image[1:-1, 1:-1]
        codes = np.zeros(center.shape, dtype=np.uint8)
        neighbors = (
            image[:-2, :-2],
            image[:-2, 1:-1],
            image[:-2, 2:],
            image[1:-1, 2:],
            image[2:, 2:],
            image[2:, 1:-1],
            image[2:, :-2],
            image[1:-1, :-2],
        )
        for bit, neighbor in enumerate(neighbors):
            codes |= ((neighbor >= center).astype(np.uint8) << bit)
        hist = np.bincount(codes.ravel(), minlength=256).astype("float32")
        total = float(hist.sum())
        if total:
            hist /= total
        return hist

    def face_hog_histogram(self, cv2: object, gray_face: object) -> object:
        import numpy as np  # type: ignore

        image = self.normalize_face_image(cv2, gray_face)
        grad_x = cv2.Sobel(image, cv2.CV_32F, 1, 0, ksize=3)
        grad_y = cv2.Sobel(image, cv2.CV_32F, 0, 1, ksize=3)
        magnitude, angle = cv2.cartToPolar(grad_x, grad_y, angleInDegrees=True)
        bins = np.int32((angle % 180) / 20)
        features = []
        for top in range(0, 80, 20):
            for left in range(0, 80, 20):
                hist = np.zeros(9, dtype="float32")
                cell_bins = bins[top : top + 20, left : left + 20]
                cell_magnitude = magnitude[top : top + 20, left : left + 20]
                for index in range(9):
                    hist[index] = cell_magnitude[cell_bins == index].sum()
                total = float(hist.sum())
                if total:
                    hist /= total
                features.extend(hist)
        return np.array(features, dtype="float32")

    def face_signature(self, cv2: object, gray_face: object) -> dict[str, object]:
        return {
            "image": self.normalize_face_image(cv2, gray_face),
            "hist": self.face_lbp_histogram(cv2, gray_face),
            "hog": self.face_hog_histogram(cv2, gray_face),
        }

    def face_image_quality(self, cv2: object, gray_face: object) -> float:
        if gray_face is None or gray_face.size == 0:
            return 0.0
        height, width = gray_face.shape[:2]
        if width < 48 or height < 48:
            return 0.0
        sharpness = float(cv2.Laplacian(gray_face, cv2.CV_64F).var())
        brightness = float(gray_face.mean())
        if brightness < 35 or brightness > 225:
            return 0.0
        brightness_score = 1.0 - min(abs(brightness - 125) / 125, 1.0)
        sharpness_score = min(sharpness / 120, 1.0)
        return sharpness_score * 0.75 + brightness_score * 0.25

    def extract_face_template(self, cv2: object, image_path: Path) -> object | None:
        image = cv2.imread(str(image_path))
        if image is None:
            return None
        return self.extract_face_template_from_image(cv2, image)

    def extract_face_template_from_bytes(self, cv2: object, image_data: bytes) -> object | None:
        try:
            import numpy as np  # type: ignore

            buffer = np.frombuffer(image_data, dtype=np.uint8)
            image = cv2.imdecode(buffer, cv2.IMREAD_COLOR)
        except Exception:
            return None
        if image is None:
            return None
        return self.extract_face_template_from_image(cv2, image)

    def extract_face_template_from_image(self, cv2: object, image: object) -> object | None:
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        faces = self.detect_faces(cv2, gray, min_size=(48, 48), include_rotations=True)
        candidates = []
        for x, y, w, h in faces:
            box = (x, y, w, h)
            score = self.face_box_score(cv2, gray, box)
            if score > 0:
                gray_face = self.padded_face_crop(gray, box)
                candidates.append((score, w * h, gray_face))
        if not candidates:
            return None
        _score, _area, best_face = max(candidates, key=lambda item: (item[0], item[1]))
        return self.face_signature(cv2, best_face)

    def encode_frame_jpeg(self, cv2: object, frame: object) -> bytes:
        ok, buffer = cv2.imencode(".jpg", frame)
        if not ok:
            return b""
        return bytes(buffer)

    def migrate_file_images_to_sqlite(self) -> None:
        for student in self.db.list_students():
            if self.db.student_image_count(student.id):
                continue
            images: list[bytes] = []
            for path in self.student_image_files(student.image_path)[:5]:
                try:
                    images.append(path.read_bytes())
                except OSError:
                    continue
            if images:
                self.db.replace_student_images(student.id, images)

    def resolve_student_image_path(self, image_path: str) -> Path:
        path = Path(image_path.strip())
        if path.is_absolute():
            return path
        return DB_PATH.parent / path

    def image_extensions(self) -> set[str]:
        return {".jpg", ".jpeg", ".png", ".webp"}

    def roster_root(self) -> Path:
        return CLASS_DATA_ROOT

    def local_autosave(self, reason: str) -> None:
        try:
            self.export_excel_report(reason)
            self.db.set_setting("excel_report_last_error", "")
        except Exception as exc:
            self.db.set_setting("excel_report_last_error", str(exc))

    def export_excel_report(self, reason: str = "manual") -> Path:
        from openpyxl import Workbook  # type: ignore
        from openpyxl.styles import Alignment, Font, PatternFill
        from openpyxl.utils import get_column_letter  # type: ignore

        EXCEL_REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
        workbook = Workbook()
        default_sheet = workbook.active
        workbook.remove(default_sheet)

        header_fill = PatternFill("solid", fgColor="1F4E79")
        header_font = Font(color="FFFFFF", bold=True)
        title_font = Font(size=14, bold=True, color="1F2937")
        muted_font = Font(color="6B7280")

        def clean(value: object) -> object:
            if value is None:
                return ""
            return value

        def add_sheet(title: str, headers: list[str], rows: list[tuple[object, ...]]) -> None:
            sheet = workbook.create_sheet(title)
            sheet.append([f"SmartClass - {title}"])
            sheet.append([f"Cập nhật: {time.strftime('%Y-%m-%d %H:%M:%S')}"])
            sheet.append([f"Lý do: {reason}"])
            sheet.append([])
            sheet.append(headers)
            for row in rows:
                sheet.append([clean(value) for value in row])

            sheet["A1"].font = title_font
            sheet["A2"].font = muted_font
            sheet["A3"].font = muted_font
            sheet.freeze_panes = "A6"
            sheet.auto_filter.ref = sheet.dimensions
            for cell in sheet[5]:
                cell.fill = header_fill
                cell.font = header_font
                cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
            for row in sheet.iter_rows(min_row=6):
                for cell in row:
                    cell.alignment = Alignment(vertical="top", wrap_text=True)
            for column in sheet.columns:
                max_length = 0
                column_letter = get_column_letter(column[0].column)
                for cell in column:
                    max_length = max(max_length, len(str(cell.value or "")))
                sheet.column_dimensions[column_letter].width = min(max(max_length + 2, 10), 42)

        with self.db.connect() as conn:
            class_rows = conn.execute(
                """
                SELECT classes.id,
                       classes.name,
                       COALESCE(teachers.name, '') AS teacher_name,
                       classes.created_at
                FROM classes
                LEFT JOIN teachers ON teachers.id = classes.teacher_id
                ORDER BY classes.name
                """
            ).fetchall()
            student_rows = conn.execute(
                """
                SELECT students.id,
                       students.student_number,
                       students.name,
                       students.class_name,
                       students.role,
                       students.attendance,
                       COUNT(student_images.id) AS image_count,
                       students.created_at
                FROM students
                LEFT JOIN student_images ON student_images.student_id = students.id
                GROUP BY students.id
                ORDER BY students.class_name, CAST(students.student_number AS INTEGER), students.name
                """
            ).fetchall()
            attendance_rows = conn.execute(
                """
                SELECT attendance_logs.id,
                       students.student_number,
                       COALESCE(students.name, '') AS student_name,
                       COALESCE(students.class_name, '') AS class_name,
                       attendance_logs.status,
                       attendance_logs.anti_spoof_passed,
                       attendance_logs.created_at
                FROM attendance_logs
                LEFT JOIN students ON students.id = attendance_logs.student_id
                ORDER BY datetime(attendance_logs.created_at) DESC, attendance_logs.id DESC
                """
            ).fetchall()
            review_rows = conn.execute(
                """
                SELECT id,
                       class_name,
                       teacher,
                       subject,
                       session,
                       periods,
                       required_score,
                       absent,
                       comment,
                       created_at
                FROM subject_reviews
                ORDER BY datetime(created_at) DESC, id DESC
                """
            ).fetchall()

        add_sheet(
            "Lop",
            ["ID", "Lớp", "Giáo viên", "Ngày tạo"],
            [tuple(row) for row in class_rows],
        )
        add_sheet(
            "Hoc sinh",
            ["ID", "STT", "Họ tên", "Lớp", "Chức vụ", "Điểm danh", "Số ảnh", "Ngày tạo"],
            [tuple(row) for row in student_rows],
        )
        add_sheet(
            "Diem danh",
            ["ID", "STT", "Họ tên", "Lớp", "Trạng thái", "Xác thực người thật", "Thời gian"],
            [tuple(row) for row in attendance_rows],
        )
        add_sheet(
            "Nhan xet tiet hoc",
            ["ID", "Lớp", "GVBM", "Tiết học", "Buổi", "Tiết dạy", "Điểm yêu cầu", "Vắng", "Ghi chú", "Thời gian"],
            [tuple(row) for row in review_rows],
        )

        temp_path = EXCEL_REPORT_PATH.with_suffix(".tmp.xlsx")
        workbook.save(temp_path)
        temp_path.replace(EXCEL_REPORT_PATH)
        return EXCEL_REPORT_PATH

    def parse_info_file(self, path: Path) -> dict[str, str]:
        if not path.exists() or not path.is_file():
            return {}
        info: dict[str, str] = {}
        try:
            for raw_line in path.read_text(encoding="utf-8").splitlines():
                line = raw_line.strip()
                if not line or line.startswith("#"):
                    continue
                if ":" in line:
                    key, value = line.split(":", 1)
                elif "=" in line:
                    key, value = line.split("=", 1)
                else:
                    continue
                info[key.strip().lower()] = value.strip()
        except OSError:
            return {}
        except UnicodeDecodeError:
            try:
                for raw_line in path.read_text(encoding="utf-8-sig").splitlines():
                    line = raw_line.strip()
                    if not line or line.startswith("#"):
                        continue
                    if ":" in line:
                        key, value = line.split(":", 1)
                    elif "=" in line:
                        key, value = line.split("=", 1)
                    else:
                        continue
                    info[key.strip().lower()] = value.strip()
            except (OSError, UnicodeDecodeError):
                return {}
        return info

    def student_folder_image_path(self, student_dir: Path) -> str:
        images_dir = student_dir / "images"
        if images_dir.exists() and any(
            item.is_file() and item.suffix.lower() in self.image_extensions()
            for item in images_dir.iterdir()
        ):
            return str(images_dir)
        return str(student_dir)

    def class_workbook_path(self, class_dir: Path) -> Path | None:
        preferred = class_dir / f"{class_dir.name}.xlsx"
        if preferred.exists():
            return preferred
        workbooks = sorted(
            item for item in class_dir.iterdir()
            if item.is_file() and item.suffix.lower() == ".xlsx" and not item.name.startswith("~$")
        )
        return workbooks[0] if workbooks else None

    def normalize_header(self, value: object) -> str:
        text = unicodedata.normalize("NFD", str(value or "").strip().lower())
        text = "".join(ch for ch in text if unicodedata.category(ch) != "Mn")
        return (
            text.replace(" ", "")
            .replace("_", "")
            .replace("-", "")
            .replace("ọ", "o")
            .replace("ớ", "o")
            .replace("ờ", "o")
            .replace("ợ", "o")
            .replace("ô", "o")
            .replace("ê", "e")
            .replace("ế", "e")
            .replace("ề", "e")
            .replace("ệ", "e")
            .replace("á", "a")
            .replace("à", "a")
            .replace("ạ", "a")
            .replace("ả", "a")
            .replace("ã", "a")
            .replace("ă", "a")
            .replace("ắ", "a")
            .replace("ằ", "a")
            .replace("ặ", "a")
            .replace("đ", "d")
            .replace("í", "i")
            .replace("ì", "i")
            .replace("ị", "i")
            .replace("ú", "u")
            .replace("ù", "u")
            .replace("ụ", "u")
            .replace("ư", "u")
            .replace("ý", "y")
        )

    def parse_class_workbook(self, class_dir: Path) -> list[tuple[str, str, str, str, str, str]]:
        workbook_path = self.class_workbook_path(class_dir)
        if workbook_path is None:
            return []
        try:
            from openpyxl import load_workbook  # type: ignore
        except ImportError:
            return []
        workbook = None
        try:
            workbook = load_workbook(workbook_path, read_only=True, data_only=True)
            sheet = workbook.active
            rows = list(sheet.iter_rows(values_only=True))
        except Exception:
            return []
        finally:
            try:
                if workbook is not None:
                    workbook.close()
            except Exception:
                pass

        class_name = workbook_path.stem or class_dir.name
        teacher_name = ""
        header_index = 0
        header_map: dict[str, int] = {}
        name_headers = {"ten", "hoten", "hovaten", "name", "student", "studentname", "hocsinh"}
        number_headers = {"stt", "so", "sothutu", "number", "no"}
        role_headers = {"chucvu", "vaitro", "role", "position"}
        teacher_headers = {"giaovien", "teacher", "gvbm", "tengv", "giaovienbomon"}
        image_headers = {"anh", "image", "imagepath", "duongdananh", "folderanh"}

        for index, row in enumerate(rows[:10]):
            normalized = [self.normalize_header(cell) for cell in row]
            for pos, cell in enumerate(normalized):
                value = next((str(item).strip() for item in row[pos + 1:] if item), "")
                if cell == "lop" and value:
                    class_name = value
                elif cell in {"gvcn", "giaovienchunhiem", "giaovien"} and value:
                    teacher_name = value
            if any(cell in name_headers for cell in normalized):
                header_index = index
                header_map = {name: pos for pos, name in enumerate(normalized) if name}
                break

        name_col = next((header_map[name] for name in name_headers if name in header_map), None)
        number_col = next((header_map[name] for name in number_headers if name in header_map), None)
        role_col = next((header_map[name] for name in role_headers if name in header_map), None)
        teacher_col = next((header_map[name] for name in teacher_headers if name in header_map), None)
        image_col = next((header_map[name] for name in image_headers if name in header_map), None)
        if name_col is None:
            name_col = 0
            header_index = -1

        roster: list[tuple[str, str, str, str, str, str]] = []
        for row in rows[header_index + 1:]:
            if name_col >= len(row):
                continue
            student_name = str(row[name_col] or "").strip()
            if not student_name:
                continue
            student_number = ""
            role = ""
            if number_col is not None and number_col < len(row) and row[number_col] is not None:
                student_number = str(row[number_col]).strip()
            if role_col is not None and role_col < len(row) and row[role_col] is not None:
                role = str(row[role_col]).strip()
                if role.lower() == "x":
                    role = ""
            if teacher_col is not None and teacher_col < len(row) and row[teacher_col]:
                teacher_name = str(row[teacher_col]).strip()
            student_dir = class_dir / student_name
            if image_col is not None and image_col < len(row) and row[image_col]:
                image_path = str(row[image_col]).strip()
                if not Path(image_path).is_absolute():
                    image_path = str(class_dir / image_path)
            else:
                image_path = self.student_folder_image_path(student_dir)
            roster.append((class_name.strip(), teacher_name.strip(), student_name, image_path, student_number, role))
        return roster

    def scan_roster_folders(self) -> list[tuple[str, str, str, str, str, str]]:
        root = self.roster_root()
        if not root.exists():
            return []
        roster: list[tuple[str, str, str, str, str, str]] = []
        for class_dir in sorted(item for item in root.iterdir() if item.is_dir()):
            workbook_roster = self.parse_class_workbook(class_dir)
            seen_students = {self.normalize_header(row[2]) for row in workbook_roster}
            if workbook_roster:
                roster.extend(workbook_roster)
            class_name = class_dir.name
            for student_dir in sorted(item for item in class_dir.iterdir() if item.is_dir()):
                if student_dir.name.lower() == "images":
                    continue
                info_files = sorted(item for item in student_dir.iterdir() if item.is_file() and item.suffix.lower() == ".txt")
                info = self.parse_info_file(info_files[0]) if info_files else {}
                student_name = (
                    info.get("ten")
                    or info.get("tên")
                    or info.get("name")
                    or student_dir.name
                ).strip()
                if not student_name:
                    continue
                if self.normalize_header(student_name) in seen_students:
                    continue
                student_class = (
                    info.get("lop")
                    or info.get("lớp")
                    or info.get("class")
                    or class_name
                ).strip()
                role = (
                    info.get("chuc vu")
                    or info.get("chức vụ")
                    or info.get("role")
                    or ""
                ).strip()
                roster.append((student_class, "", student_name, self.student_folder_image_path(student_dir), "", role))
        return roster

    def sync_roster_from_files(self, show_message: bool = True) -> None:
        roster = self.scan_roster_folders()
        if not roster:
            if show_message:
                messagebox.showinfo(
                    "Data Sync",
                    f"No data found in {self.roster_root()}.\nCreate class/student folders, then import again.",
                )
            return
        self.db.clear_roster()
        classes: dict[str, str] = {}
        for class_name, teacher_name, student_name, image_path, student_number, role in roster:
            if not class_name or not student_name:
                continue
            classes[class_name] = teacher_name
            self.db.add_student(student_name, class_name, image_path, student_number, role)
        for class_name, teacher_name in classes.items():
            self.db.upsert_class(class_name, teacher_name)
        self.known_face_templates = None
        if self.selected_class_name and self.selected_class_name not in classes:
            self.selected_class_name = ""
        if show_message:
            messagebox.showinfo(
                "Data Sync",
                f"Đã nhập {len(roster)} học sinh.\nNguồn cục bộ: {self.roster_root()}",
            )
        if "students_tree" in self.__dict__:
            self.refresh_all()
        self.remember_roster_signature(self.roster_files_signature())

    def roster_files_signature(self) -> str:
        root = self.roster_root()
        if not root.exists():
            return ""
        parts = []
        try:
            items = sorted(root.rglob("*"), key=lambda item: str(item).lower())
        except OSError:
            return ""
        for item in items:
            try:
                stat = item.stat()
            except OSError:
                continue
            relative = item.relative_to(root).as_posix()
            kind = "d" if item.is_dir() else "f"
            parts.append(f"{kind}:{relative}:{stat.st_mtime_ns}:{stat.st_size}")
        return "|".join(parts)

    def remember_roster_signature(self, signature: str) -> None:
        self.last_roster_signature = signature
        self.db.set_setting("roster_signature", signature)

    def auto_sync_roster_from_files(self) -> None:
        return

    def schedule_auto_roster_sync(self) -> None:
        return

    def safe_path_segment(self, value: str, fallback: str = "student") -> str:
        safe = "".join(ch for ch in value.strip() if ch.isalnum() or ch in ("-", "_"))
        return safe or fallback

    def student_file_prefix(self, student_name: str) -> str:
        return self.safe_path_segment(student_name, "student")

    def captures_root(self) -> Path:
        return DB_PATH.parent / "captures"

    def student_media_dir(self, class_name: str, student_name: str) -> Path:
        class_dir = self.safe_path_segment(class_name, "Default")
        student_dir = self.safe_path_segment(student_name, "student")
        return self.roster_root() / class_dir / student_dir / "images"

    def pending_media_dir(self, name: str) -> Path:
        timestamp = int(time.time())
        safe_name = self.safe_path_segment(name)
        return self.captures_root() / "pending" / f"{safe_name}_{timestamp}"

    def is_app_capture_path(self, path: Path) -> bool:
        try:
            path.resolve().relative_to(self.captures_root().resolve())
            return True
        except ValueError:
            return False

    def is_local_roster_path(self, path: Path) -> bool:
        try:
            path.resolve().relative_to(self.roster_root().resolve())
            return True
        except (OSError, ValueError):
            return False

    def delete_app_capture_path(self, image_path: str) -> None:
        if not image_path.strip():
            return
        path = self.resolve_student_image_path(image_path)
        if not self.is_app_capture_path(path) or not path.exists():
            return
        try:
            if path.is_dir():
                shutil.rmtree(path)
            else:
                path.unlink()
        except OSError:
            pass

    def student_image_files(self, image_path: str) -> list[Path]:
        if not image_path.strip():
            return []
        path = self.resolve_student_image_path(image_path)
        if not path.exists() or not (self.is_local_roster_path(path) or self.is_app_capture_path(path)):
            return []
        if path.is_dir():
            return sorted(
                item
                for item in path.iterdir()
                if item.is_file() and item.suffix.lower() in self.image_extensions()
            )
        if path.suffix.lower() in self.image_extensions():
            return [path]
        return []

    def student_front_image_file(self, image_path: str) -> Path | None:
        files = self.student_image_files(image_path)
        return files[0] if files else None

    def student_has_images(self, student: Student) -> bool:
        return bool(self.db.student_image_count(student.id) or self.student_image_files(student.image_path))

    def current_form_image_count(self) -> int:
        if self.selected_student_id is not None:
            db_count = self.db.student_image_count(self.selected_student_id)
            return db_count or len(self.student_image_files(self.student_image.get()))
        return len(self.pending_student_images)

    def current_form_first_image(self) -> bytes | None:
        if self.selected_student_id is not None:
            image_data = self.db.first_student_image(self.selected_student_id)
            if image_data:
                return image_data
            image_file = self.student_front_image_file(self.student_image.get().strip())
            if image_file is not None:
                try:
                    return image_file.read_bytes()
                except OSError:
                    return None
        return self.pending_student_images[0] if self.pending_student_images else None

    def update_student_image_preview(self) -> None:
        if not hasattr(self, "student_preview_label") and not hasattr(self, "student_form_preview_label"):
            return
        image_data = self.current_form_first_image()
        if image_data is None:
            self.student_preview_photo = None
            self.student_form_preview_photo = None
            if hasattr(self, "student_preview_label"):
                self.student_preview_label.configure(
                    image="",
                    text="Chọn học sinh để xem ảnh" if self.selected_student_id is None else "Chưa có ảnh",
                    bg="#020617",
                    fg="#d1d5db",
                )
            if hasattr(self, "student_form_preview_label"):
                self.student_form_preview_label.configure(
                    image="",
                    text="Chưa\ncó ảnh",
                    bg="#020617",
                    fg="#d1d5db",
                )
            return
        try:
            from PIL import Image, ImageTk  # type: ignore

            image = Image.open(io.BytesIO(image_data))
            image.thumbnail((122, 144), Image.Resampling.LANCZOS)
            self.student_preview_photo = ImageTk.PhotoImage(image)
            if hasattr(self, "student_preview_label"):
                self.student_preview_label.configure(image=self.student_preview_photo, text="")
            form_image = Image.open(io.BytesIO(image_data))
            form_image.thumbnail((68, 68), Image.Resampling.LANCZOS)
            self.student_form_preview_photo = ImageTk.PhotoImage(form_image)
            if hasattr(self, "student_form_preview_label"):
                self.student_form_preview_label.configure(image=self.student_form_preview_photo, text="")
        except (OSError, ImportError, tk.TclError):
            self.student_preview_photo = None
            self.student_form_preview_photo = None
            if hasattr(self, "student_preview_label"):
                self.student_preview_label.configure(
                    image="",
                    text="Không đọc được ảnh",
                    bg="#020617",
                    fg="#fca5a5",
                )
            if hasattr(self, "student_form_preview_label"):
                self.student_form_preview_label.configure(
                    image="",
                    text="Lỗi\nảnh",
                    bg="#020617",
                    fg="#fca5a5",
                )

    def unique_image_target(self, target_dir: Path, student_name: str, suffix: str, index: int = 1) -> Path:
        timestamp = int(time.time())
        prefix = self.student_file_prefix(student_name)
        target = target_dir / f"{prefix}_{timestamp}_{index}{suffix.lower()}"
        counter = index
        while target.exists():
            counter += 1
            target = target_dir / f"{prefix}_{timestamp}_{counter}{suffix.lower()}"
        return target

    def import_images_to_student_dir(
        self,
        image_paths: list[str],
        class_name: str,
        student_name: str,
        replace_existing: bool = False,
    ) -> str:
        return ""

    def write_student_profile_file(self, class_name: str, student_name: str, role: str) -> None:
        return

    def move_pending_images_to_student_dir(self, image_path: str, class_name: str, student_name: str) -> str:
        return image_path.strip()

    def load_known_face_templates(self, cv2: object) -> list[dict[str, object]]:
        if self.known_face_templates is not None:
            return self.known_face_templates

        class_name = self.selected_class_name.strip()
        students = self.db.list_students(class_name) if class_name else self.db.list_students()
        profiles: list[dict[str, object]] = []
        for student in students:
            templates = []
            files = []
            for index, image_data in enumerate(self.db.student_images(student.id, limit=5), start=1):
                template = self.extract_face_template_from_bytes(cv2, image_data)
                if template is None:
                    continue
                templates.append(template)
                files.append(f"sqlite:{student.id}:{index}")
            if not templates:
                for path in self.student_image_files(student.image_path)[:5]:
                    template = self.extract_face_template(cv2, path)
                    if template is None:
                        continue
                    templates.append(template)
                    files.append(str(path))
            if templates:
                profiles.append(
                    {
                        "name": student.name,
                        "class_name": student.class_name,
                        "templates": templates,
                        "files": files,
                    }
                )

        self.known_face_templates = profiles
        return profiles

    def recognize_student_face(self, cv2: object, gray_frame: object, face_box: tuple[int, int, int, int]) -> str:
        profiles = self.load_known_face_templates(cv2)
        if not profiles:
            return "noname"

        x, y, w, h = face_box
        try:
            gray_face = self.padded_face_crop(gray_frame, (x, y, w, h))
            if self.face_image_quality(cv2, gray_face) == 0:
                return "noname"
            current = self.face_signature(cv2, gray_face)
            flipped_face = cv2.flip(gray_face, 1)
            current_flipped = self.face_signature(cv2, flipped_face)
            best_name = "noname"
            best_score = -1.0
            second_score = -1.0
            for profile in profiles:
                scores = []
                for template in profile["templates"]:
                    scores.append(self.face_match_score(cv2, current, template))
                    scores.append(self.face_match_score(cv2, current_flipped, template))
                top_scores = sorted(scores, reverse=True)[:3]
                average_top = sum(top_scores) / len(top_scores)
                profile_score = top_scores[0] * 0.7 + average_top * 0.3
                if profile_score > best_score:
                    second_score = best_score
                    best_score = profile_score
                    best_name = str(profile["name"])
                elif profile_score > second_score:
                    second_score = profile_score
        except Exception:
            return "noname"

        threshold = 0.44 if len(profiles) == 1 else 0.56
        if best_score < threshold:
            return "noname"
        if len(profiles) > 1 and second_score > 0 and best_score - second_score < 0.045:
            return "noname"
        return best_name

    def face_match_score(self, cv2: object, current: object, template: object) -> float:
        import numpy as np  # type: ignore

        if not isinstance(current, dict):
            current = {"image": current, "hist": None}
        if not isinstance(template, dict):
            template = {"image": template, "hist": None}

        image_score = float(cv2.matchTemplate(current["image"], template["image"], cv2.TM_CCOEFF_NORMED)[0][0])
        image_score = max(0.0, min(1.0, (image_score + 1.0) / 2.0))

        current_hist = current.get("hist")
        template_hist = template.get("hist")
        current_hog = current.get("hog")
        template_hog = template.get("hog")
        if current_hist is None or template_hist is None:
            return image_score

        denominator = current_hist + template_hist + 1e-8
        chi_square = float(0.5 * np.sum(((current_hist - template_hist) ** 2) / denominator))
        hist_score = max(0.0, min(1.0, 1.0 - chi_square))
        if current_hog is None or template_hog is None:
            return image_score * 0.65 + hist_score * 0.35

        hog_denominator = current_hog + template_hog + 1e-8
        hog_chi_square = float(0.5 * np.sum(((current_hog - template_hog) ** 2) / hog_denominator))
        hog_score = max(0.0, min(1.0, 1.0 - hog_chi_square))
        return image_score * 0.45 + hist_score * 0.25 + hog_score * 0.30

    def schedule_camera_frame(self) -> None:
        if self.camera_connected and not self.closing:
            if self.camera_after_id is not None:
                try:
                    self.after_cancel(self.camera_after_id)
                except tk.TclError:
                    pass
            self.camera_after_id = self.after(45, self.draw_camera_frame)

    def safe_after(self, delay_ms: int, callback: object) -> None:
        if self.closing:
            return
        try:
            self.after(delay_ms, callback)
        except (RuntimeError, tk.TclError):
            pass

    def release_capture_async(self, capture: object | None) -> None:
        if capture is None:
            return

        def worker() -> None:
            try:
                capture.release()
            except Exception:
                pass

        threading.Thread(target=worker, daemon=True).start()

    def connect_camera(self) -> None:
        if self.camera_connecting:
            return
        self.disconnect_camera(redraw=False, status_text="Camera: đang kết nối...")
        requested_source = self.camera_source.get().strip() or self.db.get_setting("camera_source", "").strip()
        backend_mode = self.camera_backend_mode.get().strip() or self.db.get_setting("camera_backend_mode", "Auto").strip() or "Auto"
        if backend_mode in {"ANY", "DSHOW", "OpenCV"}:
            backend_mode = "Auto"
        self.db.set_setting("camera_backend_mode", backend_mode)
        self.camera_connecting = True
        self.camera_connect_token += 1
        token = self.camera_connect_token
        self.camera_status.configure(text="Camera: đang kết nối camera đã chọn...")
        self.draw_no_camera_frame()
        worker = threading.Thread(
            target=self._connect_camera_worker,
            args=(requested_source or "0", backend_mode, token),
            daemon=True,
        )
        worker.start()

    def _connect_camera_worker(self, requested_source: str, backend_mode: str, token: int) -> None:
        try:
            import cv2  # type: ignore
        except ImportError:
            self.safe_after(0, lambda: self._finish_camera_connect(token, None, "", "Camera: chưa cài OpenCV"))
            return

        sources = self._camera_source_candidates(requested_source)
        last_source = ""
        last_backend = backend_mode
        for source in sources:
            last_source = source
            for backend in self._camera_backend_labels(cv2, source, backend_mode):
                last_backend = backend
                capture = None
                try:
                    capture = self._open_camera_capture(cv2, source, backend)
                    if self._probe_camera_capture(capture):
                        backend_name = self._camera_backend_name(capture)
                        self.safe_after(
                            0,
                            lambda capture=capture, source=source, backend=backend_name: self._finish_camera_connect(
                                token,
                                capture,
                                source,
                                f"Camera: đã kết nối nguồn {source} ({backend})",
                                backend,
                            ),
                        )
                        return
                except Exception:
                    pass
                if capture is not None:
                    self.release_capture_async(capture)
                self.safe_after(
                    0,
                    lambda source=source, backend=backend: self.camera_status.configure(
                        text=f"Camera: đang thử nguồn {source} ({backend})..."
                    ),
                )

        status = f"Camera: không tìm thấy camera (đã thử nguồn {last_source}, backend {last_backend})"
        self.safe_after(0, lambda: self._finish_camera_connect(token, None, "", status, ""))

    def _camera_backend_labels(self, cv2: object, source: str, backend_mode: str) -> list[str]:
        if source and not source.isdigit():
            return ["Auto"]
        if backend_mode != "Auto":
            return [backend_mode]
        labels = ["MSMF", "ANY"]
        return [label for label in labels if self._backend_available(cv2, label)]

    def _backend_available(self, cv2: object, backend_label: str) -> bool:
        if backend_label == "Auto":
            return True
        return hasattr(cv2, f"CAP_{backend_label}")

    def _camera_source_candidates(self, requested_source: str) -> list[str]:
        if requested_source and not requested_source.isdigit():
            return [requested_source]
        saved_source = self.db.get_setting("camera_source", "").strip()
        candidates = [requested_source, saved_source, "0", "1", "2"]
        ordered: list[str] = []
        for source in candidates:
            source = (source or "").strip()
            if source and source not in ordered:
                ordered.append(source)
        return ordered or ["0"]

    def _finish_camera_connect(
        self,
        token: int,
        capture: object | None,
        source: str,
        status_text: str,
        backend_mode: str = "",
    ) -> None:
        if self.closing:
            self.release_capture_async(capture)
            return
        if token != self.camera_connect_token:
            self.release_capture_async(capture)
            return
        self.camera_connecting = False
        self.camera_connected = capture is not None
        self.camera_capture = capture
        self.camera_capture_backend = self._camera_backend_name(capture) if capture is not None else ""
        self.camera_frame_failures = 0
        if source:
            self.camera_source.set(source)
            self.db.set_setting("camera_source", source)
            if backend_mode:
                self.camera_backend_mode.set(backend_mode)
                self.db.set_setting("camera_backend_mode", backend_mode)
            self._remember_camera_device(source)
        self.camera_status.configure(text=status_text)
        self.draw_camera_frame()

    def _open_camera_capture(self, cv2: object, source: str, backend_mode: str = "Auto") -> object:
        camera_ref: int | str = int(source) if source.isdigit() else source
        for backend in self._camera_backend_candidates(cv2, isinstance(camera_ref, int), backend_mode):
            try:
                if backend is None:
                    capture = cv2.VideoCapture(camera_ref)
                else:
                    capture = cv2.VideoCapture(camera_ref, backend)
            except Exception:
                continue
            self._configure_camera_capture(cv2, capture)
            if self._capture_is_ready(capture):
                return capture
            try:
                capture.release()
            except Exception:
                pass
        if backend_mode != "Auto":
            return cv2.VideoCapture()
        capture = cv2.VideoCapture(camera_ref)
        self._configure_camera_capture(cv2, capture)
        return capture

    def _camera_backend_candidates(self, cv2: object, is_local_camera: bool, backend_mode: str = "Auto") -> list[object | None]:
        if not is_local_camera:
            return [None]
        candidates: list[object | None] = []
        mode_map = {
            "MSMF": ("CAP_MSMF",),
            "DSHOW": ("CAP_DSHOW",),
            "ANY": ("CAP_ANY",),
            "Auto": ("CAP_MSMF", "CAP_ANY"),
        }
        for backend_name in mode_map.get(backend_mode, mode_map["Auto"]):
            if hasattr(cv2, backend_name):
                candidates.append(getattr(cv2, backend_name))
        if backend_mode == "Auto":
            candidates.append(None)
        unique: list[object | None] = []
        for candidate in candidates:
            if candidate not in unique:
                unique.append(candidate)
        return unique

    def _configure_camera_capture(self, cv2: object, capture: object) -> None:
        for prop_name, value in (
            ("CAP_PROP_BUFFERSIZE", 1),
            ("CAP_PROP_OPEN_TIMEOUT_MSEC", 800),
            ("CAP_PROP_READ_TIMEOUT_MSEC", 800),
            ("CAP_PROP_FRAME_WIDTH", 640),
            ("CAP_PROP_FRAME_HEIGHT", 480),
            ("CAP_PROP_FPS", 30),
        ):
            if hasattr(cv2, prop_name):
                try:
                    capture.set(getattr(cv2, prop_name), value)
                except Exception:
                    pass

    def _capture_is_ready(self, capture: object) -> bool:
        try:
            return bool(capture.isOpened())
        except Exception:
            return False

    def _probe_camera_capture(self, capture: object) -> bool:
        if not self._capture_is_ready(capture):
            return False
        for _attempt in range(4):
            try:
                ok, frame = capture.read()
            except Exception:
                ok, frame = False, None
            if ok and frame is not None:
                return True
            time.sleep(0.08)
        return False

    def _camera_backend_name(self, capture: object | None) -> str:
        if capture is None:
            return ""
        try:
            return str(capture.getBackendName())
        except Exception:
            return "OpenCV"

    def set_default_camera_device(self) -> None:
        source = self.camera_source.get().strip() or "0"
        label = f"Camera mặc định {source} (nguồn {source})"
        self.camera_devices = {label: source}
        self.camera_combo["values"] = [label]
        self.selected_camera_device.set(label)
        self.db.set_setting("camera_source", source)

    def _remember_camera_device(self, source: str) -> None:
        label = f"Camera {source} (nguồn {source})"
        self.camera_devices[label] = source
        self.camera_combo["values"] = list(self.camera_devices)
        self.selected_camera_device.set(label)

    def scan_cameras(self) -> None:
        if self.camera_scanning:
            return
        self.camera_scanning = True
        source = self.camera_source.get().strip() or self.db.get_setting("camera_source", "0").strip() or "0"
        label = f"Camera {source} (nguồn {source})"
        self.camera_devices = {label: source}
        self.camera_combo["values"] = [label]
        self.selected_camera_device.set(label)
        self.camera_source.set(source)
        self.db.set_setting("camera_source", source)
        self.camera_scanning = False
        self.camera_status.configure(text=f"Camera: đã chọn nguồn {source}. Đang kết nối...")
        self.after_idle(self.connect_camera)

    def use_selected_camera(self, connect: bool = True) -> None:
        label = self.selected_camera_device.get()
        source = self.camera_devices.get(label)
        if not source:
            messagebox.showinfo("Camera", "Bấm Quét camera và chọn một camera trong danh sách.")
            return
        self.camera_source.set(source)
        self.db.set_setting("camera_source", source)
        self.camera_status.configure(text=f"Camera: đã chọn nguồn {source}")
        if connect:
            self.after_idle(self.connect_camera)

    def set_default_camera_device(self) -> None:
        source = self.camera_source.get().strip() or "0"
        backend = self.camera_backend_mode.get().strip() or "Auto"
        label = f"Camera {source} ({backend})"
        self.camera_devices = {label: source}
        self.camera_device_backends = {label: backend}
        self.camera_combo["values"] = [label]
        self.selected_camera_device.set(label)
        self.db.set_setting("camera_source", source)

    def _remember_camera_device(self, source: str, backend: str = "") -> None:
        backend = backend or self.camera_backend_mode.get().strip() or "Auto"
        label = f"Camera {source} ({backend})"
        self.camera_devices[label] = source
        self.camera_device_backends[label] = backend
        self.camera_combo["values"] = list(self.camera_devices)
        self.selected_camera_device.set(label)

    def scan_cameras(self) -> None:
        if self.camera_scanning:
            return
        self.camera_scanning = True
        self.camera_status.configure(text="Camera: đang quét thiết bị...")

        def worker() -> None:
            try:
                import cv2  # type: ignore
            except ImportError:
                self.safe_after(0, lambda: self._finish_camera_scan({}, {}, "Camera: chưa cài OpenCV"))
                return

            requested = self.camera_source.get().strip() or self.db.get_setting("camera_source", "0").strip() or "0"
            devices: dict[str, str] = {}
            backends: dict[str, str] = {}
            for source in self._camera_source_candidates(requested):
                for backend in self._camera_backend_labels(cv2, source, "Auto"):
                    capture = None
                    try:
                        capture = self._open_camera_capture(cv2, source, backend)
                        if self._probe_camera_capture(capture):
                            backend_name = self._camera_backend_name(capture) or backend
                            label = f"Camera {source} ({backend_name})"
                            devices[label] = source
                            backends[label] = backend_name
                            break
                    except Exception:
                        pass
                    finally:
                        if capture is not None:
                            try:
                                capture.release()
                            except Exception:
                                pass
                self.safe_after(
                    0,
                    lambda source=source: self.camera_status.configure(text=f"Camera: đã thử nguồn {source}"),
                )
            status = f"Camera: tìm thấy {len(devices)} camera" if devices else "Camera: không tìm thấy camera"
            self.safe_after(0, lambda: self._finish_camera_scan(devices, backends, status))

        threading.Thread(target=worker, daemon=True).start()

    def _finish_camera_scan(self, devices: dict[str, str], backends: dict[str, str], status_text: str) -> None:
        self.camera_scanning = False
        if not devices:
            self.set_default_camera_device()
            self.camera_status.configure(text=status_text)
            return
        self.camera_devices = devices
        self.camera_device_backends = backends
        labels = list(devices)
        self.camera_combo["values"] = labels
        self.selected_camera_device.set(labels[0])
        self.camera_status.configure(text=status_text)
        self.use_selected_camera(connect=True)

    def use_selected_camera(self, connect: bool = True) -> None:
        label = self.selected_camera_device.get()
        source = self.camera_devices.get(label)
        if not source:
            messagebox.showinfo("Camera", "Bấm Quét camera và chọn một camera trong danh sách.")
            return
        backend = self.camera_device_backends.get(label, "Auto") or "Auto"
        self.camera_source.set(source)
        self.camera_backend_mode.set(backend)
        self.db.set_setting("camera_source", source)
        self.db.set_setting("camera_backend_mode", backend)
        self.camera_status.configure(text=f"Camera: đã chọn nguồn {source} ({backend})")
        if connect:
            self.after_idle(self.connect_camera)

    def disconnect_camera(self, redraw: bool = True, status_text: str = "Camera: chưa có camera") -> None:
        self.camera_connect_token += 1
        self.camera_connecting = False
        if self.camera_after_id is not None:
            try:
                self.after_cancel(self.camera_after_id)
            except tk.TclError:
                pass
            self.camera_after_id = None
        if self.camera_capture is not None:
            self.release_capture_async(self.camera_capture)
            self.camera_capture = None
        self.camera_capture_backend = ""
        self.camera_connected = False
        if not self.closing:
            self.camera_status.configure(text=status_text)
        if redraw:
            self.draw_camera_frame()

    def on_close(self) -> None:
        self.closing = True
        if self.roster_sync_after_id is not None:
            try:
                self.after_cancel(self.roster_sync_after_id)
            except tk.TclError:
                pass
            self.roster_sync_after_id = None
        self.cancel_random_animation()
        self.cancel_countdown_tick()
        self.hide_settings_popover()
        self.close_random_window()
        self.close_exam_timer_window()
        self.disconnect_camera(redraw=False)
        self.destroy()

    def draw_wheel_idle(self) -> None:
        students = self.random_students_for_current_class()
        self.draw_random_wheels(students)
        if not self.random_spinning and self._selected_random_student is None:
            self.set_answer_buttons_state(False)
        self.update_random_window_status()

    def cancel_random_animation(self) -> None:
        if self.random_after_id is not None:
            try:
                self.after_cancel(self.random_after_id)
            except tk.TclError:
                pass
            self.random_after_id = None
        self.random_spinning = False

    def random_students_for_current_class(self) -> list[Student]:
        class_name = self.selected_class_name.strip()
        students = self.db.list_students(class_name) if class_name else self.db.list_students()
        if not self.random_excluded_student_ids:
            return students
        return [student for student in students if student.id not in self.random_excluded_student_ids]

    def draw_random_wheels(
        self,
        students: list[Student],
        active_index: int | None = None,
        done: bool = False,
        angle_offset: float | None = None,
    ) -> None:
        if hasattr(self, "wheel_canvas"):
            self.draw_wheel(students, active_index, done, angle_offset, self.wheel_canvas)
        if self.random_window_canvas is not None:
            try:
                if self.random_window_canvas.winfo_exists():
                    self.draw_wheel(students, active_index, done, angle_offset, self.random_window_canvas)
            except tk.TclError:
                self.random_window_canvas = None

    def wheel_color(self, index: int) -> str:
        colors = (
            "#ef4444",
            "#f59e0b",
            "#22c55e",
            "#3b82f6",
            "#8b5cf6",
            "#ec4899",
            "#14b8a6",
            "#f97316",
        )
        return colors[index % len(colors)]

    def set_answer_buttons_state(self, enabled: bool) -> None:
        state = "normal" if enabled else "disabled"
        if hasattr(self, "correct_button"):
            self.correct_button.configure(state=state)
        if hasattr(self, "wrong_button"):
            self.wrong_button.configure(state=state)
        remove_enabled = enabled and self._selected_random_student is not None
        remove_state = "normal" if remove_enabled else "disabled"
        if hasattr(self, "remove_random_button"):
            self.remove_random_button.configure(state=remove_state)
        if hasattr(self, "random_window_remove_button"):
            self.random_window_remove_button.configure(state=remove_state)
        reset_state = "disabled" if self.random_spinning else "normal"
        if hasattr(self, "reset_random_button"):
            self.reset_random_button.configure(state=reset_state)
        if hasattr(self, "random_window_reset_button"):
            self.random_window_reset_button.configure(state=reset_state)
        if hasattr(self, "random_window_start_button"):
            self.random_window_start_button.configure(state="disabled" if self.random_spinning else "normal")

    def selected_index_from_angle(self, students: list[Student], angle: float) -> int:
        if not students:
            return 0
        extent = 360 / len(students)
        normalized = (90 - angle) % 360
        return int(normalized // extent) % len(students)

    def draw_wheel(
        self,
        students: list[Student],
        active_index: int | None = None,
        done: bool = False,
        angle_offset: float | None = None,
        canvas: tk.Canvas | None = None,
    ) -> None:
        canvas = canvas or getattr(self, "wheel_canvas", None)
        if canvas is None:
            return
        canvas.delete("all")
        width = max(canvas.winfo_width(), 320)
        height = max(canvas.winfo_height(), 260)
        center_x = width // 2
        center_y = max(112, (height - 46) // 2)
        radius = max(82, min(width // 3, (height - 76) // 2))
        angle_offset = self.random_wheel_angle if angle_offset is None else angle_offset
        if not students:
            canvas.create_oval(
                center_x - radius,
                center_y - radius,
                center_x + radius,
                center_y + radius,
                fill="#e5e7eb",
                outline="#ffffff",
            )
            canvas.create_text(
                center_x,
                center_y,
            text="Chưa có học sinh",
                fill="#374151",
                font=("Segoe UI", 11, "bold"),
            )
            canvas.create_text(
                center_x,
                center_y + radius + 22,
                text="Chọn lớp hoặc thêm học sinh",
                fill="#6b7280",
            )
            return

        extent = 360 / len(students)
        canvas.create_oval(
            center_x - radius - 5,
            center_y - radius + 5,
            center_x + radius + 5,
            center_y + radius + 15,
            fill="#d1d5db",
            outline="",
        )
        for index, student in enumerate(students):
            color = "#111827" if active_index == index else self.wheel_color(index)
            start_angle = 90 - index * extent + angle_offset
            canvas.create_arc(
                center_x - radius,
                center_y - radius,
                center_x + radius,
                center_y + radius,
                start=start_angle,
                extent=-extent,
                fill=color,
                outline="#ffffff",
                width=2 if active_index == index else 1,
            )
            if len(students) <= 16:
                angle = math.radians(start_angle - extent / 2)
                label_x = center_x + int(math.cos(angle) * radius * 0.58)
                label_y = center_y - int(math.sin(angle) * radius * 0.58)
                canvas.create_text(
                    label_x,
                    label_y,
                    text=student.name[:10],
                    fill="#ffffff",
                    font=("Segoe UI", 8, "bold"),
                )
        canvas.create_oval(
            center_x - 18,
            center_y - 18,
            center_x + 18,
            center_y + 18,
            fill="#111827",
            outline="#ffffff",
        )
        canvas.create_polygon(
            center_x,
            center_y - radius - 10,
            center_x - 12,
            center_y - radius + 14,
            center_x + 12,
            center_y - radius + 14,
            fill="#111827",
        )
        canvas.create_polygon(
            center_x,
            center_y - radius - 20,
            center_x - 9,
            center_y - radius - 3,
            center_x + 9,
            center_y - radius - 3,
            fill="#facc15",
            outline="#111827",
        )
        selected = students[active_index].name if active_index is not None else ""
        status = "ĐÃ CHỌN" if done else "ĐANG QUAY" if active_index is not None else "SẴN SÀNG"
        class_label = self.selected_class_name.strip() or "Tất cả lớp"
        canvas.create_text(
            center_x,
            center_y,
            text=selected[:22] if selected else str(len(students)),
            fill="#ffffff",
            font=("Segoe UI", 10, "bold"),
        )
        canvas.create_text(
            center_x,
            center_y + radius + 18,
            text=f"{status} | {len(students)} học sinh | {class_label}",
            fill="#16a34a" if done else "#2563eb" if active_index is not None else "#111827",
            font=("Segoe UI", 9, "bold"),
        )

    def open_random_window(self) -> None:
        if self.random_window is not None and self.random_window.winfo_exists():
            self.random_window.lift()
            self.random_window.attributes("-topmost", True)
            return

        top = tk.Toplevel(self)
        self.random_window = top
        top.title("Vòng quay may mắn")
        top.geometry("720x620+120+100")
        top.minsize(560, 480)
        top.configure(bg="#020617")
        top.attributes("-topmost", True)
        top.protocol("WM_DELETE_WINDOW", self.close_random_window)

        tk.Label(
            top,
            text="VÒNG QUAY MAY MẮN",
            bg="#020617",
            fg="#f8fafc",
            font=("Segoe UI", 18, "bold"),
        ).pack(pady=(14, 4))
        self.random_window_result = tk.Label(
            top,
            text=self.random_result.cget("text") if hasattr(self, "random_result") else "Chưa chọn",
            bg="#020617",
            fg="#facc15",
            font=("Segoe UI", 20, "bold"),
        )
        self.random_window_result.pack(fill="x", padx=20, pady=(0, 8))
        self.random_window_canvas = tk.Canvas(
            top,
            bg="#f9fafb",
            height=380,
            highlightthickness=0,
        )
        self.random_window_canvas.pack(fill="both", expand=True, padx=20, pady=(0, 10))
        self.random_window_canvas.bind("<Configure>", lambda _event: self.draw_wheel_idle())
        self.random_window_status = tk.Label(
            top,
            text="",
            bg="#020617",
            fg="#93c5fd",
            font=("Segoe UI", 11, "bold"),
        )
        self.random_window_status.pack(fill="x", padx=20)

        actions = tk.Frame(top, bg="#020617")
        actions.pack(fill="x", padx=20, pady=16)
        self.random_window_start_button = ttk.Button(
            actions,
            text="Bắt đầu",
            style="Primary.TButton",
            command=self.random_student,
        )
        self.random_window_start_button.pack(side="left", fill="x", expand=True)
        self.random_window_remove_button = ttk.Button(
            actions,
            text="Loại học sinh",
            style="Danger.TButton",
            command=self.remove_selected_random_student,
        )
        self.random_window_remove_button.pack(side="left", fill="x", expand=True, padx=8)
        self.random_window_reset_button = ttk.Button(actions, text="Đặt lại", command=self.reset_random_wheel)
        self.random_window_reset_button.pack(side="left", fill="x", expand=True)
        ttk.Button(actions, text="Đóng", command=self.close_random_window).pack(
            side="left",
            fill="x",
            expand=True,
            padx=(8, 0),
        )
        self.draw_wheel_idle()

    def close_random_window(self) -> None:
        if self.random_window is not None and self.random_window.winfo_exists():
            self.random_window.destroy()
        self.random_window = None
        self.random_window_canvas = None
        self.random_window_result = None
        self.random_window_status = None
        if not self.closing:
            self.random_window_enabled.set(False)

    def update_random_window_status(self) -> None:
        remaining = len(self.random_students_for_current_class())
        excluded = len(self.random_excluded_student_ids)
        class_label = self.selected_class_name.strip() or "Tất cả lớp"
        status = f"{class_label} | Còn lại: {remaining} | Đã loại: {excluded}"
        if self.random_window_status is not None:
            self.random_window_status.configure(text=status)
        if self.random_window_result is not None and hasattr(self, "random_result"):
            self.random_window_result.configure(text=self.random_result.cget("text"))
        self.set_answer_buttons_state(self._selected_random_student is not None and not self.random_spinning)

    def save_random_window_mode(self) -> None:
        if self.random_window_enabled.get():
            self.open_random_window()
        else:
            self.close_random_window()

    def show_random_daily_stats(self) -> None:
        class_name = self.selected_class_name.strip() or None
        summary = self.db.random_wheel_daily_summary(class_name)
        scope = f"lớp {class_name}" if class_name else "tất cả lớp"
        today_text = date.today().strftime("%d/%m/%Y")
        messagebox.showinfo(
            "Thống kê vòng quay trong ngày",
            (
                f"Ngày {today_text} - {scope}\n"
                f"- Lượt quay: {summary['selected_count']}\n"
                f"- Đúng: {summary['correct_count']}\n"
                f"- Sai: {summary['wrong_count']}\n"
                f"- Loại học sinh: {summary['removed_count']}\n"
                f"- Tổng thao tác: {summary['total']}"
            ),
        )

    def animate_wheel(
        self,
        students: list[Student],
        target_index: int,
        frame: int = 0,
        total_frames: int = 54,
        start_angle: float = 0.0,
        end_angle: float | None = None,
    ) -> None:
        if end_angle is None:
            extent = 360 / len(students)
            target_center = target_index * extent + extent / 2
            full_turns = random.randint(5, 8) * 360
            desired_angle = (90 - target_center) % 360
            end_angle = start_angle + full_turns + ((desired_angle - start_angle) % 360)

        progress = min(frame / total_frames, 1.0)
        eased = 1 - pow(1 - progress, 3)
        angle = start_angle + (end_angle - start_angle) * eased
        self.random_wheel_angle = angle
        active_index = self.selected_index_from_angle(students, angle)
        current = students[active_index]
        done = frame >= total_frames
        self.draw_random_wheels(students, active_index, done=done, angle_offset=angle)
        self.random_result.configure(text=current.name if not done else f"Đã chọn: {students[target_index].name}")
        self.update_random_window_status()

        if done:
            self.random_spinning = False
            self.random_after_id = None
            self.random_wheel_index = target_index
            self._selected_random_student = students[target_index]
            self.db.log_random_wheel_event(
                self.selected_class_name.strip(),
                self._selected_random_student.id,
                self._selected_random_student.name,
                "selected",
            )
            self.draw_random_wheels(students, target_index, done=True, angle_offset=end_angle)
            self.set_answer_buttons_state(True)
            self.random_button.configure(state="normal")
            self.update_random_window_status()
            return

        delay = 18 + int(progress * 34)
        self.random_after_id = self.after(
            delay,
            lambda: self.animate_wheel(students, target_index, frame + 1, total_frames, start_angle, end_angle),
        )

    def draw_wheel_name(self, name: str, done: bool) -> None:
        students = self.random_wheel_items or self.random_students_for_current_class()
        active_index = next((index for index, student in enumerate(students) if student.name == name), None)
        self.draw_random_wheels(students, active_index, done)

    def random_student(self) -> None:
        if self.random_spinning:
            return
        if self.exam_mode.get():
            messagebox.showwarning("Chế độ thi", "Vòng quay bị khóa trong Chế độ thi.")
            return
        if self.random_window_enabled.get():
            self.open_random_window()
        students = self.random_students_for_current_class()
        if not students:
            messagebox.showinfo("Vòng quay", "Không còn học sinh trong vòng quay. Bấm Đặt lại để bắt đầu lại.")
            return
        self.random_wheel_items = students
        self.random_result.configure(text="Đang quay...")
        self.random_spinning = True
        self._selected_random_student = None
        self.set_answer_buttons_state(False)
        self.random_button.configure(state="disabled")
        self.update_idletasks()
        target_index = random.randrange(len(students))
        self.animate_wheel(students, target_index, start_angle=self.random_wheel_angle % 360)

    def remove_selected_random_student(self) -> None:
        if self.random_spinning:
            return
        selected = self._selected_random_student
        if selected is None:
            messagebox.showinfo("Vòng quay", "Chưa có học sinh được chọn để loại.")
            return
        self.random_excluded_student_ids.add(selected.id)
        self.db.log_random_wheel_event(
            self.selected_class_name.strip(),
            selected.id,
            selected.name,
            "removed",
        )
        self._selected_random_student = None
        self.random_wheel_items = self.random_students_for_current_class()
        self.random_result.configure(text=f"Đã loại: {selected.name}")
        self.set_answer_buttons_state(False)
        self.draw_wheel_idle()

    def reset_random_wheel(self) -> None:
        self.cancel_random_animation()
        self.random_excluded_student_ids.clear()
        self.random_wheel_items = []
        self.random_wheel_angle = 0.0
        self._selected_random_student = None
        self.random_result.configure(text="Chưa chọn")
        self.set_answer_buttons_state(False)
        self.draw_wheel_idle()

    def congrats(self) -> None:
        if self.random_spinning or getattr(self, "_selected_random_student", None) is None:
            return
        self.play_success_sound()
        selected = self._selected_random_student
        if selected is not None:
            self.db.log_random_wheel_event(
                self.selected_class_name.strip(),
                selected.id,
                selected.name,
                "correct",
            )
        self.flash_random_result("#dcfce7", "Đúng")

    def fail(self) -> None:
        if self.random_spinning or getattr(self, "_selected_random_student", None) is None:
            return
        self.play_fail_sound()
        selected = self._selected_random_student
        if selected is not None:
            self.db.log_random_wheel_event(
                self.selected_class_name.strip(),
                selected.id,
                selected.name,
                "wrong",
            )
        self.flash_random_result("#fee2e2", "Sai")

    def play_success_sound(self) -> None:
        if winsound:
            winsound.PlaySound("SystemAsterisk", winsound.SND_ALIAS | winsound.SND_ASYNC)
        else:
            self.bell()

    def play_fail_sound(self) -> None:
        if winsound:
            winsound.PlaySound("SystemExclamation", winsound.SND_ALIAS | winsound.SND_ASYNC)
        else:
            self.bell()

    def flash_random_result(self, color: str, text: str) -> None:
        selected = getattr(self, "_selected_random_student", None)
        name = selected.name if selected else self.random_result.cget("text")
        self.random_result.configure(text=f"{text}: {name}")
        self.wheel_canvas.configure(bg=color)
        self.set_answer_buttons_state(False)
        self.draw_wheel_name(name, done=True)
        self.after(900, lambda: self.wheel_canvas.configure(bg="#f9fafb"))

    def mark_attendance(self) -> None:
        selected = self.attendance_student.get()
        if not selected:
            messagebox.showinfo("Điểm danh", "Chọn học sinh trước.")
            return
        student_id = int(selected.split(" - ", 1)[0])
        passed = self.blink_var.get() and self.left_var.get() and self.right_var.get()
        status = "present" if passed else "suspected_2d"
        self.db.mark_attendance(student_id, status, passed)
        self.anti_spoof_status.configure(
            text="Đã xác minh người thật" if passed else "Nghi ngờ ảnh 2D"
        )
        self.refresh_students()
        self.local_autosave("attendance")

    def reset_anti_spoof(self) -> None:
        self.blink_var.set(False)
        self.left_var.set(False)
        self.right_var.set(False)
        self.anti_spoof_status.configure(text="")

    def _subject_review_scope_from_question(self, question: str) -> str:
        text = normalize_text(question)
        if any(
            keyword in text
            for keyword in (
                "nhan xet",
                "danh gia lop",
                "tong diem lop",
                "tong diem cua lop",
                "diem trung binh",
                "trung binh cong nhan xet",
                "danh gia ngay",
                "danh gia tuan",
            )
        ):
            return "week" if "tuan" in text else "day"
        return ""

    def _subject_review_rows_for_scope(self, scope: str) -> list[dict[str, str | int]]:
        class_name = self.selected_class_name.strip()
        reviews = self.db.list_subject_reviews(class_name or None)
        if scope not in {"day", "week"}:
            return reviews
        today = date.today()
        start_date = today if scope == "day" else today - timedelta(days=today.weekday())
        filtered: list[dict[str, str | int]] = []
        for review in reviews:
            created_at = str(review.get("created_at", "")).strip()
            try:
                review_date = datetime.fromisoformat(created_at).date()
            except ValueError:
                continue
            if start_date <= review_date <= today:
                filtered.append(review)
        return filtered

    def ask_ai(self) -> None:
        if self.exam_mode.get():
            messagebox.showwarning("Chế độ thi", "Trợ lý bị khóa trong chế độ thi.")
            return
        question = self.ai_question.get().strip()
        if not question:
            return
        subject_review_scope = self._subject_review_scope_from_question(question)
        context = AIContext(
            students=self.db.list_students(),
            selected_class_name=self.selected_class_name,
            exam_mode=self.exam_mode.get(),
            countdown_minutes=self.countdown_minutes.get(),
            subject_reviews=self._subject_review_rows_for_scope(subject_review_scope) if subject_review_scope else [],
            subject_review_scope=subject_review_scope,
        )
        answer = answer_question(question, context)
        self.append_ai_message("Bạn", question, "user")
        self.ai_question.set("")
        if self.should_search_online(question, answer):
            self.append_ai_message("Trợ lý SmartClass", "Đang tìm kiếm online...", "assistant")

            def worker() -> None:
                online_answer = self.answer_with_network(question, answer)
                self.safe_after(0, lambda: self.finish_ai_answer(question, online_answer))

            threading.Thread(target=worker, daemon=True).start()
            return
        self.finish_ai_answer(question, answer)

    def finish_ai_answer(self, question: str, answer: str) -> None:
        self.db.save_ai_history(question, answer)
        self.append_ai_message("Trợ lý SmartClass", answer, "assistant")
        self.local_autosave("ai history")

    def ask_ai_with_prompt(self, prompt: str) -> None:
        self.ai_question.set(prompt)
        self.ask_ai()

    def should_search_online(self, question: str, local_answer: str) -> bool:
        text = self.simple_normalize(question)
        if any(
            keyword in text
            for keyword in (
                "danh gia lop",
                "nhan xet",
                "tong diem lop",
                "tong diem cua lop",
                "diem trung binh",
                "trung binh cong nhan xet",
                "danh gia ngay",
                "danh gia tuan",
                "vong quay may man",
                "thong ke trong ngay",
                "thong ke vong quay",
            )
        ):
            return False
        internet_words = (
            "mang",
            "internet",
            "online",
            "tra cuu",
            "tim kiem",
            "google",
            "web",
            "tin tuc",
            "moi nhat",
            "hom nay",
            "hien nay",
            "cap nhat",
            "thoi tiet",
            "gia",
            "lich thi",
            "su kien",
        )
        if any(word in text for word in internet_words):
            return True
        return local_answer.startswith("Tôi chưa chắc câu này.")

    def simple_normalize(self, value: str) -> str:
        text = unicodedata.normalize("NFD", value.lower())
        text = "".join(ch for ch in text if unicodedata.category(ch) != "Mn")
        text = text.replace("đ", "d")
        text = re.sub(r"[^a-z0-9\s_-]", " ", text)
        return re.sub(r"\s+", " ", text).strip()

    def answer_with_network(self, question: str, local_answer: str) -> str:
        try:
            network_answer = self.search_network_answer(question)
        except Exception as exc:
            return f"Không thể tìm kiếm online: {exc}\n\nCâu trả lời cục bộ:\n{local_answer}"
        if not network_answer:
            return f"Tôi đã thử tìm kiếm online nhưng chưa tìm được kết quả đủ rõ.\n\nCâu trả lời cục bộ:\n{local_answer}"
        return network_answer

    def search_network_answer(self, question: str) -> str:
        if self.is_fresh_network_query(question):
            google_news = self.google_news_results(question)
            if google_news:
                return google_news
            news_results = self.gdelt_news_results(question)
            if news_results:
                return news_results
            html_results = self.duckduckgo_html_results(question)
            if html_results:
                return html_results
            instant = self.duckduckgo_instant_answer(question)
            if instant:
                return instant
        wiki = self.wikipedia_summary(question)
        if wiki:
            return wiki
        instant = self.duckduckgo_instant_answer(question)
        if instant:
            return instant
        return self.duckduckgo_html_results(question)

    def is_fresh_network_query(self, question: str) -> bool:
        text = self.simple_normalize(question)
        return any(
            keyword in text
            for keyword in (
                "tin tuc",
                "moi nhat",
                "hom nay",
                "hien nay",
                "cap nhat",
                "thoi tiet",
                "gia",
                "lich thi",
                "su kien",
                "ket qua",
                "ty gia",
            )
        )

    def duckduckgo_request(self, url: str) -> str:
        req = request.Request(
            url,
            headers={
                "User-Agent": "SmartClassAI/1.0 (+local classroom assistant)",
                "Accept-Language": "vi,en;q=0.8",
            },
        )
        try:
            with request.urlopen(req, timeout=8) as response:
                return response.read().decode("utf-8", errors="replace")
        except error.HTTPError as exc:
            raise RuntimeError(f"HTTP {exc.code}") from exc
        except error.URLError as exc:
            raise RuntimeError(str(exc.reason)) from exc

    def gdelt_news_results(self, question: str) -> str:
        query = self.clean_news_query(question)
        if not query:
            return ""
        params = parse.urlencode(
            {
                "query": query,
                "mode": "ArtList",
                "format": "json",
                "maxrecords": "5",
                "sort": "HybridRel",
            }
        )
        try:
            raw = self.duckduckgo_request(f"https://api.gdeltproject.org/api/v2/doc/doc?{params}")
            data = json.loads(raw)
        except Exception:
            return ""
        articles = data.get("articles") or []
        lines = []
        for article in articles:
            title = str(article.get("title") or "").strip()
            url = str(article.get("url") or "").strip()
            domain = str(article.get("domain") or "").strip()
            seen_date = str(article.get("seendate") or "").strip()
            if not title or not url:
                continue
            meta = " | ".join(part for part in (domain, seen_date) if part)
            lines.append(f"- {title}" + (f"\n  {meta}" if meta else "") + f"\n  Source: {url}")
            if len(lines) >= 3:
                break
        if not lines:
            return ""
        return "Online news results:\n" + "\n".join(lines)

    def google_news_results(self, question: str) -> str:
        query = self.clean_news_query(question)
        if not query:
            return ""
        params = parse.urlencode(
            {
                "q": query,
                "hl": "vi",
                "gl": "VN",
                "ceid": "VN:vi",
            }
        )
        try:
            raw = self.duckduckgo_request(f"https://news.google.com/rss/search?{params}")
            root = ET.fromstring(raw)
        except Exception:
            return ""
        lines = []
        for item in root.findall("./channel/item"):
            title = self.clean_html_text(item.findtext("title") or "")
            link = (item.findtext("link") or "").strip()
            pub_date = (item.findtext("pubDate") or "").strip()
            source_node = item.find("source")
            source = self.clean_html_text(source_node.text if source_node is not None and source_node.text else "")
            if not title or not link:
                continue
            meta = " | ".join(part for part in (source, pub_date) if part)
            lines.append(f"- {title}" + (f"\n  {meta}" if meta else "") + f"\n  Source: {link}")
            if len(lines) >= 3:
                break
        if not lines:
            return ""
        return "Online news results:\n" + "\n".join(lines)

    def clean_news_query(self, question: str) -> str:
        query = question.strip()
        query = re.sub(
            r"^(tra cứu mạng:|tra cứu|tim kiếm|tìm kiếm|tim|tìm|google|web|online)\s+",
            "",
            query,
            flags=re.IGNORECASE,
        )
        query = re.sub(r"\b(mới nhất|moi nhat|hôm nay|hom nay|cập nhật|cap nhat)\b", "", query, flags=re.IGNORECASE)
        query = re.sub(r"\s+", " ", query).strip(" ?!.,")
        return query or question.strip()

    def duckduckgo_instant_answer(self, question: str) -> str:
        params = parse.urlencode(
            {
                "q": question,
                "format": "json",
                "no_html": "1",
                "skip_disambig": "1",
            }
        )
        raw = self.duckduckgo_request(f"https://api.duckduckgo.com/?{params}")
        data = json.loads(raw)
        heading = str(data.get("Heading") or "").strip()
        answer = str(data.get("Answer") or "").strip()
        abstract = str(data.get("AbstractText") or "").strip()
        definition = str(data.get("Definition") or "").strip()
        url = str(data.get("AbstractURL") or data.get("DefinitionURL") or "").strip()
        body = answer or abstract or definition
        if body:
            lines = ["Online search results:"]
            if heading:
                lines.append(f"{heading}:")
            lines.append(body)
            if url:
                lines.append(f"Source: {url}")
            return "\n".join(lines)

        related = data.get("RelatedTopics") or []
        snippets: list[str] = []
        for item in related:
            if "Topics" in item:
                for topic in item.get("Topics", []):
                    text = str(topic.get("Text") or "").strip()
                    first_url = str(topic.get("FirstURL") or "").strip()
                    if text:
                        snippets.append(f"- {text}" + (f"\n  Source: {first_url}" if first_url else ""))
                    if len(snippets) >= 3:
                        break
            else:
                text = str(item.get("Text") or "").strip()
                first_url = str(item.get("FirstURL") or "").strip()
                if text:
                    snippets.append(f"- {text}" + (f"\n  Source: {first_url}" if first_url else ""))
            if len(snippets) >= 3:
                break
        if snippets:
            return "Online search results:\n" + "\n".join(snippets)
        return ""

    def duckduckgo_html_results(self, question: str) -> str:
        params = parse.urlencode({"q": question})
        raw = self.duckduckgo_request(f"https://duckduckgo.com/html/?{params}")
        result_blocks = re.findall(r'<div class="result results_links.*?</div>\s*</div>', raw, flags=re.DOTALL)
        lines = []
        for block in result_blocks:
            title_match = re.search(r'<a[^>]*class="result__a"[^>]*href="(.*?)"[^>]*>(.*?)</a>', block, re.DOTALL)
            snippet_match = re.search(r'<a[^>]*class="result__snippet"[^>]*>(.*?)</a>', block, re.DOTALL)
            if snippet_match is None:
                snippet_match = re.search(r'<div[^>]*class="result__snippet"[^>]*>(.*?)</div>', block, re.DOTALL)
            if title_match is None:
                continue
            url, title = title_match.groups()
            snippet = snippet_match.group(1) if snippet_match is not None else ""
            clean_title = self.clean_html_text(title)
            clean_snippet = self.clean_html_text(snippet)
            clean_url = self.clean_duckduckgo_url(url)
            if not clean_title:
                continue
            lines.append(f"- {clean_title}\n  {clean_snippet}\n  Source: {clean_url}")
            if len(lines) >= 3:
                break
        if not lines:
            return ""
        return "Online search results:\n" + "\n".join(lines)

    def wikipedia_summary(self, question: str) -> str:
        titles_by_language = self.wikipedia_search_titles(question)
        if not titles_by_language:
            return ""
        for language, titles in titles_by_language:
            for title in titles:
                summary = self.wikipedia_page_summary(language, title)
                if summary:
                    return summary
        return ""

    def wikipedia_search_titles(self, question: str) -> list[tuple[str, list[str]]]:
        query = self.extract_wikipedia_title(question)
        if not query:
            return []
        results: list[tuple[str, list[str]]] = []
        for language in ("vi", "en"):
            params = parse.urlencode(
                {
                    "action": "query",
                    "list": "search",
                    "srsearch": query,
                    "srlimit": "3",
                    "format": "json",
                    "utf8": "1",
                }
            )
            try:
                raw = self.duckduckgo_request(f"https://{language}.wikipedia.org/w/api.php?{params}")
                data = json.loads(raw)
            except Exception:
                continue
            titles = [
                str(item.get("title") or "").strip()
                for item in (data.get("query", {}).get("search") or [])
                if str(item.get("title") or "").strip()
            ]
            if titles:
                results.append((language, titles))
        if results:
            return results
        return [("vi", [query]), ("en", [query])]

    def wikipedia_page_summary(self, language: str, title: str) -> str:
        encoded_title = parse.quote(title.replace(" ", "_"))
        url = f"https://{language}.wikipedia.org/api/rest_v1/page/summary/{encoded_title}"
        try:
            raw = self.duckduckgo_request(url)
            data = json.loads(raw)
        except Exception:
            return ""
        extract = str(data.get("extract") or "").strip()
        page_url = str((data.get("content_urls") or {}).get("desktop", {}).get("page") or "").strip()
        if not extract:
            return ""
        lines = ["Online search results:"]
        lines.append(extract)
        if page_url:
            lines.append(f"Source: {page_url}")
        return "\n".join(lines)

    def extract_wikipedia_title(self, question: str) -> str:
        title = question.strip()
        title = re.sub(r"^(tra cứu mạng:|tra cứu|tim kiếm|tìm kiếm|tim|tìm|google|web|online)\s+", "", title, flags=re.IGNORECASE)
        title = re.sub(r"\s+(là gì|la gi|là ai|la ai|ở đâu|o dau)\??$", "", title, flags=re.IGNORECASE)
        title = title.strip(" ?!.,")
        if not title or len(title) > 80:
            return ""
        return title

    def clean_duckduckgo_url(self, value: str) -> str:
        url = html.unescape(value)
        parsed = parse.urlparse(url)
        query = parse.parse_qs(parsed.query)
        redirect = query.get("uddg", [""])[0]
        if redirect:
            return redirect
        return url

    def clean_html_text(self, value: str) -> str:
        text = re.sub(r"<.*?>", " ", value)
        text = html.unescape(text)
        return re.sub(r"\s+", " ", text).strip()

    def append_ai_message(self, sender: str, body: str, tag: str) -> None:
        if not hasattr(self, "ai_answer"):
            return
        self.ai_answer.configure(state="normal")
        self.ai_answer.insert("end", f"{sender}\n", tag)
        self.ai_answer.insert("end", f"{body}\n\n", "body")
        self.ai_answer.configure(state="disabled")
        self.ai_answer.see("end")

    def current_admin_password(self) -> str:
        return self.db.get_setting("admin_password", "1111") or "1111"

    def unlock_admin_settings(self) -> None:
        if self.admin_password.get() != self.current_admin_password():
            messagebox.showwarning("Cài đặt", "Mật khẩu không đúng.")
            return
        self.admin_password.set("")
        self.admin_lock_panel.grid_remove()
        self.admin_content.grid(row=1, column=0, sticky="nsew")
        self.refresh_students()

    def change_admin_password(self) -> None:
        old_password = self.admin_old_password.get()
        new_password = self.admin_new_password.get()
        if old_password != self.current_admin_password():
            messagebox.showwarning("Cài đặt", "Mật khẩu cũ không đúng.")
            return
        if not new_password.strip():
            messagebox.showwarning("Cài đặt", "Mật khẩu mới không được để trống.")
            return
        self.db.set_setting("admin_password", new_password)
        self.admin_old_password.set("")
        self.admin_new_password.set("")
        self.local_autosave("admin password")
        messagebox.showinfo("Cài đặt", "Đã đổi mật khẩu.")

    def on_admin_class_select(self, _event: tk.Event) -> None:
        selected_items = self.admin_class_tree.selection()
        if not selected_items:
            return
        values = self.admin_class_tree.item(selected_items[0], "values")
        self.select_class_values(values)

    def on_admin_student_select(self, _event: tk.Event) -> None:
        selected_items = self.admin_students_tree.selection()
        if not selected_items:
            return
        values = self.admin_students_tree.item(selected_items[0], "values")
        self.select_student_values(values)

    def save_or_update_class(self) -> None:
        if self.selected_class_name:
            self.update_selected_class()
        else:
            self.save_class()

    def save_or_update_student(self) -> None:
        if self.selected_student_id is not None:
            self.update_selected_student()
        else:
            self.add_student()

    def save_class(self) -> None:
        if not self.class_name.get().strip():
            messagebox.showinfo("Cài đặt", "Tên lớp không được để trống.")
            return
        self.db.upsert_class(self.class_name.get(), self.teacher_name.get())
        self.selected_class_name = self.class_name.get().strip()
        self.refresh_all()
        self.local_autosave("class")
        messagebox.showinfo("Cài đặt", "Đã lưu lớp.")

    def clear_class_form(self) -> None:
        self.selected_class_name = ""
        self.class_name.set("")
        self.teacher_name.set("")
        self.clear_student_form()
        for tree_name in ("class_tree", "admin_class_tree"):
            tree = getattr(self, tree_name, None)
            if tree is not None:
                tree.selection_remove(tree.selection())
        self.refresh_students()

    def clear_student_form(self) -> None:
        self.selected_student_id = None
        self.student_name.set("")
        self.student_role.set("")
        self.student_image.set("")
        self.pending_student_images = []
        for tree_name in ("students_tree", "admin_students_tree"):
            tree = getattr(self, tree_name, None)
            if tree is not None:
                tree.selection_remove(tree.selection())
        self.update_student_image_status()

    def save_subject_review(self) -> None:
        class_name = self.selected_class_name.strip()
        if not class_name:
            messagebox.showinfo("Nhận xét tiết học", "Chọn lớp trước khi lưu nhận xét.")
            return
        teacher = self.subject_teacher.get().strip()
        subject = self.subject_name.get().strip()
        score = self.subject_score.get().strip()
        session = self.subject_session.get().strip()
        periods = self.selected_subject_periods()
        absent = self.subject_absent.get().strip()
        comment = self.subject_comment.get("1.0", "end").strip()
        if not teacher or not subject or not score:
            messagebox.showinfo("Nhận xét tiết học", "Các trường có dấu * là bắt buộc.")
            return

        self.db.save_subject_review(class_name, teacher, subject, session, periods, score, absent, comment)
        self.local_autosave("subject review")
        messagebox.showinfo("Nhận xét tiết học", "Đã lưu nhận xét vào SQLite.")

    def save_subject_review_to_workbook(
        self,
        class_name: str,
        teacher: str,
        subject: str,
        session: str,
        periods: str,
        score: str,
        absent: str,
        comment: str,
    ) -> None:
        return

    def selected_subject_periods(self) -> str:
        period_vars = getattr(self, "subject_period_vars", None)
        if period_vars is None:
            return ""
        return ", ".join(f"Tiết {index}" for index, var in enumerate(period_vars, start=1) if var.get())

    def show_subject_reviews(self) -> None:
        class_name = self.selected_class_name.strip()
        reviews = self.db.list_subject_reviews(class_name or None)
        top = tk.Toplevel(self)
        top.title("Nhận xét cũ")
        top.geometry("880x520")
        top.minsize(720, 420)
        top.columnconfigure(0, weight=1)
        top.rowconfigure(1, weight=3)
        top.rowconfigure(2, weight=1)

        title = f"Nhận xét cũ - {class_name}" if class_name else "Nhận xét cũ - tất cả lớp"
        ttk.Label(top, text=title, style="Header.TLabel").grid(row=0, column=0, sticky="ew", padx=12, pady=(12, 8))

        table_frame = ttk.Frame(top)
        table_frame.grid(row=1, column=0, sticky="nsew", padx=12)
        table_frame.columnconfigure(0, weight=1)
        table_frame.rowconfigure(0, weight=1)
        columns = ("created_at", "class_name", "teacher", "subject", "session", "periods", "required_score", "absent")
        tree = ttk.Treeview(table_frame, columns=columns, show="headings", height=10)
        y_scroll = ttk.Scrollbar(table_frame, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=y_scroll.set)
        headings = {
            "created_at": "Thời gian",
            "class_name": "Lớp",
            "teacher": "GVBM",
            "subject": "Tiết học",
            "session": "Buổi",
            "periods": "Tiết",
            "required_score": "Điểm yêu cầu",
            "absent": "Vắng",
        }
        widths = {
            "created_at": 150,
            "class_name": 90,
            "teacher": 140,
            "subject": 130,
            "session": 70,
            "periods": 120,
            "required_score": 150,
            "absent": 120,
        }
        min_widths = {
            "created_at": 105,
            "class_name": 55,
            "teacher": 85,
            "subject": 80,
            "session": 48,
            "periods": 78,
            "required_score": 95,
            "absent": 70,
        }
        column_weights = {
            "created_at": 2,
            "class_name": 1,
            "teacher": 2,
            "subject": 2,
            "session": 1,
            "periods": 2,
            "required_score": 2,
            "absent": 2,
        }
        for column in columns:
            tree.heading(column, text=headings[column])
            tree.column(column, width=widths[column], minwidth=min_widths[column], stretch=True, anchor="w")
        tree.grid(row=0, column=0, sticky="nsew")
        y_scroll.grid(row=0, column=1, sticky="ns")

        comment = tk.Text(
            top,
            wrap="word",
            height=8,
            bg="#ffffff",
            fg="#111827",
            relief="flat",
            borderwidth=0,
            highlightthickness=1,
            highlightbackground="#cbd5e1",
            padx=12,
            pady=10,
            font=("Segoe UI", 12),
        )
        comment.grid(row=2, column=0, sticky="nsew", padx=12, pady=(8, 12))
        comment.configure(state="disabled")

        def resize_review_columns(_event: tk.Event | None = None) -> None:
            available_width = max(table_frame.winfo_width() - y_scroll.winfo_width() - 8, sum(min_widths.values()))
            min_total = sum(min_widths.values())
            extra_width = max(0, available_width - min_total)
            total_weight = sum(column_weights.values())
            for column in columns:
                extra = int(extra_width * column_weights[column] / total_weight)
                tree.column(column, width=min_widths[column] + extra)

        table_frame.bind("<Configure>", resize_review_columns)
        top.after_idle(resize_review_columns)

        review_by_item: dict[str, dict[str, str | int]] = {}
        for review in reviews:
            item_id = tree.insert(
                "",
                "end",
                values=tuple(str(review[column] or "") for column in columns),
            )
            review_by_item[item_id] = review

        def show_selected_comment(_event: tk.Event | None = None) -> None:
            selected = tree.selection()
            text = ""
            if selected:
                text = str(review_by_item[selected[0]].get("comment", ""))
            comment.configure(state="normal")
            comment.delete("1.0", "end")
            comment.insert("1.0", text)
            comment.configure(state="disabled")

        tree.bind("<<TreeviewSelect>>", show_selected_comment)
        if reviews:
            first = tree.get_children()[0]
            tree.selection_set(first)
            tree.focus(first)
            show_selected_comment()

    def on_class_select(self, _event: tk.Event) -> None:
        selected_items = self.class_tree.selection()
        if not selected_items:
            return
        values = self.class_tree.item(selected_items[0], "values")
        self.select_class_values(values)

    def on_camera_class_select(self, _event: tk.Event) -> None:
        class_name = self.camera_class_filter.get().strip()
        if class_name == self.selected_class_name:
            return
        self._apply_selected_class(class_name, source="camera")
        self.refresh_students()
        self.update_class_info_label()
        self.draw_wheel_idle()
        self.draw_camera_frame()

    def on_tab_class_select(self, _event: tk.Event) -> None:
        class_name = self.tab_class_filter.get().strip()
        if class_name in ("Tất cả lớp", "All classes"):
            class_name = ""
        if class_name == self.selected_class_name:
            return
        self._apply_selected_class(class_name, source="tab")
        self.refresh_students()
        self.update_class_info_label()
        self.draw_wheel_idle()
        self.draw_camera_frame()

    def _apply_selected_class(self, class_name: str, source: str = "") -> None:
        class_name = class_name.strip()
        self.selected_class_name = class_name
        self.selected_student_id = None
        self.cancel_random_animation()
        self._selected_random_student = None
        self.random_excluded_student_ids.clear()
        self.random_wheel_items = []
        if hasattr(self, "random_result"):
            self.random_result.configure(text="Chưa chọn")
        self.set_answer_buttons_state(False)
        self.known_face_templates = None
        self.camera_last_face_boxes = []
        self.camera_last_recognized = {}
        teacher_name = ""
        if class_name:
            teacher_name = getattr(self, "_class_teacher_map", {}).get(class_name, "")
        if hasattr(self, "class_name"):
            self.class_name.set(class_name)
        if hasattr(self, "teacher_name"):
            self.teacher_name.set(teacher_name if class_name else "")
        if hasattr(self, "camera_class_filter"):
            self.camera_class_filter.set(class_name)
        if hasattr(self, "tab_class_filter"):
            all_label = self.localized_text("Tất cả lớp", "All classes")
            self.tab_class_filter.set(class_name if class_name else all_label)

    def select_class_values(self, values: object) -> None:
        class_name = str(values[0])
        self.selected_class_name = class_name
        if hasattr(self, "_class_teacher_map"):
            teacher_name = self._class_teacher_map.get(class_name, str(values[1]))
        else:
            teacher_name = str(values[1])
        if hasattr(self, "camera_class_filter"):
            self.camera_class_filter.set(class_name)
        if hasattr(self, "tab_class_filter"):
            self.tab_class_filter.set(class_name if class_name else self.localized_text("Tất cả lớp", "All classes"))
        self.class_name.set(class_name)
        self.teacher_name.set(teacher_name)
        self.selected_student_id = None
        self.student_name.set("")
        self.student_role.set("")
        self.student_image.set("")
        self.update_student_image_status()
        self.cancel_random_animation()
        self._selected_random_student = None
        self.random_excluded_student_ids.clear()
        self.random_wheel_items = []
        self.random_result.configure(text="Chưa chọn")
        self.set_answer_buttons_state(False)
        self.known_face_templates = None
        self.camera_last_face_boxes = []
        self.camera_last_recognized = {}
        self.refresh_students()
        self.update_class_info_label()
        self.draw_wheel_idle()
        self.draw_camera_frame()

    def update_selected_class(self) -> None:
        if not self.selected_class_name:
            messagebox.showinfo("Cài đặt", "Chọn lớp cần sửa trong danh sách lớp.")
            return
        new_name = self.class_name.get().strip()
        if not new_name:
            messagebox.showinfo("Cài đặt", "Tên lớp không được để trống.")
            return
        self.db.rename_class(self.selected_class_name, new_name, self.teacher_name.get())
        self.selected_class_name = new_name
        self.known_face_templates = None
        self.refresh_all()
        self.local_autosave("class update")
        messagebox.showinfo("Cài đặt", "Đã cập nhật lớp.")

    def confirm_delete_phrase(self, title: str, target: str, phrase: str) -> bool:
        confirmed = tk.BooleanVar(value=False)
        top = tk.Toplevel(self)
        top.title(title)
        top.geometry("520x190")
        top.minsize(460, 170)
        top.transient(self)
        top.grab_set()
        top.columnconfigure(0, weight=1)

        ttk.Label(top, text=target, style="Header.TLabel", wraplength=480).grid(
            row=0,
            column=0,
            sticky="ew",
            padx=14,
            pady=(14, 6),
        )
        ttk.Label(top, text=f'Type "{phrase}" to confirm.', style="Panel.TLabel", wraplength=480).grid(
            row=1,
            column=0,
            sticky="ew",
            padx=14,
            pady=(0, 8),
        )
        entry_value = tk.StringVar()
        entry = ttk.Entry(top, textvariable=entry_value)
        entry.grid(row=2, column=0, sticky="ew", padx=14, pady=(0, 12))

        actions = ttk.Frame(top)
        actions.grid(row=3, column=0, sticky="ew", padx=14, pady=(0, 14))
        actions.columnconfigure(0, weight=1)
        actions.columnconfigure(1, weight=1)

        def cancel() -> None:
            top.destroy()

        def confirm() -> None:
            if entry_value.get().strip() != phrase:
                top.destroy()
                return
            confirmed.set(True)
            top.destroy()

        ttk.Button(actions, text="Hủy", command=cancel).grid(row=0, column=0, sticky="ew", padx=(0, 6))
        ttk.Button(actions, text="Xóa", style="Danger.TButton", command=confirm).grid(row=0, column=1, sticky="ew", padx=(6, 0))
        top.protocol("WM_DELETE_WINDOW", cancel)
        entry.bind("<Return>", lambda _event: confirm())
        entry.focus_set()
        self.wait_window(top)
        return confirmed.get()

    def delete_selected_class(self) -> None:
        if not self.selected_class_name:
            messagebox.showinfo("Cài đặt", "Chọn lớp cần xóa trong danh sách lớp.")
            return
        confirmed = self.confirm_delete_phrase(
            "Xóa lớp",
            f"Xóa lớp {self.selected_class_name} và tất cả học sinh trong lớp này?",
            f"Xóa lớp {self.selected_class_name}",
        )
        if not confirmed:
            return
        self.db.delete_class(self.selected_class_name, delete_students=True)
        self.selected_class_name = ""
        self.class_name.set("")
        self.teacher_name.set("")
        self.student_name.set("")
        self.student_role.set("")
        self.student_image.set("")
        self.update_student_image_status()
        self.known_face_templates = None
        self.refresh_all()
        self.local_autosave("class delete")

    def open_student_camera_capture(self) -> None:
        student_name = self.student_name.get().strip()
        class_name = self.class_name.get().strip() or self.selected_class_name.strip()
        if not student_name or not class_name:
            messagebox.showinfo("Camera", "Nhập tên học sinh và lớp trước khi chụp ảnh.")
            return
        if self.camera_connected:
            confirmed = messagebox.askyesno(
                "Camera",
                "Camera thời gian thực đang chạy. Tạm dừng để chụp ảnh học sinh?",
            )
            if not confirmed:
                return
            self.disconnect_camera()

        try:
            import cv2  # type: ignore
            from PIL import Image, ImageTk  # type: ignore
        except ImportError:
            messagebox.showwarning("Camera", "Cài opencv-python và Pillow để xem trước/chụp ảnh camera.")
            return

        source = self.camera_source.get().strip() or "0"
        capture = self._open_camera_capture(cv2, source)
        if not self._probe_camera_capture(capture):
            messagebox.showwarning("Camera", f"Không mở được nguồn camera {source}.")
            capture.release()
            return

        capture_steps = [
            "Nhìn thẳng vào camera",
            "Quay mặt nhẹ sang trái",
            "Quay mặt nhẹ sang phải",
            "Ngẩng mặt lên nhẹ",
            "Cúi mặt xuống nhẹ",
        ]
        top = tk.Toplevel(self)
        top.title("Chụp ảnh nhận diện")
        top.geometry("760x620")
        top.minsize(520, 440)
        top.configure(bg="#111827")
        top.transient(self)

        preview = tk.Label(top, bg="#020617")
        preview.pack(fill="both", expand=True, padx=12, pady=(12, 8))
        status = tk.Label(
            top,
            text=f"{capture_steps[0]} (1/{len(capture_steps)})",
            bg="#111827",
            fg="#fbbf24",
            font=("Segoe UI", 11, "bold"),
        )
        status.pack(fill="x", padx=12)

        actions = tk.Frame(top, bg="#111827")
        actions.pack(fill="x", padx=12, pady=12)
        capture_button = ttk.Button(actions, text="Chụp")
        capture_button.pack(side="left", fill="x", expand=True)
        ttk.Button(actions, text="Hủy", command=lambda: close_preview()).pack(
            side="left",
            fill="x",
            expand=True,
            padx=(8, 0),
        )

        state: dict[str, object] = {"after_id": None, "frame": None, "faces": [], "captures": [], "step": 0}

        def close_preview() -> None:
            after_id = state.get("after_id")
            if after_id is not None:
                try:
                    top.after_cancel(str(after_id))
                except tk.TclError:
                    pass
            capture.release()
            top.destroy()

        def save_capture() -> None:
            frame = state.get("frame")
            faces = state.get("faces")
            if frame is None or not faces:
                messagebox.showinfo("Camera", "Không phát hiện khuôn mặt rõ. Điều chỉnh vị trí trước khi chụp.")
                return
            captures = state["captures"]
            if isinstance(captures, list):
                captures.append(frame.copy())
            state["step"] = int(state["step"]) + 1
            if int(state["step"]) >= len(capture_steps):
                show_capture_confirmation()
                return
            status.configure(
                text=f"{capture_steps[int(state['step'])]} ({int(state['step']) + 1}/{len(capture_steps)})",
                fg="#fbbf24",
            )

        def update_preview() -> None:
            ok, frame = capture.read()
            if not ok:
                status.configure(text="Không đọc được khung hình từ camera", fg="#f87171")
                state["after_id"] = top.after(100, update_preview)
                return

            state["frame"] = frame.copy()
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            faces = self.detect_faces(cv2, gray, min_size=(60, 60), include_rotations=True)
            state["faces"] = faces

            display_frame = frame.copy()
            for index, (x, y, w, h) in enumerate(faces, start=1):
                cv2.rectangle(display_frame, (x, y), (x + w, y + h), (34, 197, 94), 3)
                cv2.putText(
                    display_frame,
                    f"Mặt {index}",
                    (x, max(24, y - 10)),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.7,
                    (34, 197, 94),
                    2,
                )

            if len(faces):
                status.configure(
                    text=f"{capture_steps[int(state['step'])]} ({int(state['step']) + 1}/{len(capture_steps)})",
                    fg="#86efac",
                )
            else:
                status.configure(text="Đưa khuôn mặt vào trong khung trước khi chụp", fg="#fbbf24")

            rgb = cv2.cvtColor(display_frame, cv2.COLOR_BGR2RGB)
            image = Image.fromarray(rgb)
            box_w = max(preview.winfo_width(), 480)
            box_h = max(preview.winfo_height(), 320)
            image.thumbnail((box_w, box_h), Image.Resampling.LANCZOS)
            photo = ImageTk.PhotoImage(image)
            preview.configure(image=photo)
            preview.image = photo
            state["after_id"] = top.after(30, update_preview)

        def show_capture_confirmation() -> None:
            after_id = state.get("after_id")
            if after_id is not None:
                try:
                    top.after_cancel(str(after_id))
                except tk.TclError:
                    pass
                state["after_id"] = None
            capture_button.configure(state="disabled")
            captures = state.get("captures")
            if not isinstance(captures, list):
                return

            confirm = tk.Toplevel(top)
            confirm.title("Xác nhận ảnh đã chụp")
            confirm.geometry("900x560")
            confirm.minsize(720, 460)
            confirm.transient(top)
            confirm.configure(bg="#111827")
            tk.Label(
                confirm,
                text="Kiểm tra ảnh đã chụp. Xác nhận để lưu vào SQLite.",
                bg="#111827",
                fg="#f9fafb",
                font=("Segoe UI", 12, "bold"),
            ).pack(fill="x", padx=12, pady=(12, 8))

            grid = tk.Frame(confirm, bg="#111827")
            grid.pack(fill="both", expand=True, padx=12, pady=8)
            thumbs = []
            for index, frame in enumerate(captures):
                rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                image = Image.fromarray(rgb)
                image.thumbnail((170, 130), Image.Resampling.LANCZOS)
                photo = ImageTk.PhotoImage(image)
                thumbs.append(photo)
                cell = tk.Frame(grid, bg="#111827")
                cell.grid(row=index // 3, column=index % 3, padx=8, pady=8, sticky="nsew")
                tk.Label(cell, image=photo, bg="#020617").pack(fill="both", expand=True)
                tk.Label(cell, text=capture_steps[index], bg="#111827", fg="#d1d5db").pack(fill="x", pady=(4, 0))
            confirm.thumbs = thumbs

            def retake() -> None:
                confirm.destroy()
                state["captures"] = []
                state["step"] = 0
                capture_button.configure(state="normal")
                update_preview()

            def confirm_save() -> None:
                image_blobs = [self.encode_frame_jpeg(cv2, frame) for frame in captures]
                image_blobs = [image for image in image_blobs if image]
                if not image_blobs:
                    messagebox.showinfo("Camera", "Không lưu được ảnh. Vui lòng chụp lại.")
                    return
                self.student_image.set("sqlite")
                self.known_face_templates = None
                if self.selected_student_id is None:
                    self.pending_student_images = image_blobs
                else:
                    self.db.replace_student_images(self.selected_student_id, image_blobs)
                    self.db.update_student(
                        self.selected_student_id,
                        student_name,
                        class_name,
                        "",
                        role=self.student_role.get(),
                    )
                    self.refresh_all()
                    self.local_autosave("student photos")
                self.update_student_image_status()
                confirm.destroy()
                close_preview()

            confirm_actions = tk.Frame(confirm, bg="#111827")
            confirm_actions.pack(fill="x", padx=12, pady=12)
            ttk.Button(confirm_actions, text="Chụp lại", command=retake).pack(side="left", fill="x", expand=True)
            ttk.Button(confirm_actions, text="Lưu ảnh", style="Primary.TButton", command=confirm_save).pack(
                side="left",
                fill="x",
                expand=True,
                padx=(8, 0),
            )

        capture_button.configure(command=save_capture)
        top.protocol("WM_DELETE_WINDOW", close_preview)
        update_preview()

    def add_student(self) -> None:
        student_name = self.student_name.get().strip()
        class_name = self.class_name.get().strip() or self.selected_class_name.strip()
        role = self.student_role.get().strip()
        if not student_name or not class_name:
            messagebox.showinfo("Cài đặt", "Tên học sinh và lớp là bắt buộc.")
            return
        if not self.pending_student_images:
            messagebox.showinfo("Cài đặt", "Chụp ảnh học sinh trước khi thêm.")
            return
        student_id = self.db.add_student(student_name, class_name, "", role=role)
        if student_id:
            self.db.replace_student_images(student_id, self.pending_student_images)
            self.db.update_student(student_id, student_name, class_name, "", role=role)
        self.selected_class_name = class_name
        self.selected_student_id = None
        self.student_name.set("")
        self.student_role.set("")
        self.student_image.set("")
        self.pending_student_images = []
        self.update_student_image_status()
        self.known_face_templates = None
        self.refresh_all()
        self.local_autosave("student add")

    def on_student_select(self, _event: tk.Event) -> None:
        selected_items = self.students_tree.selection()
        if not selected_items:
            return
        values = self.students_tree.item(selected_items[0], "values")
        self.select_student_values(values)

    def select_student_values(self, values: object) -> None:
        self.selected_student_id = int(values[0])
        self.pending_student_images = []
        self.student_name.set(str(values[2]))
        self.student_role.set(str(values[3]))
        self.class_name.set(str(values[4]))
        self.selected_class_name = str(values[4])
        self.student_image.set(str(values[6]))
        self.update_student_image_status()

    def update_student_image_status(self) -> None:
        self.update_student_image_preview()
        if not hasattr(self, "student_image_status"):
            return
        count = self.current_form_image_count()
        if count:
            self.student_image_status.configure(text=f"Ảnh: đã chụp {count}")
        else:
            self.student_image_status.configure(text="Ảnh: chưa chụp")

    def update_selected_student(self) -> None:
        if self.selected_student_id is None:
            messagebox.showinfo("Cài đặt", "Chọn học sinh cần sửa trong danh sách.")
            return
        student_name = self.student_name.get().strip()
        class_name = self.class_name.get().strip() or self.selected_class_name.strip()
        role = self.student_role.get().strip()
        if not student_name or not class_name:
            messagebox.showinfo("Cài đặt", "Tên học sinh và lớp là bắt buộc.")
            return
        image_path = ""
        if not self.db.student_image_count(self.selected_student_id):
            messagebox.showinfo("Cài đặt", "Học sinh phải có ảnh nhận diện.")
            return
        self.db.update_student(
            self.selected_student_id,
            student_name,
            class_name,
            image_path,
            role=role,
        )
        self.student_image.set(image_path)
        self.selected_class_name = class_name
        self.update_student_image_status()
        self.known_face_templates = None
        self.refresh_all()
        self.local_autosave("student update")
        messagebox.showinfo("Cài đặt", "Đã cập nhật học sinh.")

    def delete_selected_student(self) -> None:
        values = None
        for tree_name in ("admin_students_tree", "students_tree"):
            tree = getattr(self, tree_name, None)
            if tree is None:
                continue
            selected_items = tree.selection()
            if selected_items:
                values = tree.item(selected_items[0], "values")
                break
        if values is None:
            messagebox.showinfo("Cài đặt", "Chọn học sinh cần xóa trong danh sách.")
            return
        student_id = int(values[0])
        student_name = values[2]
        confirmed = self.confirm_delete_phrase(
            "Xóa học sinh",
            f"Xóa học sinh {student_name}?",
            f"Xóa học sinh {student_name}",
        )
        if not confirmed:
            return
        self.db.delete_student(student_id)
        self.selected_student_id = None
        self.student_name.set("")
        self.student_role.set("")
        self.student_image.set("")
        self.update_student_image_status()
        self.known_face_templates = None
        self.refresh_all()
        self.local_autosave("student delete")

    def save_exam_mode(self) -> None:
        self.db.set_setting("exam_mode", "1" if self.exam_mode.get() else "0")
        if self.exam_mode.get():
            self.open_exam_timer_window()
        else:
            self.stop_exam_alarm()
            self.stop_countdown()
            self.close_exam_timer_window()
        self.apply_exam_ui()
        self.draw_camera_frame()
        self.local_autosave("exam mode")

    def apply_exam_ui(self) -> None:
        active = self.exam_mode.get()
        threshold = EXAM_SLEEP_THRESHOLD_SECONDS if active else DEFAULT_SLEEP_THRESHOLD_SECONDS
        self.exam_badge.configure(text="ĐANG THI" if active else "")
        self.update_exam_locked_tab_titles()
        self.random_button.configure(state="disabled" if active else "normal")
        if hasattr(self, "random_window_check"):
            self.random_window_check.configure(state="disabled" if active else "normal")
            if active:
                self.close_random_window()
        self.ai_button.configure(state="disabled" if active else "normal")
        self.ai_entry.configure(state="disabled" if active else "normal")
        for button in getattr(self, "ai_quick_buttons", []):
            button.configure(state="disabled" if active else "normal")
        self.exam_status.configure(
            text=(
                f"Vòng quay: {'khóa' if active else 'mở'} | Trợ lý: {'khóa' if active else 'mở'} | "
                f"Ngưỡng phát hiện ngủ gật: >{threshold}s"
            )
        )
        self.update_exam_timer_display()

    def format_countdown_time(self) -> str:
        hours = self.countdown_remaining // 3600
        minutes = (self.countdown_remaining % 3600) // 60
        seconds = self.countdown_remaining % 60
        return f"{hours:02d}:{minutes:02d}:{seconds:02d}"

    def open_exam_timer_window(self) -> None:
        if self.exam_timer_window is not None and self.exam_timer_window.winfo_exists():
            self.exam_timer_window.lift()
            self.exam_timer_window.attributes("-topmost", True)
            return

        top = tk.Toplevel(self)
        self.exam_timer_window = top
        top.title("Đồng hồ thi")
        top.geometry("520x260+80+80")
        top.minsize(420, 220)
        top.configure(bg="#020617")
        top.attributes("-topmost", True)
        top.protocol("WM_DELETE_WINDOW", self.close_exam_timer_window)

        tk.Label(
            top,
            text="CHẾ ĐỘ THI",
            bg="#020617",
            fg="#f8fafc",
            font=("Segoe UI", 22, "bold"),
        ).pack(pady=(18, 4))
        self.exam_timer_label = tk.Label(
            top,
            text=self.format_countdown_time(),
            bg="#020617",
            fg="#facc15",
            font=("Consolas", 62, "bold"),
        )
        self.exam_timer_label.pack(fill="x", padx=20, pady=(4, 8))
        self.exam_timer_status = tk.Label(
            top,
            text="Sẵn sàng bắt đầu",
            bg="#020617",
            fg="#93c5fd",
            font=("Segoe UI", 14, "bold"),
        )
        self.exam_timer_status.pack(fill="x", padx=20)

        actions = tk.Frame(top, bg="#020617")
        actions.pack(fill="x", padx=20, pady=18)
        ttk.Button(actions, text="Bắt đầu", command=self.start_countdown).pack(side="left", fill="x", expand=True)
        ttk.Button(actions, text="Dừng", command=self.stop_countdown).pack(side="left", fill="x", expand=True, padx=8)
        ttk.Button(actions, text="Đặt lại", command=self.reset_countdown).pack(side="left", fill="x", expand=True)
        self.update_exam_timer_display()

    def close_exam_timer_window(self) -> None:
        self.stop_exam_alarm()
        if self.exam_timer_window is not None and self.exam_timer_window.winfo_exists():
            self.exam_timer_window.destroy()
        self.exam_timer_window = None
        self.exam_timer_label = None
        self.exam_timer_status = None

    def cancel_countdown_tick(self) -> None:
        if self.countdown_after_id is not None:
            try:
                self.after_cancel(self.countdown_after_id)
            except tk.TclError:
                pass
            self.countdown_after_id = None

    def stop_exam_alarm(self) -> None:
        self.exam_alarm_active = False
        if self.exam_alarm_after_id is not None:
            try:
                self.after_cancel(self.exam_alarm_after_id)
            except tk.TclError:
                pass
            self.exam_alarm_after_id = None

    def update_exam_timer_display(self) -> None:
        text = self.format_countdown_time()
        if hasattr(self, "countdown_label"):
            self.countdown_label.configure(text=text)
        if self.exam_timer_label is not None:
            self.exam_timer_label.configure(text=text)
        if self.exam_timer_status is not None:
            status = (
                "HẾT GIỜ - ĐÓNG CỬA SỔ ĐỂ TẮT CHUÔNG"
                if self.exam_alarm_active
                else "Đang đếm ngược"
                if self.countdown_running
                else "Tạm dừng"
                if self.countdown_remaining
                else "Sẵn sàng bắt đầu"
            )
            self.exam_timer_status.configure(text=status)

    def play_exam_end_bell(self) -> None:
        if winsound:
            winsound.Beep(1047, 220)
            winsound.Beep(784, 220)
        else:
            self.bell()

    def start_exam_alarm(self) -> None:
        self.exam_alarm_active = True
        self.open_exam_timer_window()
        if self.exam_timer_window is not None:
            self.exam_timer_window.configure(bg="#7f1d1d")
            self.exam_timer_window.lift()
            self.exam_timer_window.attributes("-topmost", True)
        if self.exam_timer_label is not None:
            self.exam_timer_label.configure(bg="#7f1d1d", fg="#ffffff")
        if self.exam_timer_status is not None:
            self.exam_timer_status.configure(bg="#7f1d1d", fg="#fee2e2")
        self.update_exam_timer_display()
        self.ring_exam_alarm()

    def ring_exam_alarm(self) -> None:
        if not self.exam_alarm_active:
            return
        self.play_exam_end_bell()
        if self.exam_timer_window is not None and self.exam_timer_window.winfo_exists():
            current_bg = self.exam_timer_label.cget("bg") if self.exam_timer_label is not None else "#7f1d1d"
            next_bg = "#991b1b" if current_bg == "#7f1d1d" else "#7f1d1d"
            self.exam_timer_window.configure(bg=next_bg)
            if self.exam_timer_label is not None:
                self.exam_timer_label.configure(bg=next_bg)
            if self.exam_timer_status is not None:
                self.exam_timer_status.configure(bg=next_bg)
        self.exam_alarm_after_id = self.after(900, self.ring_exam_alarm)

    def start_countdown(self) -> None:
        self.stop_exam_alarm()
        if self.exam_mode.get():
            self.open_exam_timer_window()
            if self.exam_timer_window is not None:
                self.exam_timer_window.configure(bg="#020617")
            if self.exam_timer_label is not None:
                self.exam_timer_label.configure(bg="#020617", fg="#facc15")
            if self.exam_timer_status is not None:
                self.exam_timer_status.configure(bg="#020617", fg="#93c5fd")
        self.cancel_countdown_tick()
        self.db.set_setting("countdown_minutes", str(self.countdown_minutes.get()))
        self.local_autosave("countdown minutes")
        self.countdown_remaining = int(self.countdown_minutes.get()) * 60
        self.countdown_running = True
        self.tick_countdown()

    def stop_countdown(self) -> None:
        self.countdown_running = False
        self.cancel_countdown_tick()
        self.stop_exam_alarm()
        self.update_exam_timer_display()

    def reset_countdown(self) -> None:
        self.countdown_running = False
        self.cancel_countdown_tick()
        self.stop_exam_alarm()
        self.countdown_remaining = 0
        self.update_exam_timer_display()

    def tick_countdown(self) -> None:
        self.update_exam_timer_display()
        if self.countdown_running and self.countdown_remaining > 0:
            self.countdown_remaining -= 1
            self.countdown_after_id = self.after(1000, self.tick_countdown)
        elif self.countdown_running:
            self.countdown_running = False
            self.countdown_after_id = None
            self.update_exam_timer_display()
            self.start_exam_alarm()
