import ast
import operator
import random
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass, field

from smartclass.models import Student


@dataclass(frozen=True)
class AIContext:
    students: list[Student]
    selected_class_name: str = ""
    exam_mode: bool = False
    countdown_minutes: int = 30
    subject_reviews: list[dict[str, str | int]] = field(default_factory=list)
    subject_review_scope: str = ""


STATUS_LABELS = {
    "present": "có mặt",
    "absent": "vắng",
    "suspected_2d": "nghi ảnh 2D",
}

OPENERS = (
    "Mình kiểm tra nhanh như sau:",
    "Theo dữ liệu hiện tại:",
    "Có thể tóm tắt thế này:",
    "Kết quả mình thấy là:",
)

SAFE_MATH_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
    ast.USub: operator.neg,
    ast.UAdd: operator.pos,
}

HELP_TOPICS = {
    "camera": [
        "Vào tab CAMERA, bấm Quét camera để app nhận thiết bị.",
        "Chọn camera trong danh sách rồi bấm Kết nối camera đã chọn.",
        "Trong Dashboard có ô Lớp; để trống để xem tất cả lớp hoặc chọn một lớp để lọc.",
        "Nếu camera không lên hình, kiểm tra ứng dụng khác có đang chiếm camera không, rồi thử quét lại.",
    ],
    "diem danh": [
        "Chọn học sinh trong ô điểm danh.",
        "Cho học sinh chớp mắt, nhìn trái và nhìn phải nếu cần kiểm tra chống ảnh 2D.",
        "Bấm Xác nhận điểm danh để lưu trạng thái.",
    ],
    "vong quay": [
        "Chọn lớp trước nếu muốn quay trong phạm vi một lớp.",
        "Bấm Bắt đầu chọn để quay ngẫu nhiên.",
        "Sau khi chọn, có thể đánh dấu Đúng/Sai hoặc Loại học sinh khỏi lượt quay tiếp theo.",
    ],
    "cai dat": [
        "Mở tab CÀI ĐẶT và nhập mật khẩu mặc định 1111.",
        "Dùng khung lớp để thêm/sửa/xóa lớp.",
        "Dùng khung học sinh để thêm/sửa/xóa học sinh và chụp ảnh nhận diện.",
        "Nút ↻ ở góc phải dùng để làm mới form nhập.",
    ],
    "che do thi": [
        "Vào tab CHẾ ĐỘ THI.",
        "Bật chế độ thi, đặt số phút và bấm Bắt đầu.",
        "Khi chế độ thi bật, AI và vòng quay bị khóa để tránh dùng sai trong giờ kiểm tra.",
    ],
}

FIX_STEPS = {
    "wifi": ["Khởi động lại Wi-Fi.", "Quên mạng rồi kết nối lại.", "Kiểm tra driver mạng.", "Khởi động lại router nếu cần."],
    "bluetooth": ["Tắt/bật Bluetooth.", "Kiểm tra driver Bluetooth.", "Bật lại Bluetooth Support Service."],
    "hdmi": ["Cắm lại cáp HDMI.", "Nhấn Win+P rồi chọn Duplicate hoặc Extend.", "Kiểm tra đúng nguồn vào trên màn hình/TV."],
    "am thanh": ["Chọn đúng loa đầu ra.", "Tăng âm lượng.", "Khởi động lại Windows Audio nếu vẫn lỗi."],
    "loa": ["Chọn đúng loa đầu ra.", "Tăng âm lượng.", "Kiểm tra dây loa hoặc Bluetooth."],
    "mic": ["Chọn đúng microphone đầu vào.", "Kiểm tra quyền microphone.", "Tăng âm lượng input."],
    "camera": ["Bấm Quét camera.", "Chọn camera trong danh sách.", "Bấm Kết nối camera đã chọn.", "Nếu vẫn lỗi, đóng app khác đang dùng camera rồi mở lại."],
}

