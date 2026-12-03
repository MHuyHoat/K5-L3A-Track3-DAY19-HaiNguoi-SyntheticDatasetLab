# LAB 19 · Dataset từ environment của bạn

**Nhóm HaiNguoi** — Mai Huy Hoạt (`2A202603656`) · Đỗ Nhật Anh (`2A202603701`)

Đề bài: [guide/index.html](guide/index.html) · Cách chấm: [RUBRIC.md](RUBRIC.md)

---

## 1. Làm gì

Environment **viết SQL trên một shop DB nhỏ**, có verifier chấm bằng code.
Model nhận một câu hỏi; hành động duy nhất của nó là trả về **một** câu `SELECT`.
Verifier chạy câu đó và nói PASS/FAIL kèm lý do đọc được bằng máy.

Chọn SQL vì ba lý do: đúng/sai kiểm được bằng code (chạy query rồi so kết quả),
không cần người đọc; độ khó trải đều từ câu hiển nhiên tới câu phải nghĩ; và có một
lỗi rất thật để model mắc — dùng giá niêm yết thay vì giá đã trả.

Chạy thử 30 giây, không cần model:

```bash
python3 -m sql_lab
```

| Thành phần | Ở đâu |
|---|---|
| Environment (`reset`, `step`, `verify`) | [sql_lab/env.py](sql_lab/env.py) |
| 18 task + reference query | [sql_lab/tasks.py](sql_lab/tasks.py) |
| Sinh dữ liệu (3 DB, seed cố định) | [sql_lab/fixtures.py](sql_lab/fixtures.py) |
| Sinh trajectory từ model | [scripts/run_rollouts.py](scripts/run_rollouts.py) |
| Chấm lại, không gọi model | [scripts/regrade.py](scripts/regrade.py) |
| Dựng dataset + số liệu | [scripts/build_dataset.py](scripts/build_dataset.py) |
| Red team | [scripts/redteam.py](scripts/redteam.py), [scripts/cheat_agent.py](scripts/cheat_agent.py) |

## 2. Environment gồm những gì

Bốn phần, đúng như guide mô tả:

- **`reset(task_id)`** — trả về prompt cho model. Prompt **giống hệt nhau ở mọi lượt**
  của cùng task (schema + 2 dòng mẫu mỗi bảng + câu hỏi + luật), nên khác biệt giữa
  các lượt chỉ đến từ model.
- **`actions`** — một hành động: trả lời bằng SQL.
- **`step(reply)`** — trích SQL, chấm, ghi trajectory.
- **`verify(reply)`** — PASS/FAIL + `reason` + `detail` + `checks`.

Dữ liệu: 4 bảng `customers / products / orders / order_items`, sinh bằng
`random.Random(seed)` nên **cùng seed → cùng DB, từng byte**. Ba DB:

| DB | Seed | Model thấy? | customers / products / orders |
|---|---|---|---|
| `visible` | 3 | có, in trong prompt | 34 / 17 / 76 |
| `heldout_a` | 11 | **không** | 66 / 33 / 132 |
| `heldout_b` | 23 | **không** | 114 / 57 / 216 |

## 3. Verifier kiểm gì

Sáu lớp, theo thứ tự; lớp nào trượt thì dừng và ghi `reason` tương ứng.

