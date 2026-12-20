# Thử nghiệm trích lộ trình du ký Mafengwo bằng LLM

> **Phiên bản 2.0 – Quy trình V2** (khớp với bài viết "Quy trình trích xuất lộ trình du lịch… có kiểm định").
> Quy trình cũ (V1) vẫn giữ nguyên ở cuối tệp này và dùng làm đối chứng "một LLM một lượt, không lưới".

## BẢN CHỐT: prompt 8.4 + lưới an toàn NOT_CITY

Chọn prompt 8.4 (mã 8bf96343abd9968d) sau 2 lần chạy dev: F1 0,996 và 0,989 (trung bình 0,9925) khi có lưới an toàn trong code.
Bản 8.5 (thêm câu về 'thuoc') sửa được khu nghỉ dưỡng / sông nhưng làm hỏng 2 bài khác (bỏ tên vùng ở nơi xuất phát, gộp nhầm
tour ra đảo vào thành phố), F1 0,984 -> không dùng. Lưới an toàn trong code một mình đã sửa được khu nghỉ dưỡng / sông.

## Cách chạy (bản hiện tại: chỉ một API)

Swagger chỉ hiện **POST /runs**. Các API cũ vẫn còn trong code nhưng đã ẩn.

```json
{ "name": "chay_230_bai", "data_path": "data/data-test", "model": "gpt-luna", "workers": 15, "force": false }
```

- `data_path`: thư mục chứa các bài .txt (chạy HẾT các bài trong đó) hoặc một file .txt. Không còn chia dev/test.
- Tiến độ hiện trong cửa sổ uvicorn. Xong có `outputs/runs/<name>/ket_qua.xlsx` (lộ trình từng bài; bài nào có
  trong file Excel vàng thì kèm F1 so với Excel và sheet F1 tổng).
- Chạy lại cùng `name`: chỉ chạy các bài chưa có hoặc bị lỗi (force = true để chạy lại hết).

Quy trình: dữ liệu thô → làm sạch → loại bài < 50 chữ Hán hoặc không có địa danh ứng viên (không gọi AI) →
gán ứng viên ⟦C1⟧… (gazetteer Trung→Việt + jieba, bỏ từ trong danh sách chặn) → gọi AI một lần cho cả bài →
không có chuyến đi: loại kèm lý do; có: kiểm tra chống bịa, gộp địa danh về thành phố → lộ trình.

## Bản hiện dùng: prompt 8.4 (mã 8bf96343abd9968d) + code của bản 8.6

Câu "chặng chưa đi" của prompt 8.6 đã bỏ (làm mất điểm thật ở 18356035, 24853087, 868970). Giữ phần code: gộp điểm tham quan (data/place_types.json), cửa khẩu, không chia đoạn. 长沙 ghi là "Trường Sa (Hồ Nam)" (quần đảo Trường Sa tiếng Trung là 南沙, không liên quan).

## Thay đổi bản 8.6 (prompt đã bỏ, code giữ)

Rút ra từ 2 lần chạy test của bản 8.4 (F1 0,946 / 0,964 so với đáp án đã kiểm). Phải thử trên dev trước, rồi mới chạy test một lần cuối.

- Cấu hình: bỏ chia đoạn (`CHUNK_THRESHOLD_HAN = 100000`) vì ghép đoạn làm lặp lộ trình; `V2_MAX_OUTPUT_TOKENS = 48000`.
- Prompt 8.6 (mã daadd6cf2ca32cb7) = 8.4 + 1 câu "chặng chưa đi": nơi chỉ là 下一站 / 准备去 / 准备回 / 打算去 ở cuối
  phần kể mà bài không kể đã tới thì gán P, không đưa vào lộ trình.
