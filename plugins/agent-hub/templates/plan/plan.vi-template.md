# Kế hoạch: {{change}}

Tài liệu này viết cho người duyệt, bằng tiếng Việt. Mỗi task một khối `### <mã> <tiêu đề>`, mã trùng với `tasks.md`. Khối nào cũng kết thúc bằng mục `#### Dữ liệu và màn hình bị ảnh hưởng` ("Không có" khi không có gì).

Bản vẽ: {{diagrams/1-<slug>.html, diagrams/2-<slug>.html … — mỗi bản một phần luồng sau thay đổi, mở bằng trình duyệt; hoặc "không có luồng thay đổi — <lý do>" / "bỏ qua — <lý do>"}}

## Đợt 1 — {{tên đợt}}

### 1.1 {{tiêu đề task}}

#### Việc làm và lý do

{{Việc gì được làm và vì sao cần làm.}}

#### Trước và sau

- Trước: {{hành vi hiện tại, nói bằng lời}}
- Sau: {{hành vi mới, nói bằng lời}}

#### File sẽ sửa

- {{đường dẫn file}}

Covers: {{tên kịch bản, cách nhau dấu phẩy; "none" khi task không có hành vi}}
Test: {{loại test, cách nhau dấu phẩy: unit, integration, contract, e2e, security, script}}

#### Cách kiểm thử

{{Kiểm thử ở tầng nào, chạy lệnh gì, kỳ vọng gì.}}

#### Testcase dự kiến

| Mã | Tiêu đề | Loại | Tầng | Kết quả mong đợi | Yêu cầu |
|---|---|---|---|---|---|
| TC-{{mã task}}-1 | {{tiêu đề case}} | {{happy / edge / error / ...}} | {{unit / integration / ...}} | {{kết quả quan sát được}} | {{R1 hoặc A1, để trống nếu không có}} |

#### Rủi ro

{{Điều có thể hỏng và cách phát hiện.}}

#### Ngoài phạm vi

{{Việc cố ý không làm trong task này.}}

#### Dữ liệu và màn hình bị ảnh hưởng

{{Bảng, cột, file lưu trữ, trường API, màn hình bị đụng tới; "Không có" khi không có gì.}}