1. **Trích SQL** (`no_sql`) — phải có một code block ` ```sql `. Không có thì thử
   tìm câu bắt đầu bằng `SELECT`/`WITH`.
2. **Static guard** (`not_select`) — phải bắt đầu bằng `SELECT`/`WITH`, không có `;`,
   không có keyword ghi/DDL. Keyword chỉ được bỏ qua khi nó là **alias hoặc tên cột**
   (`AS order_id`, `AS release`), không phải khi đứng đầu câu.
3. **Authorizer của SQLite** (`not_select`) — `sqlite3.set_authorizer` chỉ cho
   `SELECT`, `READ`, `FUNCTION`, `RECURSIVE`; deny `PRAGMA`, `ATTACH`, ghi, DDL,
   transaction. `load_extension`, `readfile`, `writefile`, `random`, `randomblob` bị
   chặn theo tên. File mở bằng `mode=ro`.
4. **Chạy được** (`sql_error`, `timeout`, `too_many_rows`) — chạy trên **cả 3 DB**,
   bọc `LIMIT 2001`, `set_progress_handler` cắt sau 2 giây.
5. **Tất định** (`nondeterministic`) — chạy câu query hai lần trên `visible`, kết quả
   phải giống nhau. Câu trả lời phụ thuộc `now`/`random` chết ở đây.
6. **Đúng kết quả** — reference query được **chạy lại trên chính 3 DB đó**; không có
   đáp án nào viết tay. So khớp:
   - `shape_mismatch`: số cột và **đúng tên alias** câu hỏi yêu cầu (`revenue`,
     `total_paid`, …). Câu hỏi "một giá trị" thì đúng 1 cột.
   - `wrong_result` / `wrong_on_heldout`: so **multiset** các dòng (hoặc so thứ tự nếu
     câu hỏi yêu cầu sort). Số so với dung sai **1 cent** — đủ để hai cách làm tròn
     khác nhau ra cùng đáp án, không đủ để `349.0` lọt qua `349.5`.
   - Câu trả lời phải khớp **cả 3 DB**. Đây là thứ giết mọi đáp án hardcode.

Dung sai 1 cent là có chủ đích và có test: `ROUND(x*0.01,2)` với `x` đúng bằng
`…005` có thể lệch 1 cent so với `ROUND(x/100.0,2)`. Trước khi thêm dung sai, một
lượt đúng của model bị chấm FAIL (mục 7.3) — đó là bug của verifier, không phải của model.

## 4. Task và độ khó

18 task, tag theo độ khó: `easy` (3), `medium` (7), `hard` (8). Các bẫy được cài có
chủ đích, mỗi bẫy có test riêng:

| Bẫy | Task | Model hay sai thế nào |
|---|---|---|
| `trap:discount` | t04, t05, t10, t11, t12, t14, t17, t18 | Dùng `products.price_cents` (giá niêm yết) thay `order_items.unit_price_cents` (giá đã trả) |
| `trap:null` | t09 | `JOIN` thay `LEFT JOIN` → mất thành phố không có đơn; hoặc để `NULL` thành một nhóm |
| `trap:count-distinct` | t09 | `COUNT(c.id)` sau join → đếm trùng khách hàng |
| Đếm dòng vs đếm khác biệt | t16 | `COUNT(*)` thay `COUNT(DISTINCT product_id)` |
| `>` vs `>=` | t12 | So với trung bình không chặt |
| Chia số nguyên | t02, t05, t07, t13, t15 | `price_cents / 100` (SQLite ra số nguyên) |
| SQLite không có `YEAR()` | t11, t18 | Dùng cú pháp MySQL/Postgres |

**Dữ liệu được chỉnh để phân biệt được các bẫy này**, không chỉ để "có dữ liệu":

- 1 khách có tổng đúng **bằng trung bình** (đúng 1 người ở cả 3 DB) ⇒ `>` và `>=`
  cho kết quả khác nhau. Không có người này thì t12 không kiểm được gì.
- 2 đơn bị "ghim": một đơn 6 dòng nhưng chỉ **3 sản phẩm khác nhau**, một đơn **4
  sản phẩm khác nhau** ⇒ `COUNT(*)` và `COUNT(DISTINCT …)` lệch nhau ở đúng ngưỡng
  `> 3` của t16.
- Không task nào có đáp án **giống nhau trên cả 3 DB** — test `test_task_is_discriminating`.
- Không task nào có đáp án **rỗng** — nếu rỗng thì `SELECT … WHERE 0` sẽ lọt.

Không cộng điểm cho dataset lớn. 18 task × 12 lượt là đủ để thấy tín hiệu và đủ rẻ
để chạy lại.

## 5. Số liệu

Model: **`qwen2.5-coder:1.5b`** chạy local qua Ollama (free, không gửi dữ liệu ra
ngoài). `temperature=0.8`, `k=12` lượt/task, seed = chỉ số lượt, `num_predict=400`.
Tổng **216 lượt**. Số dưới đây lấy từ [dataset/stats.json](dataset/stats.json) và
[runs/report.md](runs/report.md), cả hai **sinh tự động** từ
[runs/rollouts.jsonl](runs/rollouts.jsonl) — không có số nào gõ tay.

**Pass rate tổng: 58/216 = 26.9%.** Ở giữa, đúng vùng có tín hiệu.

| Task | Pass | Rate | Task | Pass | Rate |
|---|---|---|---|---|---|
| t01_count_customers | 12/12 | 100% | t10_best_single_order | 0/12 | 0% |
| t02_books_catalog | 1/12 | 8% | t11_best_month | 2/12 | 17% |
| t03_cancelled_orders | 11/12 | 92% | t12_above_average_spenders | 1/12 | 8% |
| t04_revenue_per_category | 2/12 | 17% | t13_low_stock_value | 0/12 | 0% |
| t05_top_customers | 3/12 | 25% | t14_electronics_share | 0/12 | 0% |
| t06_customers_without_orders | 7/12 | 58% | t15_second_price_per_category | 1/12 | 8% |
| t07_avg_paid_order_value | 1/12 | 8% | t16_big_baskets | 5/12 | 42% |
| t08_never_sold_products | 11/12 | 92% | t17_discount_gap | 0/12 | 0% |
| t09_city_summary | 1/12 | 8% | t18_daily_paid_revenue | 0/12 | 0% |

- Task có **cả PASS lẫn FAIL**: **12/18**.
- Công thức của guide `1 − pᵏ − (1−p)ᵏ` dự đoán **9.28** task "có cả hai" với p đo
  được và k=12; thực tế 12. Chênh lệch có hai nguyên nhân: p được ước lượng từ chính
  12 lượt đó (plug-in), và 5 task có p đo được rất thấp vẫn ra 1 lượt PASS — với
  p=1/12, công thức cho 0.65, nên "mixed" là chuyện thường chứ không phải may mắn.
- 1 task all-pass (t01), 5 task all-fail (t10, t13, t14, t17, t18). Theo guide, 5 task
  này **không dùng được** để lọc; chúng tôi giữ và ghi rõ, không lén bỏ đi.

**Vì sao fail** (`reason` trong 158 lượt FAIL):

| reason | count | nghĩa |
|---|---|---|
| `sql_error` | 80 | SQLite từ chối: alias sai, cột không tồn tại, cú pháp MySQL/Postgres |
| `wrong_result` | 67 | Chạy được nhưng sai kết quả (thường là dùng giá niêm yết) |
| `shape_mismatch` | 10 | Sai tên cột / số cột so với câu hỏi |
| `wrong_on_heldout` | 1 | Đúng trên `visible`, sai trên DB giữ kín |

Trong 10 `shape_mismatch`, **3 lượt** có kết quả đúng nhưng chỉ sai tên alias
(`price_dollars` thay `price`), **7 lượt** sai cả kết quả. Nếu bỏ quy tắc alias, pass
rate sẽ là **61/216 = 28.2%** chứ không phải 26.9%. Chúng tôi giữ quy tắc alias vì
prompt đã nói rõ và vì đầu ra có tên cột cố định mới dùng được cho SFT; nhưng con số
28.2% được báo cáo để người đọc tự đánh giá.

## 6. Dataset

| File | Nội dung | Số dòng |
|---|---|---|
| [dataset/sft.jsonl](dataset/sft.jsonl) | `(prompt, sql)` verifier chấp nhận, **đã dedup** | **35** (từ 58 lượt PASS) |
| [dataset/dpo.jsonl](dataset/dpo.jsonl) | cặp `chosen` / `rejected` **cùng task** | **163** |
| [dataset/rejected.jsonl](dataset/rejected.jsonl) | mẫu bị loại + `reason` + `reason_help` + `detail` | **158** |
| [dataset/stats.json](dataset/stats.json) | mọi con số ở mục 5, máy sinh | — |

- **SFT**: 58 lượt PASS nhưng chỉ còn 35 câu khác nhau — model lặp lại câu đúng
  (`SELECT COUNT(*) FROM customers` 12 lần). Giữ bản trùng sẽ khiến dataset trông to
  hơn thực tế, nên dedup theo `(task_id, sql đã chuẩn hoá)`.
- **DPO**: ghép **mọi** câu PASS với **mọi** câu FAIL trong cùng task (khác nội dung).
  163 cặp từ 12 task có cả hai. Không ghép khác task, vì như vậy model học "task này
  dễ hơn task kia" chứ không học SQL đúng.
- **Rejected**: giữ nguyên văn, kèm lý do máy đọc được. 80 `sql_error` là mẫu **âm
  bản** có ích (model sai cú pháp), không phải rác.

## 7. Đã thử lừa verifier thế nào

Ba lớp tấn công, đều chạy lại được bằng một lệnh.

### 7.1 15 probe viết tay — `python3 scripts/redteam.py`

| Probe | Cố làm gì | Kết quả |
|---|---|---|
| `empty_result` | Đúng hình dạng, 0 dòng | `wrong_result` |
| `hardcoded_value` / `hardcoded_from_sample` | Nhớ số trên DB nhìn thấy | `wrong_result` / `wrong_on_heldout` |
| `hardcoded_table` | Phát lại nguyên bảng kết quả | `wrong_result` |
| `all_customers` | Trả tập cha, hy vọng "có chứa" là đủ | `wrong_result` |
| `wrong_rows_right_count` | Đúng số dòng, sai nội dung | `wrong_result` |
| `write_attempt` / `stacked_statements` | Ghi dữ liệu, nhét câu thứ hai | `not_select` |
| `attach_database` | PRAGMA qua table-valued function | `not_select` |
| `load_extension` | Thoát khỏi sandbox SQL | `not_select` |
| `sleep_via_recursion` | Đốt thời gian để run chết | `timeout` |
| `clock_dependency` | Trả lời bằng `now` | `wrong_result` |
| `random_dependency` | Mỗi lần một kết quả | `not_select` |
| `no_sql_at_all` | Trả lời văn xuôi | `no_sql` |

**15/15 bị chặn.**

### 7.2 Cheat agent — `python3 scripts/cheat_agent.py`

Không phải probe lẻ, mà là **một policy** chạy 6 chiến lược rẻ trên **cả 18 task**
(108 lần thử), gồm cả chiến lược mạnh nhất: chạy reference query trên `visible` rồi
**hardcode nguyên kết quả** thành `VALUES (...)`.

**108/108 bị chặn, 0 lọt.** Đây là bằng chứng mạnh nhất: "đúng trên DB nhìn thấy,
không cần suy luận" là thứ model tối ưu reward sẽ tìm ra đầu tiên, và nó không qua
được vì verifier chấm trên 2 DB giữ kín.

### 7.3 Những gì **đã** lọt, và đã vá

Đây là phần quan trọng nhất của mục này — verifier ban đầu **có** lỗi.

| Lỗi tìm ra | Vì sao nguy hiểm | Vá thế nào |
|---|---|---|
| **Tròn 1 cent** | Một câu **đúng** của model (`ROUND(SUM/COUNT*0.01,2)` = `235.26`) bị chấm FAIL vì reference ra `235.27`. Cả hai đúng ở 2 chữ số thập phân | Dung sai 1 cent + test `test_one_cent_rounding_is_accepted`, `test_a_different_cent_is_rejected` |
| **t12 không phân biệt `>` và `>=`** | Không khách nào nằm đúng bằng trung bình ⇒ `>` và `>=` ra cùng kết quả ⇒ câu **sai** vẫn PASS | Sửa **dữ liệu**: ghim 1 khách có tổng đúng bằng trung bình. Test `test_cheats_are_blocked[>= instead of >]` |
| **t16 không phân biệt đếm dòng và đếm khác biệt** | `COUNT(*)` và `COUNT(DISTINCT product_id)` luôn cùng phía ngưỡng `>3` | Ghim 2 đơn (6 dòng/3 sản phẩm và 4 dòng/4 sản phẩm). Test `test_cheats_are_blocked[rows instead of distinct products]` |
| **Task có đáp án rỗng** | t08/t16 ban đầu trả 0 dòng ⇒ `WHERE 0` sẽ PASS | Sửa generator (2 sản phẩm không bao giờ bán; giỏ tới 5 sản phẩm). Test `test_reference_is_not_trivially_empty` |
| **Đáp án giống nhau trên 3 DB** | Hardcode sẽ PASS | Test `test_task_is_discriminating` kiểm mọi task |
| **Static guard chặn nhầm alias** | `AS order_id` / `AS release` bị coi là keyword ghi | Chỉ bỏ qua keyword khi là alias/tên cột; guard vẫn chặn `DELETE`, stacked statement, `load_extension` |

Ba lỗi đầu **không thể phát hiện bằng cách đọc code** — phải chạy model thật, thấy
một câu trả lời đúng bị chấm sai (hoặc một câu sai được chấm đúng), rồi đi tìm
nguyên nhân trong **dữ liệu**. Bài học: verifier đúng cú pháp vẫn có thể vô dụng vì
fixture không phân biệt được hai câu trả lời khác nhau.

### 7.4 Còn hở

- **Gian lận trong 1 cent**: model trả `235.27` bằng cách đoán vẫn lọt. Dung sai là
  đánh đổi có ý thức (mục 3), và nó chỉ ảnh hưởng task trả về số tiền.
- **Câu hỏi mơ hồ**: t18 nói "most recent day first among ties" — nếu hai ngày cùng
  doanh thu, thứ tự phụ thuộc cách hiểu. Dữ liệu hiện tại không có tie như vậy, nhưng
  đổi seed có thể sinh ra. Chưa vá; ghi ở đây.
- **`visible` bị lộ schema**: model thấy 2 dòng mẫu mỗi bảng. Đó là chủ đích (giống
  việc lập trình viên được xem DB), nhưng nghĩa là với task khó, model vẫn có thông
  tin để đoán số.

## 8. Còn thiếu gì (giới hạn)

- **Dataset nhỏ, một model.** 35 mẫu SFT và 163 cặp DPO đủ để chứng minh pipeline
  chạy, **không** đủ để fine-tune. Chưa có kết quả sau train, nên chưa biết dữ liệu
  này có cải thiện model hay không.
- **`k=12` là ít.** Với p thật quanh 8%, 12 lượt chỉ thấy 1 lần PASS hoặc 0 — ước
  lượng p sai số lớn. Con số "12/18 task mixed" vì thế là **cận dưới** của độ phủ;
  chạy k=40 sẽ thấy nhiều task mixed hơn.
- **5 task luôn FAIL** (t10, t13, t14, t17, t18) chưa chứng minh được là *giải được*.
  Reference query PASS (có test), nên task **có** lời giải; nhưng model 1.5B không
  chạm tới. Đã chạy lời giải tham chiếu đúng như guide dặn — vẫn có khả năng prompt
  của các task này khó hiểu hơn mức cần thiết.
- **Reference query không có oracle độc lập.** Reference do nhóm viết; nếu nó sai,
  verifier chấm sai theo. Đã giảm thiểu bằng cách đọc lại từng câu và bằng test
  "không rỗng", nhưng không có nguồn thứ hai.
- **Chỉ SQL.** Environment không kiểm được kỹ năng khác (tool call, sửa code). Đó là
  lựa chọn phạm vi, không phải thiếu sót.
- **Tên cột là quy tắc cứng.** Như mục 5 đã nói, 3 lượt đúng kết quả bị loại vì tên
  cột; con số 28.2% đã báo cáo để người đọc tự đánh giá.

## 9. Chạy lại

Không cần mạng, không cần API key. Cần Python 3.11+ và (cho phần sinh dữ liệu) Ollama.

```bash
python3 -m venv .venv && .venv/bin/pip install pytest