- `data/place_types.json`: nhãn loại cho MỌI tên chuẩn trong gazetteer (gắn một lần cho cả bộ dữ liệu, không theo bài):
  `thanh_pho`, `diem_den_rieng` (Vịnh Hạ Long, Mỹ Sơn, Cù Lao Chàm, Angkor), `diem_tham_quan` (Tràng An, Tam Cốc -> Ninh Bình;
  Lăng Cô, Phong Nha -> điểm đứng trước). Tên mã N không có trong gazetteer: bắt đầu bằng từ khóa loại nơi (đèo, thác, hang,
  địa đạo, vườn quốc gia, vịnh, đảo, bãi, làng…) hoặc chứa "Hills / Sun World…" thì là điểm tham quan, trừ các tên trong
  `diem_den_rieng_ngoai` (Vịnh Lan Hạ, Vịnh Bái Tử Long, Côn Đảo…).
- Code (verify.attraction_parent): điểm tham quan gộp vào thành phố trong ngoặc nếu đó là thành phố/điểm đến riêng
  ("Bà Nà Hills (Đà Nẵng)" -> Đà Nẵng), không thì gộp vào điểm đứng trước; cờ `gop_diem_tham_quan`.
  Nên đếm cờ này sau khi chạy 10.000 bài để xem lại danh sách nhãn.
- Code: điểm Bằng Tường có câu trích chứa 友谊关 ("凭祥友谊关") là địa chỉ cửa khẩu -> bỏ, cờ `bo_ten_dia_chi_cua_khau`.

## Thay đổi bản 8.5 (không dùng)

- Prompt bản 8.5 = bản 8.4 + 1 câu: 'thuoc' phải là thành phố / thị trấn / cửa khẩu / điểm đến có tên, không bao giờ là
  khách sạn, khu nghỉ dưỡng, homestay, sông hay vùng; không nêu tên thị trấn thì gộp vào thành phố xuất phát / gần nhất.
- Lưới an toàn trong code (verify.NOT_CITY): 'thuoc' vẫn chứa danh từ chung chỉ loại nơi (resort, khách sạn, sông, đồng bằng…)
  thì gộp vào thành phố đứng trước, cờ `thuoc_khong_phai_thanh_pho`.

## Thay đổi bản 8.4

- Prompt bản 8.4 = bản 8.2 + đúng 2 ý của bản 8.3: không lấy địa danh từ mục mẹo / kinh nghiệm chung (小贴士, 攻略, 说说…那些事);
  ngày đầu tiên được kể là mốc nơi xuất phát (dòng lịch trình / vé / chi phí nêu chặng trước đó vẫn dùng được).
  Bỏ phần "câu nói về nơi sống / nhắc thoáng qua" mới của 8.3 (làm AI bỏ bớt điểm quá tay trên dev).

## Thay đổi bản 8.3 (không dùng)

- Chỉ dẫn "KHÔNG PHẢI CHẶNG ĐI" viết lại thành "CHUYẾN ĐI CỦA BÀI – CHỈ LẤY CHẶNG ĐƯỢC KỂ": chỉ lấy chặng trong phần kể theo ngày / mục,
  dòng lịch trình, dòng vé / chi phí; không lấy từ mục mẹo / kinh nghiệm chung, câu so sánh, cảm thán, nhắc thoáng qua;
  ngày đầu tiên được kể là mốc nơi xuất phát (dòng lịch trình / vé / chi phí nêu chặng trước đó vẫn dùng được).

## Thay đổi bản 8.2

- Prompt bản 8.2 = 8.1 + 2 câu: nơi xuất phát / nơi về chỉ nêu bằng tên vùng, quốc gia (从日本飞河内) thì vẫn ghi tên đó;
  thành phố tác giả chỉ đặt chân qua rồi đi tiếp ngay (xuống máy bay rồi đi thẳng nơi khác) vẫn ghi, loại Q.
- Bước kiểm tra: so câu trích không phân biệt phồn thể / giản thể (cần `pip install opencc-python-reimplemented`, tùy chọn);
  cửa sổ so câu trích rộng hơn (câu bị rút gọn ở giữa); cờ `thieu_noi_dung` không còn bị ghi đè.

## Thay đổi bản 8.1

