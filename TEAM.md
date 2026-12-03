# Team

LAB 19 · Dataset từ environment của bạn. Nhóm 1–3 người · 105 phút trong buổi · nộp 12:45–13:00.

Hai phần: **environment** (task + verifier) và **dataset** (sinh → chấm → lọc). Nộp ba thứ: code, dataset, README một trang. Cách chấm: [RUBRIC.md](RUBRIC.md).

## Thông tin nhóm

- Tên nhóm (`TenNhom`, không dấu, không khoảng trắng): `HaiNguoi`
- Lớp: `L3A`
- Nơi nộp (repo, notebook hoặc thư mục; hình thức tự do, miễn người khác mở ra và hiểu được): repository GitHub
- Task nhóm chọn: truy vấn SQL cho shop DB nhỏ

## Thành viên

Họ tên đầy đủ và MSSV của mọi thành viên. Nhóm một người chỉ điền dòng 1; nhóm hai người để trống dòng 3.

Vai do nhóm tự chia theo hai phần của lab:

- **Environment:** task, `reset` / action / `step`, chỗ model làm việc.
- **Verifier:** code trả PASS hoặc FAIL kèm lý do, và một ca đã thử lừa verifier (kết quả, và cách vá nếu lách được).
- **Dataset và README:** số lượt sinh, số giữ, vài mẫu bị loại kèm lý do, giới hạn còn thiếu.

| STT | Họ và tên | MSSV | Vai |
| --: | --------- | ---- | --- |
|   1 | Mai Huy Hoạt | 2A202603656 | Environment và verifier |
|   2 | Đỗ Nhật Anh | 2A202603701 | Dataset, chấm lại và README |
|   3 |           |      |     |

## Cá nhân

Mỗi thành viên tự viết một mục bên dưới (chép mẫu, đổi tiêu đề thành họ tên không dấu và MSSV, ví dụ `## NguyenVanAn-20241234`).

## MaiHuyHoat-2A202603656

### Phần việc phụ trách

Phần 1 — environment và verifier, chủ yếu tại `sql_lab/env.py`, `sql_lab/tasks.py`, `sql_lab/fixtures.py` và `scripts/cheat_agent.py`.

### Đóng góp cụ thể

Thiết kế 18 task truy vấn SQL và environment gồm `reset`, `step`, `verify`; xây prompt thống nhất và dữ liệu 3 DB bằng seed cố định.
Verifier kiểm một câu `SELECT`/`WITH`, từ chối ghi dữ liệu và DDL, chặn extension/file I/O, chạy trong giới hạn thời gian/số dòng,
kiểm tính tất định, so tên cột, shape và kết quả trên cả DB visible và heldout.
Thử các ca red-team như SQL độc hại, nhiều câu, hàm nondeterministic, hardcode, truy cập schema và file.
Nếu dùng AI coding assistant trong quá trình cài đặt hoặc chỉnh code, ghi rõ phạm vi hỗ trợ ở mục này và trong README.

### Bằng chứng

File chính: [sql_lab/env.py](sql_lab/env.py), [sql_lab/tasks.py](sql_lab/tasks.py), [sql_lab/fixtures.py](sql_lab/fixtures.py),
[scripts/cheat_agent.py](scripts/cheat_agent.py) và [scripts/redteam.py](scripts/redteam.py).

Chạy lại environment: `python3 -m sql_lab`

Chạy lại red-team: `python3 scripts/redteam.py`

## DoNhatAnh-2A202603701

### Phần việc phụ trách

Phần 2 — sinh, chấm lại, lọc dataset và viết README, chủ yếu tại `scripts/run_rollouts.py`, `scripts/regrade.py`,
`scripts/build_dataset.py`, `runs/` và `dataset/`.

### Đóng góp cụ thể

Chạy model `qwen2.5-coder:1.5b` qua Ollama với `temperature=0.8`, 12 lượt cho mỗi 18 task; tổng cộng 216 lượt.
Dùng `scripts/regrade.py` để chấm lại trajectory không gọi model và kiểm chứng bằng ba DB.
Dựng 35 mẫu SFT đã dedup, 163 cặp DPO cùng task và 158 mẫu bị loại kèm `reason`/`reason_help`/`detail`;
tổng hợp số liệu và pass rate theo task vào [dataset/stats.json](dataset/stats.json) và [runs/report.md](runs/report.md).
Viết và cập nhật README một trang để người khác hiểu cách chạy, số liệu, kết quả red-team và giới hạn còn thiếu.
Nếu dùng AI coding assistant trong quá trình cài đặt hoặc chỉnh code, ghi rõ phạm vi hỗ trợ ở mục này và trong README.

### Bằng chứng

File chính: [scripts/run_rollouts.py](scripts/run_rollouts.py), [scripts/regrade.py](scripts/regrade.py),
[scripts/build_dataset.py](scripts/build_dataset.py), [runs/rollouts.jsonl](runs/rollouts.jsonl),
[runs/report.md](runs/report.md), [dataset/stats.json](dataset/stats.json), [dataset/sft.jsonl](dataset/sft.jsonl),
[dataset/dpo.jsonl](dataset/dpo.jsonl) và [dataset/rejected.jsonl](dataset/rejected.jsonl).

Sinh trajectory: `python3 scripts/run_rollouts.py`

Chấm lại: `python3 scripts/regrade.py`

Dựng dataset và báo cáo: `python3 scripts/build_dataset.py`