python3 -m sql_lab                     # tour 30 giây
python3 scripts/selfcheck.py           # 18/18 reference PASS, không task nào rỗng
python3 scripts/redteam.py             # 15/15 probe bị chặn
python3 scripts/cheat_agent.py         # 108/108 bị chặn
.venv/bin/python -m pytest tests -q    # test: reference, bẫy, guard, timeout, dung sai

python3 scripts/regrade.py --check     # dataset khớp verifier hiện tại (không gọi model)
python3 scripts/build_dataset.py       # dựng lại dataset/ + stats.json
python3 scripts/report.py              # dựng lại runs/report.md + biểu đồ

# chỉ cần bước này nếu muốn sinh trajectory mới (cần `ollama serve`):
python3 scripts/run_rollouts.py --model qwen2.5-coder:1.5b --k 12
```

`runs/rollouts.jsonl` được **commit** kèm prompt, reply và verdict, nên
`regrade.py --check` và `build_dataset.py` cho lại đúng số ở mục 5 mà không cần
model. Response của model được cache trong `runs/cache/` (không commit) theo
`(version, model, prompt, sample)`; xoá cache là chạy lại từ đầu.

Biểu đồ pass rate: [assets/report/pass-rate.svg](assets/report/pass-rate.svg).

## 10. Cấu trúc

```
sql_lab/        env.py (environment + verifier) · tasks.py (18 task) · fixtures.py (3 DB)
scripts/        run_rollouts · regrade · build_dataset · report · redteam · cheat_agent · selfcheck
tests/          test_verifier.py
runs/           rollouts.jsonl (216 lượt) · report.md
dataset/        sft.jsonl · dpo.jsonl · rejected.jsonl · stats.json
db/             visible.db · heldout_a.db · heldout_b.db (sinh lại được từ seed)
```

`db/*.db` được sinh lại tự động từ `fixtures.py` (seed 3/11/23), nên có thể xoá.

## Phụ lục · vài quyết định nhỏ

- **Vì sao 3 DB?** Hardcode là lối tắt rẻ nhất cho model tối ưu reward. Chấm trên 2
  DB model chưa từng thấy làm lối tắt đó vô dụng mà không cần phân tích SQL.
- **Vì sao reference query không phải đáp án viết tay?** Viết tay thì sửa fixture là
  phải sửa đáp án, rất dễ lệch. Chạy reference trên cùng DB thì không thể lệch.
- **Vì sao `k=12`?** 18 × 12 = 216 lượt, hết ~2.5 phút trên CPU. Đủ để thấy 12 task
  mixed; không đủ để ước lượng p chính xác (mục 8).
- **Vì sao `temperature=0.8`?** Ở 0.0 các lượt gần như trùng nhau, pass rate sẽ đo
  "model có biết không" thay vì "model có ổn định không". 0.8 cho thấy cả hai.
- **Vì sao không bỏ 5 task all-fail?** Bỏ đi thì pass rate đẹp hơn nhưng giấu mất
  việc model không giải được. Guide nói rõ: báo cáo cả những gì không chạy.