- Prompt bản 8.1: chọn `cap` theo 3 vế (trong thành phố → gộp; ngủ lại / điểm đến chính của ngày → riêng; ghé dọc đường → gộp,
  nhưng thành phố / thị trấn / phố cổ khác luôn riêng); nơi xuất phát chỉ nhắc qua sân bay / bến tàu vẫn ghi thành phố;
  tên chữ Latin bổ sung bằng mã N; `thuoc` không là tên tỉnh, cửa khẩu ghi "Tên (tỉnh)"; chép đúng tên trong ngoặc vuông.
- Sửa lỗi code: điểm bổ sung (mã N) không còn bị loại oan khi tên thành phố được suy từ tên sân bay / bến tàu / chữ Latin
  (chỉ đòi câu trích có thật trong bài; cờ `bo_sung_ten_suy_ra`). Bỏ dấu ⟦ ⟧ lẻ trong câu trích trước khi so khớp.
- Điểm cấp thành phố mà mô hình viết tên không chuẩn (vd "Áo Môn") được đổi về tên chuẩn của mã C (cờ `doi_ve_ten_chuan`).
- Bài bị cắt cụt khi thu thập (chữ Hán < 60% số Mafengwo công bố "本篇游记共含N个文字") được gắn cờ `thieu_noi_dung`.

## Thay đổi bản 7.1 (prompt đã thử tay trên 23 bài dev)

- **Prompt** (`app/services/prompt_v2.py`): nội dung bản 7. Mỗi điểm lộ trình có `cap` (thanh_pho / diem_den_rieng /
  diem_trong_thanh_pho) và `thuoc` (thành phố mà điểm đó thuộc về). Sân bay, ga, bến xe gộp vào thành phố tác giả đi/đến.
  Từ chung chung (xe buýt, nhà ga…) gán K. Mỗi nơi một phần tử. Địa danh trong câu so sánh / cảm thán không vào lộ trình.
  **Không suy luận cửa khẩu.** Các quy tắc là quy tắc chung, không vá theo bài.
- **Structured Outputs**: với mô hình OpenAI (`gpt`, `gpt-mini`…) code gửi kèm JSON Schema (`SCHEMA`) nên AI không thể sai
  tên trường hay nhãn. Nhà cung cấp khác dùng `json_object` như cũ (đặt `structured=True` trong `ModelSpec` nếu hỗ trợ).
- **Lộ trình lấy theo `thuoc`** (đã chuẩn hoá theo gazetteer), rồi gộp điểm trùng liền nhau. Mã C lệch `thuoc` chỉ bị gắn cờ
  `ma_lech_thuoc` để thống kê.
- **Không người duyệt**: điểm không qua kiểm tra chống bịa (câu trích không có trong bài, hoặc tên không có trong bài) bị
  **tự loại**; các cờ khác chỉ để thống kê giới hạn phương pháp. Cột `needs_review` giữ lại cho tương thích, không bắt buộc duyệt.
- **Nơi xuất phát** (bản 7.1): prompt dùng mục lịch trình / dòng chặng làm khung (chặng đầu = nơi xuất phát, chặng cuối = nơi về;
  việc trước chuyến đi như đi công tác không phải nơi xuất phát). Thêm lớp kiểm tra bằng code `find_missing_origin`: nếu bài có
  "X飞Y" / "X —— Y" mà Y là điểm đầu lộ trình, X là thành phố đã gán D/Q, X mở đầu chuỗi chặng và đứng trước điểm lộ trình thứ hai,
  thì tự thêm X vào đầu (cờ `them_noi_xuat_phat`). Đã chạy lại 13 kết quả AI thật: chỉ đổi đúng bài cần sửa, không hỏng bài nào.
- **Làm sạch**: bỏ tiêu đề `###` rỗng (tên album ảnh cuối bài).
- Gazetteer giữ bản gốc, **không** thêm tay địa danh theo từng bài.

Chạy 50 bài dev với GPT-5.4 mini:
```
python -m app.cli run2 --name dev_v7_mini --model gpt-mini --split dev
python -m app.cli evaluate --name dev_v7_mini
```
Đạt yêu cầu trên dev thì KHOÁ prompt, chạy test một lần duy nhất (`--split test`).