ACADEMIC_TOPICS = {
    "quang hop": "Quang hợp là quá trình cây xanh dùng ánh sáng, nước và CO2 để tạo chất hữu cơ và giải phóng O2. Phương trình khái quát: 6CO2 + 6H2O -> C6H12O6 + 6O2.",
    "newton": "Định luật II Newton: gia tốc của vật cùng hướng với lực tác dụng và tỉ lệ thuận với lực, tỉ lệ nghịch với khối lượng. Công thức: F = m.a.",
    "pitago": "Định lý Pitago: trong tam giác vuông, bình phương cạnh huyền bằng tổng bình phương hai cạnh góc vuông: c^2 = a^2 + b^2.",
    "dao ham": "Đạo hàm biểu thị tốc độ thay đổi tức thời của hàm số. Ví dụ: nếu y = x^n thì y' = n.x^(n-1).",
    "tich phan": "Tích phân có thể hiểu là phép tính tổng liên tục, thường dùng để tính diện tích, quãng đường hoặc tổng lượng biến thiên.",
    "phuong trinh bac hai": "Phương trình bậc hai ax^2 + bx + c = 0 có biệt thức Delta = b^2 - 4ac. Delta > 0 có 2 nghiệm, Delta = 0 có nghiệm kép, Delta < 0 không có nghiệm thực.",
    "mol": "Mol là đơn vị đo lượng chất. 1 mol chứa khoảng 6,022 x 10^23 hạt vi mô.",
    "axit": "Axit là chất khi tan trong nước thường tạo ion H+ và có thể làm quỳ tím hóa đỏ.",
    "bazo": "Bazơ là chất khi tan trong nước thường tạo ion OH- và có thể làm quỳ tím hóa xanh.",
    "adn": "ADN là phân tử mang thông tin di truyền, gồm các nucleotide với bốn loại base: A, T, G, C.",
    "te bao": "Tế bào là đơn vị cấu trúc và chức năng cơ bản của cơ thể sống.",
    "an du": "Ẩn dụ là gọi tên sự vật, hiện tượng này bằng tên sự vật, hiện tượng khác dựa trên nét tương đồng.",
    "nhan hoa": "Nhân hóa là gọi hoặc tả sự vật bằng từ ngữ vốn dùng cho con người, làm sự vật gần gũi và sinh động hơn.",
}


