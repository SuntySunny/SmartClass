from dataclasses import dataclass


@dataclass(frozen=True)
class Student:
    id: int
    name: str
    class_name: str
    image_path: str
    face_encoding: str
    attendance: str
    student_number: str = ""
    role: str = ""


@dataclass
class StudentState:
    name: str
    sleeping: bool
    focus_score: int
    bbox: tuple[int, int, int, int]