## Quy trình V2 làm gì

| Giai đoạn | Lệnh / module | Kết quả |
|---|---|---|
| 0. Chuẩn bị dữ liệu | `stage0` · `services/stage0.py` | nhãn [KHONG_CO_CHU] / [KHONG_CO_DIA_DIEM] (không lọc trùng: dữ liệu đã lọc ở khâu thu thập), thư mục `bi_loai/`, log, sơ đồ luồng, bảng kiểm kê thành phần dữ liệu, mẫu cho người kiểm tra |
| 2. Chia & khoá dev/test | `split` · `services/split.py` | `outputs/split/split.json` (seed, phân tầng theo cột Tầng, SHA-256 tập test, kiểm tra rò rỉ) |
| 2.4 Đồng thuận A–B | `agreement` · `services/agreement.py` | α, F1, Sim giữa người A và người B (cần sheet `PHIEU_nguoi_B`) |
| 4. Lưới ứng viên | `candidates` · `services/candidates.py` | mọi lần nhắc địa danh (gazetteer + jieba + mẫu câu), đánh dấu ⟦Cn⟧ |
| 5–6. Trích xuất + kiểm tra | `run2` · `services/extract_v2.py`, `verify.py` | **1 lần gọi/bài** (bài > 12 nghìn chữ: 1 lần/đoạn), chỉ gọi SỬA 1 lần khi thiếu > 20% nhãn; kiểm tra câu trích, từ khoá loại trừ, khớp nội bộ |
| 6.6 Người duyệt | `review-export` / `review-import` | Excel hàng đợi: chỉ các bài bị máy đánh dấu |
| 7. Độ bền vững | `robustness` | 3 biến thể prompt × N lần chạy trên dev |
| 8. Đánh giá | `evaluate`, `baseline`, `compare` | F1 micro/macro, Sim, bịa, sót + KTC 95% (bootstrap, Wilson), McNemar, theo nhóm |
| Chi phí | `cost` | chi phí THẬT từ token API, tách theo bước, ngoại suy cho 10.000 bài (KTC 95%) |
| 9. PPI | `ppi` | ước lượng đã hiệu chỉnh cho số điểm/bài hoặc tỉ lệ chặng A→B |
| 10. Manifest | tự động | `outputs/runs/<tên>/manifest.json` + `TEST_LOCK.json` (khoá cấu hình tập test) |

### Chống bịa và chống sót khi gọi API
- Mọi request đều được đếm (SDK không tự thử lại ngầm). Lỗi 429 chờ 65 giây; đầu ra bị cắt cụt (`finish_reason = length`) thì gọi lại với trần token gấp 1,5; JSON hỏng thì gọi lại; tối đa 3 lần cho một lượt; trần cứng 8 request/bài.
- Bài lỗi được ghi `error` và **tự chạy lại** ở lần chạy sau — không bao giờ bị coi là "không có lộ trình".

## Thứ tự chạy (mỗi bước một lệnh)

```bash
pip install -r requirements.txt
python -m app.cli stage0 --update-stoplist             # Giai đoạn 0 (không tốn tiền)
python -m app.cli split --dev 50 --seed 2026           # chia & KHOÁ dev/test (chỉ làm MỘT lần)

# chạy thử toàn bộ quy trình MIỄN PHÍ bằng mô hình giả lập
python -m app.cli run2 --name dev_fake --model fake --split dev
python -m app.cli evaluate --name dev_fake

# chạy thật (cần key trả phí trong .env)
python -m app.cli run2 --name thu10 --model gemini-flash-paid --split dev --limit 10   # đo chi phí thật
python -m app.cli cost --name thu10 --target 10000
python -m app.cli run2 --name dev_flash --model gemini-flash-paid --split dev
python -m app.cli evaluate --name dev_flash
python -m app.cli robustness --model gemini-flash-paid                                # 3 prompt × 3 lần
#   -> chỉnh prompt / tham số CHỈ dựa trên dev, xong thì KHOÁ cấu hình
python -m app.cli run2 --name test_flash --model gemini-flash-paid --split test        # MỘT lần
python -m app.cli baseline --split test
python -m app.cli evaluate --name test_flash
python -m app.cli compare --a test_flash --b baseline_gazetteer
python -m app.cli review-export --name test_flash     # người duyệt sửa cột "LỘ TRÌNH ĐÚNG"
python -m app.cli review-import --name test_flash
python -m app.cli evaluate --name test_flash --after-review
python -m app.cli agreement --sheet-b PHIEU_nguoi_B   # khi đã có phiếu người B
```