def normalize_text(value: str) -> str:
    text = unicodedata.normalize("NFD", value.lower())
    text = "".join(ch for ch in text if unicodedata.category(ch) != "Mn")
    text = text.replace("đ", "d")
    text = re.sub(r"[^a-z0-9\s_-]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def has_any(text: str, keywords: tuple[str, ...]) -> bool:
    return any(keyword in text for keyword in keywords)


def opener() -> str:
    return random.choice(OPENERS)


def percentage(part: int, total: int) -> str:
    return "0%" if total <= 0 else f"{part / total:.0%}"


def format_steps(steps: list[str]) -> str:
    return "\n".join(f"{index}. {step}" for index, step in enumerate(steps, start=1))


def class_counts(students: list[Student]) -> Counter[str]:
    return Counter(student.class_name for student in students)


def attendance_counts(students: list[Student]) -> Counter[str]:
    return Counter(student.attendance for student in students)


def image_ready(student: Student) -> bool:
    return bool(student.image_path.strip())


def filtered_students(context: AIContext, question_text: str) -> list[Student]:
    for class_name in {student.class_name for student in context.students}:
        if normalize_text(class_name) in question_text:
            return [student for student in context.students if student.class_name == class_name]
    if context.selected_class_name:
        return [student for student in context.students if student.class_name == context.selected_class_name]
    return context.students


def scope_label(context: AIContext, students: list[Student]) -> str:
    if context.selected_class_name:
        return f"lớp {context.selected_class_name}"
    classes = {student.class_name for student in students}
    if len(classes) == 1:
        return f"lớp {next(iter(classes))}"
    return "tất cả lớp"


def student_names(students: list[Student], limit: int = 8) -> str:
    if not students:
        return "không có"
    names = ", ".join(student.name for student in students[:limit])
    if len(students) > limit:
        names += f", ... và {len(students) - limit} em nữa"
    return names


def safe_eval_math_node(node: ast.AST) -> float:
    if isinstance(node, ast.Expression):
        return safe_eval_math_node(node.body)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return float(node.value)
    if isinstance(node, ast.UnaryOp) and type(node.op) in SAFE_MATH_OPS:
        return float(SAFE_MATH_OPS[type(node.op)](safe_eval_math_node(node.operand)))
    if isinstance(node, ast.BinOp) and type(node.op) in SAFE_MATH_OPS:
        left = safe_eval_math_node(node.left)
        right = safe_eval_math_node(node.right)
        if isinstance(node.op, ast.Pow) and abs(right) > 8:
            raise ValueError("Số mũ quá lớn")
        return float(SAFE_MATH_OPS[type(node.op)](left, right))
    raise ValueError("Biểu thức không hợp lệ")


def answer_math_expression(question: str) -> str | None:
    expression = question.strip().lower()
    expression = expression.replace("×", "*").replace(":", "/")
    expression = re.sub(r"^(tinh|tính|calculate|giai|giải)\s+", "", expression).strip()
    if not re.fullmatch(r"[0-9+\-*/().%\s]+", expression):
        return None
    try:
        value = safe_eval_math_node(ast.parse(expression, mode="eval"))
    except Exception:
        return None
    result = str(int(value)) if value.is_integer() else f"{value:.6g}"
    return f"Kết quả: {expression} = {result}"


def answer_class_summary(context: AIContext) -> str:
    if not context.students:
        return "Chưa có học sinh nào trong cơ sở dữ liệu."
    counts = class_counts(context.students)
    selected = f" Lớp đang chọn: {context.selected_class_name}." if context.selected_class_name else ""
    lines = [f"{opener()} hiện có {len(counts)} lớp và {len(context.students)} học sinh.{selected}"]
    lines.extend(f"- {class_name}: {count} học sinh" for class_name, count in sorted(counts.items()))
    return "\n".join(lines)


def answer_attendance_summary(context: AIContext, students: list[Student]) -> str:
    if not students:
        return "Chưa có học sinh trong phạm vi này."
    counts = attendance_counts(students)
    present = counts.get("present", 0)
    absent = counts.get("absent", 0)
    suspected = counts.get("suspected_2d", 0)
    return (
        f"{opener()} thống kê điểm danh cho {scope_label(context, students)}:\n"
        f"- Tổng số: {len(students)} học sinh\n"
        f"- Có mặt: {present} ({percentage(present, len(students))})\n"
        f"- Vắng: {absent} ({percentage(absent, len(students))})\n"
        f"- Nghi ảnh 2D: {suspected} ({percentage(suspected, len(students))})"
    )


def answer_student_list(students: list[Student], title: str = "Danh sách học sinh", limit: int = 30) -> str:
    if not students:
        return "Chưa có học sinh trong phạm vi này."
    lines = [f"{title} ({len(students)}):"]
    for student in students[:limit]:
        status = STATUS_LABELS.get(student.attendance, student.attendance)
        image_status = "có ảnh" if image_ready(student) else "chưa có ảnh"
        role = student.role or "chưa có chức vụ"
        number = f"STT {student.student_number} - " if student.student_number else ""
        lines.append(f"- {number}{student.name} | {student.class_name} | {role} | {status} | {image_status}")
    if len(students) > limit:
        lines.append(f"... còn {len(students) - limit} học sinh nữa.")
    return "\n".join(lines)


def answer_find_student(context: AIContext, question_text: str) -> str | None:
    best: Student | None = None
    best_score = 0
    for student in context.students:
        name = normalize_text(student.name)
        role = normalize_text(student.role)
        class_name = normalize_text(student.class_name)
        score = 0
        if name and name in question_text:
            score += 30
        for token in name.split():
            if len(token) >= 2 and token in question_text:
                score += len(token)
        if role and role in question_text:
            score += 8
        if class_name and class_name in question_text:
            score += 3
        if student.student_number and str(student.student_number).lower() in question_text:
            score += 12
        if str(student.id) in question_text:
            score += 15
        if score > best_score:
            best = student
            best_score = score
    if best is None or best_score < 3:
        return None
    status = STATUS_LABELS.get(best.attendance, best.attendance)
    role = best.role or "chưa có chức vụ"
    image_status = "đã có ảnh nhận diện" if image_ready(best) else "chưa có ảnh nhận diện"
    return (
        f"{best.name} đang ở lớp {best.class_name}.\n"
        f"- ID: {best.id}\n"
        f"- STT: {best.student_number or 'chưa có'}\n"
        f"- Chức vụ: {role}\n"
        f"- Điểm danh: {status}\n"
        f"- Ảnh nhận diện: {image_status}"
    )


def answer_roles(students: list[Student]) -> str:
    role_students = [student for student in students if student.role.strip()]
    if not role_students:
        return "Chưa có học sinh nào được gán chức vụ trong phạm vi hiện tại."
    return answer_student_list(role_students, "Danh sách học sinh có chức vụ")


def answer_data_quality(context: AIContext, students: list[Student]) -> str:
    if not students:
        return "Chưa có học sinh trong phạm vi này để kiểm tra dữ liệu."
    without_images = [student for student in students if not image_ready(student)]
    suspected = [student for student in students if student.attendance == "suspected_2d"]
    missing_roles = [student for student in students if not student.role.strip()]
    lines = [
        f"{opener()} kiểm tra dữ liệu cho {scope_label(context, students)}:",
        f"- Thiếu ảnh nhận diện: {len(without_images)} học sinh.",
        f"- Nghi ảnh 2D: {len(suspected)} học sinh.",
        f"- Chưa có chức vụ: {len(missing_roles)} học sinh.",
    ]
    if without_images:
        lines.append(f"Cần bổ sung ảnh cho: {student_names(without_images)}.")
    if suspected:
        lines.append(f"Nên điểm danh lại: {student_names(suspected)}.")
    if not without_images and not suspected:
        lines.append("Dữ liệu nhận diện hiện đủ tốt để dùng cơ bản.")
    return "\n".join(lines)


def answer_recognition_advice(students: list[Student]) -> str:
    without_images = [student for student in students if not image_ready(student)]
    lines = [
        "Để nhận diện khuôn mặt ổn định hơn:",
        "1. Mỗi học sinh nên có ít nhất 5 ảnh: thẳng, trái, phải, ngẩng và cúi.",
        "2. Ảnh cần đủ sáng, rõ mặt, không bị che bởi khẩu trang hoặc vật khác.",
        "3. Không dùng ảnh nhóm hoặc ảnh quá mờ.",
        "4. Nếu ánh sáng lớp thay đổi nhiều, nên chụp bổ sung ảnh mới.",
        "5. Nếu nhận diện sai, hãy xóa ảnh kém chất lượng và chụp lại bộ ảnh mới.",
    ]
    if without_images:
        lines.append(f"Hiện còn {len(without_images)} học sinh thiếu ảnh: {student_names(without_images)}.")
    return "\n".join(lines)


def answer_priority_actions(context: AIContext, students: list[Student]) -> str:
    if not students:
        return "Chưa có dữ liệu học sinh để đề xuất việc cần làm."
    absent = [student for student in students if student.attendance == "absent"]
    suspected = [student for student in students if student.attendance == "suspected_2d"]
    without_images = [student for student in students if not image_ready(student)]
    lines = [f"{opener()} ưu tiên cho {scope_label(context, students)}:"]
    lines.append(f"1. Xác minh học sinh vắng: {student_names(absent)}." if absent else "1. Không có học sinh vắng cần xử lý.")
    lines.append(
        f"2. Điểm danh lại trường hợp nghi ảnh 2D: {student_names(suspected)}."
        if suspected
        else "2. Không có trường hợp nghi ảnh 2D."
    )
    lines.append(
        f"3. Bổ sung ảnh nhận diện cho: {student_names(without_images)}."
        if without_images
        else "3. Ảnh nhận diện đã đủ theo dữ liệu hiện tại."
    )
    if context.exam_mode:
        lines.append("Chế độ thi đang bật, AI và vòng quay đang bị khóa theo thiết kế.")
    return "\n".join(lines)


def answer_smart_overview(context: AIContext, students: list[Student]) -> str:
    if not context.students:
        return "Chưa có dữ liệu. Hãy tạo lớp, thêm học sinh và chụp ảnh nhận diện trước."
    counts = attendance_counts(students)
    without_images = [student for student in students if not image_ready(student)]
    role_count = sum(1 for student in students if student.role.strip())
    absent = [student for student in students if student.attendance == "absent"]
    suspected = [student for student in students if student.attendance == "suspected_2d"]
    lines = [
        f"{opener()} phân tích cho {scope_label(context, students)}:",
        f"- Quy mô: {len(students)} học sinh.",
        f"- Điểm danh: {counts.get('present', 0)} có mặt, {counts.get('absent', 0)} vắng, {counts.get('suspected_2d', 0)} nghi ảnh 2D.",
        f"- Ảnh nhận diện: {len(students) - len(without_images)}/{len(students)} học sinh đã có đường dẫn ảnh.",
        f"- Chức vụ: {role_count}/{len(students)} học sinh đã có chức vụ.",
    ]
    if absent or suspected or without_images:
        lines.append("Gợi ý tiếp theo:")
        if absent:
            lines.append(f"- Xác minh học sinh vắng: {student_names(absent)}.")
        if suspected:
            lines.append(f"- Cho điểm danh lại: {student_names(suspected)}.")
        if without_images:
            lines.append(f"- Bổ sung ảnh cho: {student_names(without_images)}.")
    else:
        lines.append("Không có cảnh báo chính trong phạm vi hiện tại.")
    return "\n".join(lines)


def answer_subject_review(context: AIContext) -> str:
    reviews = context.subject_reviews
    scope = context.subject_review_scope.strip()
    if scope == "week":
        scope_label_text = "trong tuần này"
    elif scope == "day":
        scope_label_text = "trong ngày hôm nay"
    else:
        scope_label_text = "hiện tại"
    if not reviews:
        return f"Chưa có nhận xét {scope_label_text}."

    score_values: list[float] = []
    recent_lines: list[str] = []
    for review in reviews:
        raw_score = str(review.get("required_score", "")).strip().replace(",", ".")
        try:
            score_values.append(float(raw_score))
        except ValueError:
            continue

    score_total = sum(score_values)
    review_count = len(score_values)
    average_score = score_total / review_count if review_count else 0.0
    if average_score >= 8.5:
        quality = "Lớp đang được đánh giá rất tốt."
    elif average_score >= 7.0:
        quality = "Lớp đang giữ mức đánh giá khá ổn."
    elif average_score >= 5.0:
        quality = "Lớp ở mức trung bình, còn dư địa để cải thiện."
    else:
        quality = "Lớp cần cải thiện thêm nội dung và nề nếp."

    for review in reviews[:5]:
        score = str(review.get("required_score", "")).strip() or "chưa rõ"
        subject = str(review.get("subject", "")).strip() or "tiết học"
        teacher = str(review.get("teacher", "")).strip() or "GVBM"
        created_at = str(review.get("created_at", "")).strip()
        recent_lines.append(f"- {created_at}: {subject} - {teacher} | điểm {score}")

    return "\n".join(
        [
            f"{opener()} thống kê nhận xét {scope_label_text}:",
            f"- Số nhận xét: {len(reviews)}",
            f"- Tổng điểm: {score_total:.1f}",
            f"- Điểm trung bình: {average_score:.2f}",
            f"- Đánh giá nhanh: {quality}",
            "Nhận xét gần đây:",
            *recent_lines,
        ]
    )


def answer_how_to_add_student() -> str:
    return (
        "Cách thêm học sinh chuẩn:\n"
        "1. Mở tab CÀI ĐẶT và nhập mật khẩu.\n"
        "2. Nhập tên học sinh, lớp; chức vụ có thể để trống.\n"
        "3. Bấm Chụp ảnh học sinh.\n"
        "4. Chụp đủ 5 góc theo hướng dẫn.\n"
        "5. Xác nhận ảnh đã chụp.\n"
        "6. Bấm Lưu học sinh để lưu toàn bộ thông tin và ảnh vào SQLite."
    )


def answer_academic_question(question: str, text: str) -> str | None:
    math_answer = answer_math_expression(question)
    if math_answer:
        return math_answer
    for keyword, answer in ACADEMIC_TOPICS.items():
        if keyword in text:
            return answer
    if has_any(text, ("toan", "vat ly", "hoa hoc", "sinh hoc", "ngu van", "tieng anh", "lich su", "dia ly", "bai tap", "cong thuc")):
        return (
            "Mình có thể hỗ trợ câu hỏi học tập cơ bản. Hãy gửi rõ môn học và nội dung cần hỏi.\n"
            "Ví dụ: 'tính 12*(3+4)', 'định luật Newton', 'công thức mol', hoặc 'dàn ý phân tích nhân vật'."
        )
    return None


def answer_question(question: str, context: AIContext | None = None) -> str:
    text = normalize_text(question)
    if not text:
        return "Hãy nhập câu hỏi, ví dụ: tổng quan lớp, ai vắng, kiểm tra ảnh, hoặc cách thêm học sinh."

    context = context or AIContext(students=[])
    scoped_students = filtered_students(context, text)

    if has_any(text, ("hello", "chao", "xin chao")):
        return (
            "Chào thầy/cô. Tôi là SmartClass AI.\n"
            "Tôi có thể thống kê lớp, tìm học sinh, kiểm tra điểm danh, kiểm tra dữ liệu ảnh, gợi ý việc cần làm, hướng dẫn dùng app và trả lời câu hỏi học tập cơ bản."
        )

    if has_any(text, ("can lam gi", "uu tien", "goi y", "de xuat", "rui ro", "canh bao", "viec tiep theo", "next action", "next actions")):
        return answer_priority_actions(context, scoped_students)

    if has_any(text, ("phan tich", "tong quan thong minh", "bao cao thong minh", "class analysis", "smart overview", "class overview")):
        return answer_smart_overview(context, scoped_students)

    if has_any(
        text,
        (
            "nhan xet",
            "danh gia lop",
            "tong diem lop",
            "tong diem cua lop",
            "diem trung binh",
            "trung binh cong nhan xet",
            "danh gia ngay",
            "danh gia tuan",
        ),
    ):
        return answer_subject_review(context)

    if has_any(text, ("tong quan", "bao cao", "thong ke", "so lop", "classes", "stats", "overview")):
        if has_any(text, ("diem danh", "vang", "co mat", "2d", "attendance", "absent", "present")):
            return answer_attendance_summary(context, scoped_students)
        return answer_class_summary(context)

    if has_any(text, ("diem danh", "co mat", "vang", "absent", "present", "nghi", "2d", "attendance", "suspected", "spoof")):
        if has_any(text, ("ai vang", "hoc sinh vang", "danh sach vang")):
            return answer_student_list([s for s in scoped_students if s.attendance == "absent"], "Danh sách học sinh vắng")
        if has_any(text, ("ai co mat", "hoc sinh co mat")):
            return answer_student_list([s for s in scoped_students if s.attendance == "present"], "Danh sách học sinh có mặt")
        if has_any(text, ("nghi", "2d", "gia mao")):
            return answer_student_list([s for s in scoped_students if s.attendance == "suspected_2d"], "Danh sách nghi ảnh 2D")
        return answer_attendance_summary(context, scoped_students)

    if has_any(text, ("chuc vu", "lop truong", "bi thu", "thu quy", "can bo lop")):
        return answer_roles(scoped_students)

    if has_any(text, ("danh sach hoc sinh", "liet ke hoc sinh", "hoc sinh lop", "co bao nhieu hoc sinh", "so hoc sinh")):
        if has_any(text, ("bao nhieu", "so hoc sinh")):
            return f"{scope_label(context, scoped_students).capitalize()} có {len(scoped_students)} học sinh."
        return answer_student_list(scoped_students)

    if has_any(text, ("nhan dien", "khuon mat", "anh", "du lieu anh", "recognition", "photo", "image", "missing photos", "photo data")):
        if has_any(text, ("kiem tra", "thieu", "chua co", "du lieu", "chat luong", "check", "missing", "quality")):
            return answer_data_quality(context, scoped_students)
        return answer_recognition_advice(scoped_students)

    if has_any(text, ("them hoc sinh", "tao hoc sinh", "chup anh hoc sinh", "them moi hoc sinh")):
        return answer_how_to_add_student()

    found_student = answer_find_student(context, text)
    if found_student and has_any(text, ("tim", "hoc sinh", "lop", "diem danh", "anh", "id", "stt", "la ai")):
        return found_student

    for keyword, steps in FIX_STEPS.items():
        if keyword in text:
            return format_steps(steps)

    for keyword, steps in HELP_TOPICS.items():
        if keyword in text:
            return format_steps(steps)

    if has_any(text, ("che do thi", "thi", "countdown", "dem nguoc")):
        state = "đang bật" if context.exam_mode else "đang tắt"
        return f"Chế độ thi {state}. Thời gian đếm ngược đang đặt {context.countdown_minutes} phút."

    academic_answer = answer_academic_question(question, text)
    if academic_answer:
        return academic_answer

    return (
        "Tôi chưa chắc câu này. Thầy/cô có thể hỏi theo mẫu: tổng quan lớp, phân tích lớp, ai vắng, ai có chức vụ, "
        "tìm học sinh theo tên/ID, kiểm tra dữ liệu ảnh, cách thêm học sinh, camera, vòng quay, chế độ thi, hoặc câu hỏi học tập cơ bản."
    )
