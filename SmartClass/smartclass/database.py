import sqlite3
from pathlib import Path
from typing import Iterable

from smartclass.models import Student


ClassRow = dict[str, str | int]


SCHEMA = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS teachers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    email TEXT DEFAULT '',
    phone TEXT DEFAULT ''
);

CREATE TABLE IF NOT EXISTS classes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    teacher_id INTEGER,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (teacher_id) REFERENCES teachers(id)
);

CREATE TABLE IF NOT EXISTS students (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    class_name TEXT NOT NULL,
    student_number TEXT DEFAULT '',
    role TEXT DEFAULT '',
    image_path TEXT DEFAULT '',
    face_encoding TEXT DEFAULT '',
    attendance TEXT DEFAULT 'absent',
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS student_images (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id INTEGER NOT NULL,
    image_data BLOB NOT NULL,
    mime_type TEXT DEFAULT 'image/jpeg',
    sort_order INTEGER DEFAULT 0,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (student_id) REFERENCES students(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS attendance_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id INTEGER,
    status TEXT NOT NULL,
    anti_spoof_passed INTEGER DEFAULT 0,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (student_id) REFERENCES students(id)
);

CREATE TABLE IF NOT EXISTS focus_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id INTEGER,
    sleeping INTEGER DEFAULT 0,
    focus_score INTEGER DEFAULT 100,
    bbox TEXT DEFAULT '',
    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (student_id) REFERENCES students(id)
);

CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS ai_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    question TEXT NOT NULL,
    answer TEXT NOT NULL,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS subject_reviews (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    class_name TEXT NOT NULL,
    teacher TEXT NOT NULL,
    subject TEXT NOT NULL,
    session TEXT DEFAULT '',
    periods TEXT DEFAULT '',
    required_score TEXT NOT NULL,
    absent TEXT DEFAULT '',
    comment TEXT DEFAULT '',
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS random_wheel_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    class_name TEXT NOT NULL DEFAULT '',
    student_id INTEGER,
    student_name TEXT NOT NULL DEFAULT '',
    action TEXT NOT NULL,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);
"""


class Database:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.init()

    def connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    def init(self) -> None:
        with self.connect() as conn:
            conn.executescript(SCHEMA)
            self.ensure_student_columns(conn)
            self.ensure_subject_review_columns(conn)
            conn.execute(
                "INSERT OR IGNORE INTO settings(key, value) VALUES('exam_mode', '0')"
            )
            conn.execute(
                "INSERT OR IGNORE INTO settings(key, value) VALUES('countdown_minutes', '30')"
            )

    def ensure_student_columns(self, conn: sqlite3.Connection) -> None:
        columns = {row["name"] for row in conn.execute("PRAGMA table_info(students)").fetchall()}
        if "student_number" not in columns:
            conn.execute("ALTER TABLE students ADD COLUMN student_number TEXT DEFAULT ''")
        if "role" not in columns:
            conn.execute("ALTER TABLE students ADD COLUMN role TEXT DEFAULT ''")

    def ensure_subject_review_columns(self, conn: sqlite3.Connection) -> None:
        columns = {row["name"] for row in conn.execute("PRAGMA table_info(subject_reviews)").fetchall()}
        if "session" not in columns:
            conn.execute("ALTER TABLE subject_reviews ADD COLUMN session TEXT DEFAULT ''")

    def log_random_wheel_event(self, class_name: str, student_id: int | None, student_name: str, action: str) -> None:
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO random_wheel_logs(class_name, student_id, student_name, action)
                VALUES(?, ?, ?, ?)
                """,
                (class_name.strip(), student_id, student_name.strip(), action.strip()),
            )

    def random_wheel_daily_summary(self, class_name: str | None = None, date_value: str | None = None) -> dict[str, int]:
        from datetime import date

        date_value = date_value or date.today().isoformat()
        query = (
            "SELECT "
            "COUNT(*) AS total, "
            "SUM(CASE WHEN action = 'selected' THEN 1 ELSE 0 END) AS selected_count, "
            "SUM(CASE WHEN action = 'correct' THEN 1 ELSE 0 END) AS correct_count, "
            "SUM(CASE WHEN action = 'wrong' THEN 1 ELSE 0 END) AS wrong_count, "
            "SUM(CASE WHEN action = 'removed' THEN 1 ELSE 0 END) AS removed_count "
            "FROM random_wheel_logs "
            "WHERE date(created_at) = date(?)"
        )
        params: list[str] = [date_value]
        if class_name:
            query += " AND class_name = ?"
            params.append(class_name.strip())
        with self.connect() as conn:
            row = conn.execute(query, params).fetchone()
        return {
            "total": int(row["total"] or 0),
            "selected_count": int(row["selected_count"] or 0),
            "correct_count": int(row["correct_count"] or 0),
            "wrong_count": int(row["wrong_count"] or 0),
            "removed_count": int(row["removed_count"] or 0),
        }

    def get_setting(self, key: str, default: str = "") -> str:
        with self.connect() as conn:
            row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else default

    def set_setting(self, key: str, value: str) -> None:
        with self.connect() as conn:
            conn.execute(
                "INSERT INTO settings(key, value) VALUES(?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, value),
            )

    def upsert_teacher(self, name: str) -> int:
        name = name.strip()
        if not name:
            return 0
        with self.connect() as conn:
            row = conn.execute("SELECT id FROM teachers WHERE name = ?", (name,)).fetchone()
            if row:
                return int(row["id"])
            cur = conn.execute("INSERT INTO teachers(name) VALUES(?)", (name,))
            return int(cur.lastrowid)

    def upsert_class(self, name: str, teacher_name: str) -> None:
        name = name.strip()
        if not name:
            return
        teacher_name = teacher_name.strip()
        if not teacher_name:
            with self.connect() as conn:
                conn.execute("INSERT OR IGNORE INTO classes(name, teacher_id) VALUES(?, NULL)", (name,))
            return
        teacher_id = self.upsert_teacher(teacher_name)
        with self.connect() as conn:
            conn.execute(
                "INSERT INTO classes(name, teacher_id) VALUES(?, ?) "
                "ON CONFLICT(name) DO UPDATE SET teacher_id = excluded.teacher_id",
                (name, teacher_id or None),
            )

    def list_classes(self) -> list[str]:
        with self.connect() as conn:
            rows = conn.execute("SELECT name FROM classes ORDER BY name").fetchall()
        return [row["name"] for row in rows]

    def list_class_rows(self) -> list[ClassRow]:
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT classes.id, classes.name, COALESCE(teachers.name, '') AS teacher_name
                FROM classes
                LEFT JOIN teachers ON teachers.id = classes.teacher_id
                ORDER BY classes.name
                """
            ).fetchall()
        return [
            {
                "id": int(row["id"]),
                "name": row["name"],
                "teacher_name": row["teacher_name"],
            }
            for row in rows
        ]

    def has_roster(self) -> bool:
        with self.connect() as conn:
            student_count = conn.execute("SELECT COUNT(*) FROM students").fetchone()[0]
            class_count = conn.execute("SELECT COUNT(*) FROM classes").fetchone()[0]
        return bool(student_count or class_count)

    def rename_class(self, old_name: str, new_name: str, teacher_name: str) -> None:
        old_name = old_name.strip()
        new_name = new_name.strip()
        if not old_name or not new_name:
            return
        teacher_id = self.upsert_teacher(teacher_name)
        with self.connect() as conn:
            conn.execute(
                "UPDATE classes SET name = ?, teacher_id = ? WHERE name = ?",
                (new_name, teacher_id or None, old_name),
            )
            conn.execute(
                "UPDATE students SET class_name = ? WHERE class_name = ?",
                (new_name, old_name),
            )
            conn.execute(
                "UPDATE subject_reviews SET class_name = ? WHERE class_name = ?",
                (new_name, old_name),
            )

    def delete_class(self, class_name: str, delete_students: bool = True) -> None:
        class_name = class_name.strip()
        if not class_name:
            return
        with self.connect() as conn:
            if delete_students:
                rows = conn.execute(
                    "SELECT id FROM students WHERE class_name = ?",
                    (class_name,),
                ).fetchall()
                student_ids = [int(row["id"]) for row in rows]
                for student_id in student_ids:
                    conn.execute("DELETE FROM student_images WHERE student_id = ?", (student_id,))
                    conn.execute("DELETE FROM attendance_logs WHERE student_id = ?", (student_id,))
                    conn.execute("DELETE FROM focus_logs WHERE student_id = ?", (student_id,))
                conn.execute("DELETE FROM students WHERE class_name = ?", (class_name,))
            conn.execute("DELETE FROM subject_reviews WHERE class_name = ?", (class_name,))
            conn.execute("DELETE FROM classes WHERE name = ?", (class_name,))

    def add_student(
        self,
        name: str,
        class_name: str,
        image_path: str = "",
        student_number: str = "",
        role: str = "",
    ) -> int:
        if not name.strip() or not class_name.strip():
            return 0
        self.upsert_class(class_name, "")
        if not student_number.strip():
            student_number = self.next_student_number(class_name)
        with self.connect() as conn:
            cur = conn.execute(
                "INSERT INTO students(name, class_name, image_path, student_number, role) VALUES(?, ?, ?, ?, ?)",
                (name.strip(), class_name.strip(), image_path.strip(), student_number.strip(), role.strip()),
            )
            return int(cur.lastrowid)

    def next_student_number(self, class_name: str) -> str:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT student_number FROM students WHERE class_name = ?",
                (class_name.strip(),),
            ).fetchall()
        max_number = 0
        for row in rows:
            value = str(row["student_number"] or "").strip()
            if value.isdigit():
                max_number = max(max_number, int(value))
        return str(max_number + 1)

    def delete_student(self, student_id: int) -> None:
        with self.connect() as conn:
            conn.execute("DELETE FROM student_images WHERE student_id = ?", (student_id,))
            conn.execute("DELETE FROM attendance_logs WHERE student_id = ?", (student_id,))
            conn.execute("DELETE FROM focus_logs WHERE student_id = ?", (student_id,))
            conn.execute("DELETE FROM students WHERE id = ?", (student_id,))

    def clear_roster(self) -> None:
        with self.connect() as conn:
            conn.execute("DELETE FROM attendance_logs")
            conn.execute("DELETE FROM focus_logs")
            conn.execute("DELETE FROM student_images")
            conn.execute("DELETE FROM students")
            conn.execute("DELETE FROM classes")

    def update_student(
        self,
        student_id: int,
        name: str,
        class_name: str,
        image_path: str = "",
        student_number: str | None = None,
        role: str | None = None,
    ) -> None:
        if not name.strip() or not class_name.strip():
            return
        self.upsert_class(class_name, "")
        with self.connect() as conn:
            conn.execute(
                """
                UPDATE students
                SET name = ?,
                    class_name = ?,
                    image_path = ?,
                    student_number = COALESCE(?, student_number),
                    role = COALESCE(?, role)
                WHERE id = ?
                """,
                (
                    name.strip(),
                    class_name.strip(),
                    image_path.strip(),
                    student_number.strip() if student_number is not None else None,
                    role.strip() if role is not None else None,
                    student_id,
                ),
            )

    def list_students(self, class_name: str | None = None) -> list[Student]:
        query = "SELECT * FROM students"
        params: Iterable[str] = ()
        if class_name:
            query += " WHERE class_name = ?"
            params = (class_name,)
        query += " ORDER BY class_name, CAST(student_number AS INTEGER), name"
        with self.connect() as conn:
            rows = conn.execute(query, tuple(params)).fetchall()
        return [
            Student(
                id=int(row["id"]),
                name=row["name"],
                class_name=row["class_name"],
                image_path=row["image_path"],
                face_encoding=row["face_encoding"],
                attendance=row["attendance"],
                student_number=row["student_number"],
                role=row["role"],
            )
            for row in rows
        ]

    def student_image_count(self, student_id: int) -> int:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT COUNT(*) AS count FROM student_images WHERE student_id = ?",
                (student_id,),
            ).fetchone()
        return int(row["count"]) if row else 0

    def student_images(self, student_id: int, limit: int | None = None) -> list[bytes]:
        query = "SELECT image_data FROM student_images WHERE student_id = ? ORDER BY sort_order, id"
        params: tuple[int, ...] = (student_id,)
        if limit is not None:
            query += " LIMIT ?"
            params = (student_id, limit)
        with self.connect() as conn:
            rows = conn.execute(query, params).fetchall()
        return [bytes(row["image_data"]) for row in rows]

    def first_student_image(self, student_id: int) -> bytes | None:
        images = self.student_images(student_id, limit=1)
        return images[0] if images else None

    def replace_student_images(self, student_id: int, images: list[bytes], mime_type: str = "image/jpeg") -> None:
        with self.connect() as conn:
            conn.execute("DELETE FROM student_images WHERE student_id = ?", (student_id,))
            for index, image_data in enumerate(images, start=1):
                if not image_data:
                    continue
                conn.execute(
                    """
                    INSERT INTO student_images(student_id, image_data, mime_type, sort_order)
                    VALUES(?, ?, ?, ?)
                    """,
                    (student_id, sqlite3.Binary(image_data), mime_type, index),
                )

    def add_student_images(self, student_id: int, images: list[bytes], mime_type: str = "image/jpeg") -> None:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT COALESCE(MAX(sort_order), 0) AS max_order FROM student_images WHERE student_id = ?",
                (student_id,),
            ).fetchone()
            sort_order = int(row["max_order"] or 0) if row else 0
            for image_data in images:
                if not image_data:
                    continue
                sort_order += 1
                conn.execute(
                    """
                    INSERT INTO student_images(student_id, image_data, mime_type, sort_order)
                    VALUES(?, ?, ?, ?)
                    """,
                    (student_id, sqlite3.Binary(image_data), mime_type, sort_order),
                )

    def mark_attendance(self, student_id: int, status: str, anti_spoof_passed: bool) -> None:
        with self.connect() as conn:
            conn.execute(
                "UPDATE students SET attendance = ? WHERE id = ?",
                (status, student_id),
            )
            conn.execute(
                "INSERT INTO attendance_logs(student_id, status, anti_spoof_passed) "
                "VALUES(?, ?, ?)",
                (student_id, status, int(anti_spoof_passed)),
            )

    def save_ai_history(self, question: str, answer: str) -> None:
        with self.connect() as conn:
            conn.execute(
                "INSERT INTO ai_history(question, answer) VALUES(?, ?)",
                (question, answer),
            )

    def save_subject_review(
        self,
        class_name: str,
        teacher: str,
        subject: str,
        session: str,
        periods: str,
        required_score: str,
        absent: str,
        comment: str,
    ) -> int:
        with self.connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO subject_reviews(
                    class_name,
                    teacher,
                    subject,
                    session,
                    periods,
                    required_score,
                    absent,
                    comment
                )
                VALUES(?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    class_name.strip(),
                    teacher.strip(),
                    subject.strip(),
                    session.strip(),
                    periods.strip(),
                    required_score.strip(),
                    absent.strip(),
                    comment.strip(),
                ),
            )
            return int(cur.lastrowid)

    def list_subject_reviews(self, class_name: str | None = None) -> list[dict[str, str | int]]:
        query = "SELECT * FROM subject_reviews"
        params: tuple[str, ...] = ()
        if class_name:
            query += " WHERE class_name = ?"
            params = (class_name.strip(),)
        query += " ORDER BY datetime(created_at) DESC, id DESC"
        with self.connect() as conn:
            rows = conn.execute(query, params).fetchall()
        return [
            {
                "id": int(row["id"]),
                "class_name": row["class_name"],
                "teacher": row["teacher"],
                "subject": row["subject"],
                "session": row["session"],
                "periods": row["periods"],
                "required_score": row["required_score"],
                "absent": row["absent"],
                "comment": row["comment"],
                "created_at": row["created_at"],
            }
            for row in rows
        ]
