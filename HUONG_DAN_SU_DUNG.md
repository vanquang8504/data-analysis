# Hướng dẫn sử dụng dự án trajectory-test

Dự án đọc các bài du ký tiếng Trung trên Mafengwo về Việt Nam và trích ra **lộ trình** của tác giả bằng mô hình AI, ví dụ:

```
Hạ Môn - Hà Nội - Đà Nẵng - TP. Hồ Chí Minh - Hạ Môn
```

Toàn bộ dự án chỉ có **một API: `POST /runs`**. API này chạy mọi bài `.txt` trong thư mục bạn chỉ định, rồi ghi kết quả ra file Excel.

---

## Mục lục

1. [Quy trình xử lý](#1-quy-trình-xử-lý)
2. [Cần chuẩn bị gì](#2-cần-chuẩn-bị-gì)
3. [Tải dự án về (clone)](#3-tải-dự-án-về-clone)
4. [Cài môi trường Python](#4-cài-môi-trường-python)
5. [Điền API key](#5-điền-api-key)
6. [Bật server](#6-bật-server)
7. [Chạy trích lộ trình trên Swagger](#7-chạy-trích-lộ-trình-trên-swagger)
8. [Body mẫu](#8-body-mẫu)
9. [Xem tiến độ và kết quả](#9-xem-tiến-độ-và-kết-quả)
10. [Chuẩn bị dữ liệu mới (ví dụ 10.000 bài)](#10-chuẩn-bị-dữ-liệu-mới-ví-dụ-10000-bài)
11. [Các file danh sách có thể chỉnh](#11-các-file-danh-sách-có-thể-chỉnh)
12. [Tham số cấu hình](#12-tham-số-cấu-hình)
13. [Chi phí](#13-chi-phí)
14. [Lỗi thường gặp](#14-lỗi-thường-gặp)
15. [Bảo mật API key](#15-bảo-mật-api-key)
16. [Cấu trúc thư mục](#16-cấu-trúc-thư-mục)

---

## 1. Quy trình xử lý

```
Dữ liệu thô (thư mục các bài .txt)
   │
   ▼
Làm sạch nội dung (bỏ menu, chân trang, khung bình luận; đếm chữ Hán; đánh dấu bài bị cắt cụt)
   │
   ├── Bài không có chữ (< 50 chữ Hán) hoặc không có tên địa danh nào ──► LOẠI (không gọi AI, không tốn tiền)
   ▼
Gán địa danh ứng viên ⟦C1⟧, ⟦C2⟧, ⟦C3⟧ …
   - dựa vào danh sách địa danh Trung → Việt (data/gazetteer.json) và công cụ tách từ jieba
   - bỏ các từ trong danh sách chặn (data/ner_stoplist.json)
   │
   ▼
Gọi AI MỘT lần cho cả bài (prompt + khuôn JSON)
   ├── Không có chuyến đi ──► LOẠI (kèm lý do)
   ▼
Có chuyến đi: AI gán nhãn từng ứng viên, thêm địa danh còn thiếu (N1, N2…), xếp lộ trình kèm câu trích
   │
   ▼
Kiểm tra bằng code
   - chống bịa: câu trích phải có thật trong bài, không thì bỏ điểm đó
   - gộp địa danh về thành phố: sân bay, điểm tham quan (data/place_types.json), địa chỉ cửa khẩu
   - bỏ điểm trùng liền nhau, thêm nơi xuất phát nếu bài có kể mà AI bỏ sót
   │
   ▼
LỘ TRÌNH ──► outputs/runs/<tên lần chạy>/ket_qua.xlsx
```

**Ví dụ về ứng viên.** Nếu "胡志明" xuất hiện ở các vị trí 1, 3 và 25 trong số các địa danh của bài, thì TP. Hồ Chí Minh có các mã C1, C3, C25. Hà Nội có các mã C2, C7… tương tự. Nhờ mã này, AI chỉ cần trả lời "C3 là điểm đã đi, C25 chỉ nhắc qua", còn code kiểm tra được AI có trích đúng chỗ trong bài hay không.

---

## 2. Cần chuẩn bị gì

| Thứ cần có | Ghi chú |
|---|---|
| **Python 3.10 trở lên** | Tải ở python.org. Khi cài trên Windows, nhớ tích **"Add python.exe to PATH"**. |
| **Git** | Để clone dự án. Tải ở git-scm.com. Nếu nhận dự án dạng file .zip thì không cần Git. |
| **API key OpenAI** | Dùng cho mô hình mặc định `gpt-luna`. Tạo ở OpenAI Console (platform.openai.com). |
| Kết nối Internet | Để cài thư viện và gọi API. |

Kiểm tra Python đã cài đúng chưa: mở PowerShell (Windows) hoặc Terminal (macOS/Linux) rồi gõ:

```bash
python --version
```

Phải ra `Python 3.10` trở lên.

---

## 3. Tải dự án về (clone)

### Cách 1: clone bằng Git

```bash
git clone <URL-của-repo>
cd trajectory-test
```

Thay `<URL-của-repo>` bằng đường dẫn repo GitHub của nhóm, ví dụ `https://github.com/ten-nhom/trajectory-test.git`.

Repo để **riêng tư (private)** thì Git sẽ hỏi đăng nhập. Mật khẩu ở bước này là **Personal Access Token** của GitHub, không phải mật khẩu tài khoản.

### Cách 2: từ file zip

Giải nén `trajectory-test.zip` vào một thư mục, ví dụ `D:\trajectory-test`, rồi mở PowerShell trong thư mục đó.

### Cập nhật bản mới

- Clone bằng Git: `git pull`.
- Dùng file zip: chép đè thư mục `app/` và `data/` từ bản zip mới. Không chép đè file `.env` và thư mục `outputs/runs/`.

---

## 4. Cài môi trường Python

Chỉ làm **một lần** sau khi clone. Mọi lệnh chạy trong thư mục dự án.

### Windows (PowerShell)

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Nếu báo lỗi *"running scripts is disabled on this system"*, chạy lệnh dưới rồi kích hoạt lại:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.venv\Scripts\Activate.ps1
```

Không muốn kích hoạt thì gọi thẳng Python trong `.venv`:

```powershell
.venv\Scripts\pip.exe install -r requirements.txt
```

### macOS / Linux

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Kích hoạt thành công thì đầu dòng lệnh có chữ `(.venv)`. Lần sau mở cửa sổ mới, chỉ cần chạy lại lệnh kích hoạt, không phải cài lại thư viện.

> Thư viện `opencc-python-reimplemented` giúp so câu trích khi bài viết chữ phồn thể. Nó đã có trong `requirements.txt`. Nếu lỡ thiếu, cài riêng bằng `pip install opencc-python-reimplemented`.

---

## 5. Điền API key

1. Sao chép file mẫu:

   ```powershell
   copy .env.example .env        # Windows
   cp .env.example .env          # macOS / Linux
   ```

2. Mở `.env` bằng Notepad hoặc VS Code, điền key OpenAI:

   ```
   OPENAI_API_KEY=sk-...
   ```

   Các dòng key khác (Anthropic, Gemini…) để trống cũng được. Mô hình nào không có key sẽ không dùng được.

3. Lưu file. **Mỗi lần sửa `.env` phải tắt rồi bật lại server.**

---

## 6. Bật server

Trong thư mục dự án, khi `.venv` đang kích hoạt:

```bash
uvicorn app.main:app --reload
```

Thấy dòng `Uvicorn running on http://127.0.0.1:8000` là xong. Mở trình duyệt vào:

```
http://127.0.0.1:8000/docs
```

Đây là trang **Swagger**. Trang này chỉ có một API là **POST /runs**.

- Tắt server: bấm `Ctrl + C` trong cửa sổ đang chạy.
- **Đừng đóng cửa sổ này khi đang chạy.** Tiến độ hiện ở đây, và đóng cửa sổ là dừng lần chạy.

---

## 7. Chạy trích lộ trình trên Swagger

1. Ở trang Swagger, bấm **POST /runs**, rồi bấm **Try it out**.
2. Xóa nội dung mẫu trong ô **Request body**, dán một body ở [mục 8](#8-body-mẫu).
3. Bấm **Execute**.
4. Swagger trả về ngay, ví dụ:

   ```json
   {
     "job_id": "a1b2c3d4",
     "ten": "chay_230_bai",
     "so_bai": 230,
     "trang_thai": "running",
     "ket_qua": "outputs/runs/chay_230_bai/ket_qua.xlsx (có khi chạy xong)"
   }
   ```

   Lần chạy tiếp tục ở nền. Xem tiến độ ở cửa sổ server ([mục 9](#9-xem-tiến-độ-và-kết-quả)).

### Các trường của body

| Trường | Bắt buộc | Mặc định | Ý nghĩa |
|---|---|---|---|
| `name` | **Có** | | Tên lần chạy. Kết quả nằm ở `outputs/runs/<name>/`. Chỉ dùng chữ không dấu, số, `_` và `-`. |
| `data_path` | Không | `data/data-test` | Thư mục chứa các bài `.txt` (chạy **hết** các bài trong đó), hoặc đường dẫn **một** file `.txt`. Tính từ thư mục dự án; ghi đường dẫn đầy đủ cũng được. |
| `model` | Không | `gpt-luna` | Mô hình AI. `fake` là chạy thử, không gọi API, không tốn tiền. |
| `workers` | Không | `15` | Số bài gọi AI cùng lúc, từ 1 đến 32. Bị lỗi 429 nhiều thì giảm xuống. |
| `force` | Không | `false` | `false`: chỉ chạy bài chưa có kết quả hoặc bị lỗi. `true`: chạy lại tất cả. |

---

## 8. Body mẫu

### a) Chạy cả 230 bài có sẵn

```json
{
  "name": "chay_230_bai",
  "data_path": "data/data-test",
  "model": "gpt-luna",
  "workers": 15,
  "force": false
}
```

### b) Chạy thử miễn phí (kiểm tra cài đặt, không tốn tiền)

```json
{
  "name": "thu_mien_phi",
  "model": "fake",
  "workers": 4
}
```

### c) Chạy một thư mục dữ liệu mới, ví dụ 10.000 bài

```json
{
  "name": "corpus_10000",
  "data_path": "data/corpus_10000",
  "model": "gpt-luna",
  "workers": 15
}
```

Thư mục nằm ngoài dự án thì ghi đường dẫn đầy đủ. Trên Windows, dùng `/` hoặc `\\` trong JSON:

```json
{ "name": "corpus_10000", "data_path": "D:/du_lieu/corpus_10000" }
```

### d) Chạy một bài lẻ

```json
{
  "name": "thu_1_bai",
  "data_path": "data/data-test/24903294.txt",
  "model": "gpt-luna"
}
```

### e) Chạy tiếp sau khi bị ngắt hoặc có bài lỗi

Gửi lại **đúng body cũ**, giữ nguyên `name` và để `"force": false`. Chỉ những bài chưa có kết quả hoặc bị lỗi được chạy lại. Bài đã xong không tốn tiền thêm.

### f) Chạy lại toàn bộ (ví dụ sau khi sửa prompt)

Tốt nhất là đặt **tên mới** để giữ kết quả cũ mà so sánh:

```json
{ "name": "chay_230_bai_lan2", "data_path": "data/data-test" }
```

Muốn ghi đè lên lần chạy cũ thì giữ tên cũ và thêm `"force": true`.

---

## 9. Xem tiến độ và kết quả

### Trong lúc chạy

Cửa sổ server in một dòng cho mỗi bài:

```
  [chay_230_bai] 12/230 24903294: Hạ Môn - Hà Nội - Đà Nẵng - TP. Hồ Chí Minh - Hạ Môn  (gọi 1)
```

Ý nghĩa: đã xong 12 trên 230 bài; bài 24903294 có lộ trình như trên; tốn 1 lần gọi AI. Dòng có chữ `LỖI` là bài đó bị lỗi.

Có thể xem tiến độ trên trình duyệt bằng `job_id` mà Swagger trả về:

```
http://127.0.0.1:8000/v2/jobs/<job_id>
```

`"status": "done"` là đã chạy xong.

### Sau khi chạy xong

Mọi thứ nằm trong `outputs/runs/<name>/`:

| File | Nội dung |
|---|---|
| **`ket_qua.xlsx`** | **File chính.** Mỗi dòng một bài, gồm: mã bài, có lộ trình không, lộ trình, cảnh báo, lỗi, chi phí. Bài nào có trong file Excel gốc (`data/Phieu_trich_230_bai.xlsx`) thì có thêm *Lộ trình Excel*, *F1 so với Excel*, *Trùng hoàn toàn*, và một sheet **"F1 so với Excel"** ghi số tổng. |
| `posts/<mã bài>.json` | Chi tiết từng bài: nhãn từng địa danh, câu trích dẫn chứng, token, chi phí, số lần gọi AI. |
| `manifest.json` | Cấu hình của lần chạy: mô hình, mã prompt, tham số, thời điểm. Dùng để ghi vào báo cáo. |

### Các cảnh báo hay gặp trong cột "Cảnh báo"

| Cảnh báo | Ý nghĩa |
|---|---|
| `thieu_noi_dung` | Bài bị cắt cụt lúc thu thập (số chữ thực tế ít hơn nhiều so với con số trang ghi). Lộ trình có thể thiếu. |
| `khong_co_chu` | Bài gần như không có chữ, đã loại, không gọi AI. |
| `khong_co_dia_danh` | Bài không có tên địa danh nào, đã loại, không gọi AI. |
| `them_noi_xuat_phat` | Code tự thêm nơi xuất phát mà bài có kể (ví dụ "厦门飞河内") nhưng AI bỏ sót. |

---

## 10. Chuẩn bị dữ liệu mới (ví dụ 10.000 bài)

1. Tạo một thư mục, ví dụ `data/corpus_10000/`.
2. Mỗi bài là **một file `.txt`**, mã hóa **UTF-8**, đặt tên theo mã bài: `<mã bài>.txt`, ví dụ `24903294.txt`. Tên file chính là mã bài trong kết quả.
3. Nội dung là văn bản cào từ trang Mafengwo, cùng dạng với các file trong `data/data-test/`. Nên có dòng `post_id: https://www.mafengwo.cn/i/<mã>.html` ở đầu. Phần menu, chân trang và bình luận được code tự làm sạch.
4. Chạy với body mẫu (c) ở [mục 8](#8-body-mẫu).

Nên chạy thử **20–50 bài** trước (chép vào một thư mục nhỏ) để kiểm tra định dạng và chi phí, rồi mới chạy cả bộ.

---

## 11. Các file danh sách có thể chỉnh

Các file này nằm trong `data/`. Sửa xong phải **tắt rồi bật lại server**. Mọi chỉnh sửa phải là quy tắc chung cho mọi bài, **không sửa để khớp riêng một bài**.

### `gazetteer.json`: tên địa danh Trung → Việt

```json
{
  "河内": "Hà Nội",
  "岘港": "Đà Nẵng",
  "长沙": "Trường Sa (Hồ Nam)"
}
```

Tên trong ngoặc giúp phân biệt nơi trùng tên. Ví dụ 长沙 là thành phố Changsha thuộc tỉnh Hồ Nam (Trung Quốc). Quần đảo Trường Sa tiếng Trung là 南沙, chữ khác hẳn nên không bị nhầm.

### `ner_stoplist.json`: từ không được coi là địa danh

Thêm vào đây những từ mà jieba hay nhận nhầm thành địa danh, ví dụ 日本, 美溪, 香湖.

### `place_types.json`: loại của từng địa danh

| Loại | Xử lý trong lộ trình | Ví dụ |
|---|---|---|
| `thanh_pho` | Luôn là một điểm | Hà Nội, Hội An, Sa Pa |
| `diem_den_rieng` | Luôn là một điểm | Vịnh Hạ Long, Mỹ Sơn, Cù Lao Chàm |
| `diem_tham_quan` | Gộp vào thành phố ghi ở `thuoc`, hoặc vào điểm đứng trước | Tràng An → Ninh Bình |

Tên không có trong gazetteer thì code xét theo từ đầu tên (`tu_khoa_tham_quan`: đèo, thác, hang, vịnh, đảo, bãi…). Ví dụ "Đèo Hải Vân" và "Bà Nà Hills (Đà Nẵng)" sẽ gộp vào Đà Nẵng. Nơi nào là điểm đến thật mà bị gộp nhầm thì thêm vào `diem_den_rieng_ngoai`.

Sau khi chạy nhiều bài, tìm cờ `gop_diem_tham_quan` trong các file `posts/*.json` để xem những tên nào hay bị gộp, rồi xem lại danh sách.

---

## 12. Tham số cấu hình

Các tham số nằm trong `app/config.py`. Sửa xong phải bật lại server.

| Tham số | Giá trị hiện tại | Ý nghĩa |
|---|---|---|
| `MIN_HAN` | 50 | Bài ít hơn số chữ Hán này thì bị loại, không gọi AI. |
| `CHUNK_THRESHOLD_HAN` | 100000 | Bài dài hơn mức này mới bị chia đoạn. Gần như mọi bài đều gửi nguyên cả bài. |
| `V2_MAX_OUTPUT_TOKENS` | 48000 | Trần token đầu ra mỗi lần gọi, gồm cả token suy luận. Chỉ tính tiền phần thật sự sinh ra. |
| `RATE_LIMIT_WAIT_S` | 65 | Gặp lỗi 429 thì chờ bao nhiêu giây rồi thử lại. |
| `MAX_CALLS_PER_POST` | 8 | Trần số lần gọi AI cho một bài. |

Prompt đang dùng là **bản 8.4** (mã `8bf96343abd9968d`), nằm trong `app/services/prompt_v2.py`. Sửa prompt sẽ đổi mã này. Mã được ghi vào `manifest.json` của mỗi lần chạy, nên tra lại được lần nào chạy bằng prompt nào.

---

## 13. Chi phí

Với `gpt-luna` (giá 0,10 USD / 1 triệu token đầu vào, 0,50 USD / 1 triệu token đầu ra):

| Số bài | Chi phí ước tính |
|---|---|
| 230 bài | khoảng 0,6 USD |
| 10.000 bài | khoảng 25–30 USD |

Chi phí thật của từng bài ghi ở cột "Chi phí (USD)" trong `ket_qua.xlsx`. Bài bị loại ở bước lọc không tốn tiền.

---

## 14. Lỗi thường gặp

| Hiện tượng | Nguyên nhân và cách xử lý |
|---|---|
| `'uvicorn' is not recognized…` | Chưa kích hoạt `.venv`. Chạy `.venv\Scripts\Activate.ps1`, hoặc gọi thẳng `.venv\Scripts\uvicorn.exe app.main:app --reload`. |
| `running scripts is disabled…` | Chạy `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass` rồi kích hoạt lại. |
| Swagger trả **400** "Chưa có OPENAI_API_KEY trong file .env" | Chưa điền key, hoặc sửa `.env` mà chưa bật lại server. |
| Swagger trả **400** "Không tìm thấy 'data/…'" | Sai `data_path`. Kiểm tra lại tên thư mục, tính từ thư mục dự án. |
| Swagger trả **409** "Mô hình … đang chạy" | Một lần chạy khác đang dùng cùng mô hình. Chờ nó xong rồi chạy tiếp. |
| Dòng log có `429` / `rate limit` | Gửi quá nhanh so với hạn mức tài khoản. Code tự chờ 65 giây rồi thử lại. Bị nhiều thì giảm `workers` xuống 5–10. |
| Dòng log có `LỖI …` | Bài đó lỗi (mạng, hết hạn mức…). Gửi lại đúng body với `"force": false` để chạy lại riêng các bài lỗi. |
| `[Errno 10048]` / cổng 8000 đang bận | Đã có một server khác đang chạy. Tắt nó đi, hoặc chạy cổng khác: `uvicorn app.main:app --reload --port 8001`. |
| Cảnh báo về `opencc` | Chưa cài thư viện. Chạy `pip install opencc-python-reimplemented`. |
| Lộ trình thiếu điểm ở bài có cảnh báo `thieu_noi_dung` | Bài bị cắt lúc thu thập, không phải lỗi của AI. Cần thu thập lại bài đầy đủ. |

---

## 15. Bảo mật API key

- **Không bao giờ đưa file `.env` lên GitHub.** File `.gitignore` của dự án đã chặn sẵn `.env`. Trước khi `git push`, chạy `git status` để chắc chắn `.env` không nằm trong danh sách.
- Không gửi key qua chat, không chụp màn hình có key đầy đủ.
- Nếu key bị lộ: vào OpenAI Console, **xóa key đó** rồi tạo key mới, điền vào `.env` và bật lại server.
- Khi dùng gói miễn phí của một số hãng (ví dụ Gemini free), hãng có thể dùng dữ liệu bạn gửi. Không gửi dữ liệu nhạy cảm.

---

## 16. Cấu trúc thư mục

```
trajectory-test/
├── HUONG_DAN_SU_DUNG.md      ← file này
├── README.md                 ← ghi chép kỹ thuật, lịch sử các bản prompt
├── requirements.txt          ← danh sách thư viện
├── .env.example              ← mẫu file API key (sao chép thành .env)
├── .gitignore
├── app/
│   ├── main.py               ← khởi tạo server, Swagger
│   ├── config.py             ← tham số, danh sách mô hình
│   ├── api/runs.py           ← API POST /runs
│   └── services/
│       ├── preprocess.py     ← làm sạch bài
│       ├── candidates.py     ← gán địa danh ứng viên C1, C2…
│       ├── prompt_v2.py      ← prompt (bản 8.4)
│       ├── extract_v2.py     ← gọi AI
│       ├── verify.py         ← chống bịa, gộp địa danh
│       └── pipeline.py       ← chạy cả thư mục, ghi ket_qua.xlsx
├── data/
│   ├── data-test/            ← 230 bài mẫu (.txt)
│   ├── Phieu_trich_230_bai.xlsx  ← đáp án do người nhập, dùng để tính F1
│   ├── gazetteer.json
│   ├── ner_stoplist.json
│   └── place_types.json
└── outputs/
    └── runs/<tên lần chạy>/  ← kết quả (ket_qua.xlsx, posts/, manifest.json)
```
