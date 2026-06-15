# SmartClass - Hệ thống quản lý lớp học thông minh

Tác giả: Lê Nắng

SmartClass là ứng dụng desktop hỗ trợ giáo viên quản lý lớp học, điểm danh, nhận diện khuôn mặt bằng camera, chọn ngẫu nhiên học sinh, ghi nhận xét tiết học, bật chế độ thi và hỏi trợ lý AI tiếng Việt. Ứng dụng chạy cục bộ bằng Python/Tkinter và lưu dữ liệu trong `smartclass.db`.

## Chức Năng Chính

- Quản lý lớp, học sinh, STT, vai trò/chức vụ và ảnh nhận diện.
- Đồng bộ danh sách từ file Excel trong `classes/<lop>/<lop>.xlsx`.
- Chụp nhiều ảnh học sinh theo các góc: thẳng, trái, phải, ngẩng, cúi.
- Camera thời gian thực bằng OpenCV, hỗ trợ phát hiện và nhận diện khuôn mặt từ ảnh đã lưu.
- Tab `CAMERA` có bộ lọc lớp trong Dashboard; để trống để xem tất cả lớp.
- Tab `THÔNG TIN LỚP` hiển thị danh sách học sinh và ảnh đại diện nhỏ gọn khi chọn học sinh.
- Tab `NHẬN XÉT TIẾT HỌC` lưu nhận xét buổi học vào SQLite.
- Tab `VÒNG QUAY` chọn ngẫu nhiên học sinh theo lớp đang chọn.
- Tab `CHẾ ĐỘ THI` khóa AI/vòng quay, hiển thị đồng hồ đếm ngược và chuông báo hết giờ.
- Tab `AI` phân tích dữ liệu lớp, điểm danh, ảnh học sinh, gợi ý việc cần làm, tìm học sinh và hướng dẫn thao tác.
- Tab `CÀI ĐẶT` có mật khẩu mặc định `1111` để thêm/sửa/xóa lớp và học sinh.

## AI Cục Bộ

SmartClass AI chạy bằng luật cục bộ, không cần API ngoài cho các câu hỏi quản lý lớp. AI có thể trả lời các nhóm câu hỏi như:

- `phân tích lớp`
- `việc tiếp theo`
- `kiểm tra dữ liệu ảnh`
- `ai vắng`
- `danh sách học sinh`
- `tìm <tên học sinh>`
- `cách thêm học sinh`
- `camera bị lỗi`
- `chế độ thi`

AI cũng có thể xử lý một số câu hỏi học tập cơ bản như tính biểu thức số học, công thức mol, định luật Newton, định lý Pitago, quang hợp, ẩn dụ/nhân hóa. Khi câu hỏi cần thông tin mới như tin tức, thời tiết, giá, lịch thi hoặc có từ khóa online, app sẽ thử tra cứu qua HTTPS.

## Cấu Trúc Dự Án

```text
main.py                       Điểm chạy ứng dụng
smartclass/                   Mã nguồn desktop Tkinter
smartclass/app.py             Giao diện và luồng xử lý chính
smartclass/database.py        Lớp thao tác SQLite
smartclass/ai_rules.py        Luật trả lời AI cục bộ
smartclass.db                 Cơ sở dữ liệu chính
classes/                      Dữ liệu lớp, Excel và ảnh nhận diện
reports/                      Tài liệu, phiếu đăng ký, bản thuyết minh
```

Phần web thử nghiệm đã được gỡ bỏ khỏi dự án. Dự án hiện tập trung vào ứng dụng desktop.

## Cài Đặt

Yêu cầu Python 3.11+ trên Windows.

Cài thư viện:

```powershell
pip install -r requirements.txt
```

Nếu chỉ muốn chạy phần quản lý cơ bản, Tkinter và SQLite đã có sẵn trong Python. `opencv-python`, `Pillow` và `openpyxl` cần cho camera, ảnh và file Excel.

## Chạy Ứng Dụng

```powershell
python main.py
```

Khi mở app:

1. Vào `CÀI ĐẶT`, nhập mật khẩu mặc định `1111`.
2. Thêm hoặc chọn lớp/học sinh.
3. Chụp ảnh nhận diện cho học sinh nếu cần.
4. Vào `CAMERA`, chọn lớp ở Dashboard nếu muốn lọc theo lớp, rồi quét/kết nối camera.
5. Dùng `THÔNG TIN LỚP`, `NHẬN XÉT TIẾT HỌC`, `VÒNG QUAY`, `AI` hoặc `CHẾ ĐỘ THI` theo nhu cầu.

## Dữ Liệu Cần Giữ

Các dữ liệu quan trọng cần sao lưu:

```text
smartclass.db
classes/
reports/
```

Không cần sao lưu các thư mục `__pycache__`, file `.pyc`, log tạm hoặc file khóa Word dạng `~$...`.

## Ghi Chú Vận Hành

- Ảnh học sinh được lưu trong `classes/<lop>/<hoc-sinh>/images/`.
- Khi chọn học sinh trong danh sách, app sẽ hiển thị ảnh đại diện để kiểm tra nhanh.
- Ô chọn lớp trong tab `CAMERA` mặc định để trống, nghĩa là xem tất cả lớp.
- Khi bật `CHẾ ĐỘ THI`, AI và vòng quay sẽ bị khóa để tránh dùng sai trong giờ kiểm tra.
- Dữ liệu ảnh học sinh là dữ liệu cá nhân, chỉ nên sử dụng trong phạm vi lớp/trường và sao lưu ở nơi an toàn.