Trên Swagger (`uvicorn app.main:app --reload`, mở http://127.0.0.1:8000/docs): nhóm **V2** có đủ các bước trên;
tác vụ dài chạy nền, xem tiến độ ở `GET /v2/jobs/{job_id}`, tải Excel ở `GET /v2/files/{đường dẫn}`.

### Người cần làm gì
1. **Người B** gán nhãn độc lập (không xem kết quả AI) vào sheet `PHIEU_nguoi_B` cùng khuôn với `PHIEU_nguoi_A` (cột I là lộ trình) — tối thiểu khoảng 90 bài, phân tầng.
2. Điền cột "người điền" trong `outputs/stage0/kiem_tra/*.csv` (kiểm tra làm sạch, loại nhầm).
3. Duyệt `hang_doi_duyet.xlsx` sau mỗi lần chạy test.
4. Địa danh mới phát hiện khi duyệt: thêm vào `data/gazetteer_extra.json` dạng `{"灵姑湾": "Lăng Cô (Thừa Thiên Huế)"}`.

### Lưu ý
- Không chia lại dev/test sau khi đã chạy test; không chạy test nhiều lần với cấu hình khác (code sẽ chặn, trừ khi bật `--allow-new-test-config` và ghi lý do vào báo cáo).
- PPI chỉ hợp lệ khi bài vàng là mẫu ngẫu nhiên của cùng tổng thể với kho lớn.
- Mô hình `fake` chỉ để kiểm tra code; số liệu của nó KHÔNG phải kết quả nghiên cứu.
- Không chia sẻ / chụp màn hình / commit API key và tệp `.env`.

---

# (V1) 
Chạy 230 bài trong `data/data-test/` qua từng mô hình, lấy ra lộ trình dạng
`Quảng Châu - TP. Hồ Chí Minh - Mũi Né (Bình Thuận) - Đà Lạt (Lâm Đồng) - Quảng Châu`
(giống cột I của file Excel), so với lộ trình người gán, và đếm chính xác số token, chi phí.

## Cài đặt

```bash
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env                                     # rồi điền API key vào .env
```

## Chạy trên Swagger (giao diện web)

```bash
uvicorn app.main:app --reload
```

Mở trình duyệt vào **http://127.0.0.1:8000/docs**. Với mỗi endpoint: bấm **Try it out**, điền tham số, bấm **Execute**.

| Endpoint | Dùng để |
|---|---|
| `GET /models` | Xem 7 mô hình, mô hình nào đã có API key |
| `GET /estimate` | Ước tính token và chi phí cho bộ 230 bài (không tốn tiền) |
| `POST /extract/text` | Dán nội dung một bài, nhận lộ trình + số token + chi phí |
| `POST /extract/files` | **Chọn một hoặc nhiều file .txt cùng lúc** (giữ Ctrl/Shift khi chọn), mỗi file trích riêng, chạy song song. Nếu tên file là post_id có trong Excel thì kèm luôn lộ trình người gán và F1 |
| `POST /extract/post/{post_id}` | Trích một bài có sẵn trong `data/data-test` theo post_id |
| `POST /jobs` | Chạy nền cả 230 bài với các mô hình đã chọn, trả về `job_id` |
| `GET /jobs/{job_id}` | Xem tiến độ; khi xong có bảng **tổng token, chi phí, F1** từng mô hình |
| `GET /report` | Lập lại bảng tổng hợp từ kết quả đã lưu |
| `GET /report/download/{file_name}` | Tải file Excel kết quả |

## Chạy bằng dòng lệnh

```bash
# 1. Ước tính token và chi phí cho 230 bài, KHÔNG gọi API, không tốn tiền
python -m app.cli estimate

# 2. Chạy thử vài bài với một mô hình để kiểm tra key và định dạng
python -m app.cli run --models deepseek --limit 5

# 3. Chạy cả 230 bài với các mô hình đã chọn (bỏ --models = mọi mô hình có key trong .env)
python -m app.cli run --models gpt,claude,gemini,deepseek,qwen,kimi

# 4. Lập lại báo cáo từ kết quả đã lưu (không gọi API)
python -m app.cli report
```

Tùy chọn:
- `--limit N`: chỉ chạy N bài đầu.
- `--workers N`: số bài gọi song song cho mỗi mô hình (mặc định 4; giảm xuống nếu bị giới hạn tần suất, ví dụ Gemma miễn phí nên dùng 1).
- `--verify`: thêm lượt mô hình tự kiểm tra lại (tốn khoảng gấp đôi token).
- `--force`: chạy lại cả những bài đã có kết quả.

Kết quả từng bài được lưu ngay vào `outputs/raw/<mô hình>/<post_id>.json`. Nếu chương trình
bị dừng giữa chừng, chạy lại lệnh cũ: bài đã xong sẽ được bỏ qua, không mất tiền lần hai.

## Kết quả

File `outputs/ket_qua_<ngày_giờ>.xlsx` gồm 3 sheet:

| Sheet | Nội dung |
|---|---|
| `Tong_hop` | Mỗi mô hình một dòng: số bài, lỗi, số lượt gọi, **token vào / token cache / token ra / token suy luận / tổng token**, token trung bình mỗi bài, **chi phí USD**, thời gian, precision / recall / F1 điểm, độ tương đồng chuỗi, tỉ lệ khớp hoàn toàn |
| `Lo_trinh` | Mỗi bài một dòng: lộ trình người gán đặt cạnh lộ trình của từng mô hình |
| `Chi_tiet` | Mỗi bài × mỗi mô hình: lộ trình, token, chi phí, điểm |

Số token lấy **trực tiếp từ phần `usage` mà API trả về** (không phải ước tính), kể cả lượt bị lỗi
phải gọi lại, và có tách riêng token suy luận nếu hãng báo cáo.

## Cấu trúc

```
app/
  config.py               danh sách mô hình, mã mô hình, giá, biến môi trường
  main.py                 ứng dụng FastAPI (Swagger ở /docs)
  cli.py                  dòng lệnh: estimate / run / report
  schemas.py              khuôn dữ liệu vào / ra của API
  api/
    routes.py             các endpoint HTTP
  clients/                gọi API của từng hãng mô hình
    base.py               giao diện chung + đếm token (Usage)
    openai_compat.py      GPT, Gemini, Gemma, DeepSeek, Qwen, Kimi (endpoint tương thích OpenAI)
    anthropic_client.py   Claude
    factory.py            tạo client theo mô hình
  services/
    preprocess.py         làm sạch bài (bỏ menu, chân trang, khối "bài liên quan")
    prompt.py             câu lệnh trích lộ trình
    extractor.py          gọi mô hình, đọc + kiểm tra JSON, thử lại, lượt tự kiểm tra
    normalizer.py         chuẩn hóa tên địa điểm bằng tệp tri thức
    evaluator.py          chấm điểm so với người gán
    cost.py               tính chi phí (có giờ cao điểm DeepSeek) và ước tính trước
    gold.py               đọc lộ trình người gán trong file Excel
    runner.py             chạy song song, lưu kết quả, lập báo cáo Excel
    jobs.py               chạy cả bộ ở nền, theo dõi tiến độ cho API
data/
  data-test/              230 bài .txt
  Phieu_trich_230_bai.xlsx
  gazetteer.json          tệp tri thức: tên tiếng Trung -> tên tiếng Việt chuẩn (sửa / bổ sung được)
```

## Quy trình và căn cứ khoa học

| Bước | Cách làm | Căn cứ |
|---|---|---|
| 1. Làm sạch | Bỏ menu web, chân trang, khối "游记 liên quan" (chứa địa danh của bài khác) | Polak & Morgan, *Nature Communications* 2024: văn bản thừa làm giảm precision |
| 2. Câu lệnh | 7 phần: Chủ đề + Vai trò + Mô tả + Chỉ dẫn + Ví dụ + Đầu vào + Đầu ra | Li Wen và cộng sự, *图书馆杂志* 2026 |
| 3. Cho phép "không có" | Bài không phải nhật ký thì trả `has_trajectory = false` | Polak & Morgan 2024 (giảm bịa dữ liệu) |
| 4. Ràng buộc định dạng | Bắt buộc JSON theo khuôn mẫu, kiểm tra, sai thì gọi lại | 陈敏颉 và cộng sự, *地球信息科学学报* 2026; Dagdelen và cộng sự, *Nature Communications* 2024 |
| 5. Khớp tên bằng tệp tri thức | Mô hình trả tên gốc tiếng Trung, chương trình tra `gazetteer.json` để ra tên chuẩn | 陈敏颉 và cộng sự 2026 (mô-đun khớp tên) |
| 6. Tự kiểm tra (tùy chọn) | Lượt hỏi lại trong cùng hội thoại: điểm nào chỉ được nhắc, điểm nào bị sót | ChatExtract, Polak & Morgan 2024 |
| 7. Chấm điểm | Precision / recall / F1 điểm + độ tương đồng chuỗi theo LCS | 陈敏颉 và cộng sự 2026 |
| 8. Temperature 0 | Kết quả ổn định giữa các lần chạy | Bermejo 2025; Chen 2026 (JMIR) |

## Lưu ý

- **Mã mô hình và giá** nằm trong `app/config.py`, tra cứu tháng 12/2026. Hãng có thể đổi tên
  hoặc giá; nếu API báo "model not found", sửa `model_id` theo trang tài liệu của hãng.
- **DeepSeek** bật chế độ suy nghĩ mặc định; token suy nghĩ được tính vào token ra và hiện ở cột
  "Token suy luận". Chạy ngoài 08–11 giờ và 13–17 giờ (giờ Việt Nam, thứ Hai–thứ Sáu) để được giá
  thấp điểm; chương trình tự tính đúng giá theo thời điểm gọi.
- **Gemini 3.8 Flash miễn phí** (`--models gemini-flash`): gói miễn phí chỉ khoảng 5 lượt/phút và
  20 lượt/ngày, nên chương trình tự giãn cách 13 giây giữa các lượt gọi. 230 bài sẽ mất khoảng 12 ngày;
  mỗi ngày chạy lại cùng một lệnh, bài đã xong được bỏ qua, bài bị lỗi do hết hạn mức được chạy lại.
- **Gemma 4** gọi qua Gemini API là miễn phí nhưng bị giới hạn tần suất (dùng `--workers 1`), và
  dữ liệu gửi qua gói miễn phí có thể được Google dùng để cải thiện sản phẩm.
- **Claude** dùng prompt caching cho phần hướng dẫn cố định. Muốn rẻ hơn 50% có thể chuyển sang
  Batch API, nhưng khi đó kết quả trả về trong vòng 24 giờ.
- Phần **chấm điểm** so khớp theo tên trước dấu ngoặc (ví dụ "Hội An" và "Hội An (Quảng Nam)" được
  coi là một), vì cách ghi tỉnh trong file Excel chưa hoàn toàn thống nhất. Những bài người gán
  ghi lời nhận xét (bắt đầu bằng "Bài…", "Đây không…") được coi là bài không có lộ trình.
- Ví dụ trong câu lệnh là đoạn văn tự viết, không lấy từ 230 bài, để không làm lộ đáp án.
