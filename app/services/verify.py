"""Kiểm tra hậu kỳ bằng code (không tốn API) cho kết quả một lần gọi V2.

Chống bịa (Bước 5.3):
  - câu trích phải nằm nguyên văn trong bài (bỏ khoảng trắng); nếu không thì độ giống >= EVIDENCE_MIN_SIM;
  - câu trích phải chứa tên địa danh (hoặc tên khác của nó trong gazetteer);
  - câu trích có từ khoá loại trừ (想去, 下次, 曾经, 像…一样…) thì đánh dấu để người duyệt;
  - điểm mà KHÔNG tên nào của nó xuất hiện ở bất kỳ đâu trong bài = bịa chắc chắn -> tự loại khỏi lộ trình.
Chống sót (Bước 6.3):
  - mọi tên ứng viên phải có nhãn; thiếu nhãn được đếm và báo;
  - tên được gán D/Q nhưng không nằm trong lộ trình -> đánh dấu.
Khớp nội bộ: phần tử lộ trình phải có nhãn D/Q; co_lo_trinh phải khớp với lộ trình.

Bản 7 (không người duyệt):
  - mỗi điểm có 'cap' và 'thuoc'; tên đưa vào lộ trình là 'thuoc' đã chuẩn hoá (vi_canonical), nên điểm tham quan,
    sân bay, phố… tự quy về thành phố; các điểm trùng liền nhau được gộp trong nodes_to_route;
  - mã id lệch với 'thuoc' (cap = thanh_pho) -> cờ 'ma_lech_thuoc' (chỉ thống kê, vẫn tin 'thuoc');
  - điểm KHÔNG qua được kiểm tra chống bịa (câu trích không có trong bài, hoặc không tên nào của điểm có trong bài)
    -> TỰ LOẠI khỏi lộ trình thay vì chờ người duyệt; mọi cờ còn lại chỉ để thống kê giới hạn của phương pháp.
"""
import re
from difflib import SequenceMatcher

from app.config import EVIDENCE_MIN_SIM
from app.services.candidates import Mention, strip_marks
from app.services.normalizer import canon_of, match_key, nodes_to_route, reverse_aliases, vi_canonical

VISIT = {"D", "Q"}
EXCL = re.compile(r"想去|下次|计划去|打算去|准备去|曾经|以前去|上次|梦想|希望去|本来想|没去|没有去|未能去|"
                  r"错过|可惜没|像.{0,8}一样|比.{0,6}还")
# Từ đứng ngay trước tên báo hiệu một lần QUAY LẠI (mức mạnh -> bắt buộc người duyệt)
RETURN_STRONG = re.compile(r"(回到|又回到|返回|又回|飞回|坐车回|坐船回|重返|再次到|再到|又到|又来到|回了)\s*$")
# Động từ di chuyển chung (mức gợi ý -> chỉ hiện để tham khảo, chỉ xét lần nhắc nằm SAU toàn bộ lộ trình đã có)
MOVE_WEAK = re.compile(r"(回|到达|抵达|到了|来到|飞到|飞抵|飞往|前往|去了|去|坐车到|坐船到|转机|经)\s*$")
# Lưới an toàn (bản 8.5): 'thuoc' là loại chỗ ở / sông / vùng chứ không phải thành phố -> gộp vào thành phố đứng trước.
# Đây là danh từ chung chỉ LOẠI nơi, không phải tên địa danh.
NOT_CITY = re.compile(r"\b(resort|hotel|homestay|villa)\b|khu nghỉ dưỡng|khách sạn|nhà nghỉ|\bsông\b|đồng bằng|\bmiền\b", re.I)
DROP_FLAGS = {"nghi_bia", "bia_chac_chan", "ma_khong_ton_tai"}   # điểm có các cờ này bị tự loại
REVIEW_FLAGS = {"co_the_sot_lan_quay_lai", "nghi_bia", "bia_chac_chan", "bang_chung_khong_chua_ten", "tu_khoa_loai_tru", "mau_thuan_nhan",
                "ma_khong_ton_tai", "thieu_ten_viet", "thieu_nhan", "nhan_DQ_ngoai_lo_trinh",
                "mau_thuan_co_lo_trinh", "loi_api"}


try:                                            # phồn thể -> giản thể khi so câu trích (tùy chọn)
    from opencc import OpenCC
    _T2S = OpenCC("t2s").convert
except Exception:                               # pragma: no cover
    _T2S = None


# ---- loại điểm (data/place_types.json): gộp điểm tham quan vào thành phố -------------------------------
_TYPES = None


def _types() -> dict:
    global _TYPES
    if _TYPES is None:
        import json
        from app.config import DATA_DIR
        f = DATA_DIR.parent / "place_types.json" if not (DATA_DIR / "place_types.json").exists() else DATA_DIR / "place_types.json"
        try:
            t = json.loads(f.read_text(encoding="utf-8"))
        except Exception:                       # không có file -> không gộp gì
            t = {}
        kw = t.get("tu_khoa_tham_quan", [])
        t["_kw"] = re.compile(r"^(" + "|".join(map(re.escape, sorted(kw, key=len, reverse=True))) + r")(\s|$)", re.I) if kw else None
        inner = t.get("tu_khoa_tham_quan_trong_ten", [])
        t["_in"] = re.compile("|".join(map(re.escape, inner)), re.I) if inner else None
        t["_by_key"] = {match_key(k): v for k, v in t.get("ten_chuan", {}).items()}
        t["_rieng"] = {match_key(x) for x in t.get("diem_den_rieng_ngoai", [])}
        _TYPES = t
    return _TYPES


def attraction_parent(name: str):
    """False = không phải điểm tham quan (giữ nguyên). Ngược lại trả về tên thành phố cha (str) hoặc None
    (= gộp vào điểm đứng trước)."""
    if not name:
        return False
    t, k = _types(), match_key(name)
    info = t.get("_by_key", {}).get(k)
    if info is not None:                        # tên chuẩn trong gazetteer: theo nhãn đã gắn
        if info.get("loai") != "diem_tham_quan":
            return False
        return vi_canonical(info["thuoc"]) if info.get("thuoc") else None
    if k in t.get("_rieng", set()):
        return False
    base = name.split("(")[0].strip()
    if not ((t.get("_kw") and t["_kw"].search(base)) or (t.get("_in") and t["_in"].search(base))):
        return False
    m = re.search(r"\(([^()]*)\)\s*$", name)       # "Bà Nà Hills (Đà Nẵng)" -> cha là Đà Nẵng nếu đó là thành phố
    if m:
        par = vi_canonical(m.group(1))
        info2 = t.get("_by_key", {}).get(match_key(par))
        if info2 is not None and info2.get("loai") == "thanh_pho" or (info2 or {}).get("loai") == "diem_den_rieng":
            return par
    return None


def _ns(s: str) -> str:
    # bỏ mã ⟦Cn⟧ đầy đủ, rồi bỏ cả dấu ⟦ ⟧ lẻ mà mô hình đôi khi chép sót vào câu trích
    return re.sub(r"\s+|[⟦⟧]", "", strip_marks(s or ""))


def _known_vi() -> set[str]:
    from app.services.normalizer import gazetteer
    return set(gazetteer().values())


def check_evidence(ev: str, body_ns: str, names: set[str]) -> tuple[str, float]:
    e = _ns(ev)
    if not e:
        return "trong", 0.0
    if e in body_ns:
        return "khop", 1.0
    if _T2S:                                    # mô hình đôi khi chép câu phồn thể thành giản thể (hoặc ngược lại)
        e2, b2 = _T2S(e), _T2S(body_ns)
        if e2 in b2:
            return "khop", 1.0
        e, body_ns = e2, b2
        names = {_T2S(n) for n in names}
    best = 0.0
    for nm in names:
        for i, m in enumerate(re.finditer(re.escape(nm), body_ns)):
            if i >= 40:
                break
            pad = 2 * len(e) + 20               # cửa sổ đủ rộng cho câu trích bị mô hình rút gọn ở giữa
            win = body_ns[max(0, m.start() - pad): m.end() + pad]
            sm = SequenceMatcher(None, e, win, autojunk=False)
            best = max(best, sum(b.size for b in sm.get_matching_blocks()) / len(e))
    return ("gan_dung" if best >= EVIDENCE_MIN_SIM else "khong_khop"), round(best, 3)


def _names_for(name_zh: str, canon: str | None) -> set[str]:
    s = {name_zh} if name_zh else set()
    if canon:
        s |= set(reverse_aliases().get(match_key(canon), []))
    return {x for x in s if x}


# Giữa hai tên trong một dòng chặng đi: "从X飞Y", "X飞往Y", "X —— Y", "X（20:00）—— Y", "X-Y", "X至Y", "X到Y"
LEG_GAP = re.compile(r"^\s*(（[^）]{0,12}）|\([^)]{0,12}\))?\s*(飞往|飞到|飞抵|飞|——|—|－|-|至|到)\s*$")


def find_missing_origin(body: str, mentions: list[Mention], labels: dict, ten_viet: dict, kept: list[dict]) -> dict | None:
    """Lớp kiểm tra 2 (bản 7.1): lộ trình bỏ sót nơi xuất phát dù bài ghi rõ chặng đầu "X飞Y".
    Điều kiện chặt: Y = điểm đầu lộ trình; X là thành phố có trong gazetteer, khác Y, đã được AI gán D/Q;
    lần nhắc X–Y đứng TRƯỚC điểm lộ trình thứ hai; X là ĐIỂM MỞ ĐẦU của chuỗi chặng (không đứng giữa "A-X-Y",
    vì đó có thể là chặng về của một dòng lộ trình đầy đủ); câu không có từ loại trừ; X chưa đứng đầu lộ trình."""
    if not kept:
        return None
    first = match_key(kept[0]["name_vi"])
    later = [n["pos"] for n in kept if n["pos"] is not None and match_key(n["name_vi"]) != first]
    limit = min(later) if later else len(body)
    ms = sorted(mentions, key=lambda m: m.start)
    for i, (a, b) in enumerate(zip(ms, ms[1:])):
        if a.start >= limit:
            break
        if i > 0 and LEG_GAP.match(strip_marks(body[ms[i - 1].end:a.start])):   # X đứng giữa chuỗi chặng
            continue
        ca, cb = a.canon or ten_viet.get(a.name), b.canon or ten_viet.get(b.name)
        if not ca or not cb or match_key(cb) != first or match_key(ca) == first:
            continue
        if labels.get(a.name) not in VISIT or not LEG_GAP.match(strip_marks(body[a.end:b.start])):
            continue
        s0 = max(body.rfind(c, 0, a.start) for c in "。！？\n") + 1
        if EXCL.search(_ns(body[s0:b.end])):
            continue
        return {"id": a.id, "name_zh": a.name, "name_vi": ca, "route_name": ca, "cap": "thanh_pho", "transit": False,
                "source": "kiem_tra_noi_xuat_phat", "label": labels.get(a.name),
                "evidence": strip_marks(body[a.start:b.end]), "ev_status": "khop", "ev_sim": 1.0,
                "flags": ["them_noi_xuat_phat"], "auto_dropped": False, "pos": a.start}
    return None


def verify(body: str, mentions: list[Mention], data: dict) -> dict:
    """data: kết quả đã gộp {co_lo_trinh, ly_do, nhan, bo_sung, ten_viet, lo_trinh}."""
    body_ns = _ns(body)
    by_id = {m.id: m for m in mentions}
    bo = {b.get("id"): b for b in data.get("bo_sung", []) if isinstance(b, dict)}
    labels, ten_viet = data.get("nhan", {}), data.get("ten_viet", {})
    nodes, post_flags = [], []

    for it in data.get("lo_trinh", []):
        iid = str(it.get("id", "")).strip()
        loai = str(it.get("loai", "D")).strip().upper()[:1] or "D"
        flags = []
        if iid in by_id:
            m = by_id[iid]
            name_zh, canon, lab, src, pos = m.name, m.canon or ten_viet.get(m.name), labels.get(m.name), "luoi", m.start
            if lab not in VISIT:
                flags.append("mau_thuan_nhan")
        elif iid in bo:
            b = bo[iid]
            name_zh = str(b.get("ten_trung", "")).strip()
            canon = canon_of(name_zh) or str(b.get("ten_viet", "")).strip() or None
            lab, src, pos = str(b.get("nhan", "D")).upper()[:1], "bo_sung", None
        else:
            nodes.append({"id": iid, "name_zh": "", "name_vi": "", "transit": False, "source": "?",
                          "evidence": it.get("bang_chung", ""), "ev_status": "khong_khop", "ev_sim": 0.0,
                          "flags": ["ma_khong_ton_tai"], "auto_dropped": True, "pos": None})
            continue
        if not canon:
            flags.append("thieu_ten_viet")
        names = _names_for(name_zh, canon)
        ev = str(it.get("bang_chung", ""))
        st, sim = check_evidence(ev, body_ns, names)
        if st != "khop" and st != "gan_dung":
            flags.append("nghi_bia")
        if src == "luoi" and names and not any(_ns(n) in _ns(ev) for n in names):
            flags.append("bang_chung_khong_chua_ten")
        if EXCL.search(_ns(ev)):
            flags.append("tu_khoa_loai_tru")
        # Điểm BỔ SUNG (mã N): tên thành phố có thể không nằm trong bài (vd suy từ tên sân bay "萧山机场" -> Hàng Châu,
        # hay tên viết chữ Latin "Lanha Bay"), nên chỉ đòi câu trích có thật trong bài; không đòi tên Trung xuất hiện.
        if src == "luoi" and names and not any(_ns(n) in body_ns for n in names):
            flags.append("bia_chac_chan")
        if src == "bo_sung" and names and not any(_ns(n) in body_ns for n in names):
            flags.append("bo_sung_ten_suy_ra")
        cap = str(it.get("cap") or "").strip()
        thuoc = vi_canonical(str(it.get("thuoc") or ""))
        # Điểm cấp thành phố: nếu tên mô hình viết KHÔNG phải tên chuẩn nào (vd "Áo Môn", hay tên tỉnh "Lạng Sơn")
        # mà mã C của nó có tên chuẩn (tên mô hình đã thấy trong ngoặc vuông) -> dùng tên chuẩn. Nếu mô hình ghi một
        # thành phố chuẩn KHÁC (mượn nhầm mã) thì vẫn tin 'thuoc'.
        if (thuoc and cap != "diem_trong_thanh_pho" and src == "luoi" and m.canon
                and thuoc not in _known_vi() and match_key(thuoc) != match_key(m.canon)):
            flags.append("doi_ve_ten_chuan")
            thuoc = m.canon
        if thuoc and cap == "thanh_pho" and src == "luoi" and m.canon and match_key(m.canon) != match_key(thuoc):
            flags.append("ma_lech_thuoc")
        dropped = any(f in DROP_FLAGS for f in flags)
        nodes.append({"id": iid, "name_zh": name_zh, "name_vi": thuoc or canon or name_zh, "route_name": thuoc or None,
                      "cap": cap, "transit": loai == "Q",
                      "source": src, "label": lab, "evidence": ev, "ev_status": st, "ev_sim": sim,
                      "flags": flags, "auto_dropped": dropped, "pos": pos})

    # --- 'thuoc' không phải thành phố -> gộp vào thành phố hợp lệ đứng trước (không có thì loại)
    last_city = None
    for n in nodes:
        if n["auto_dropped"]:
            continue
        if n.get("route_name") and NOT_CITY.search(n["route_name"]):
            n["flags"].append("thuoc_khong_phai_thanh_pho")
            if last_city:
                n["name_vi"] = n["route_name"] = last_city
            else:
                n["auto_dropped"] = True
            continue
        last_city = n.get("route_name") or n["name_vi"] or last_city

    # --- cửa khẩu: "凭祥友谊关" -> Bằng Tường chỉ là địa chỉ của cửa khẩu Hữu Nghị Quan, không phải một điểm riêng
    for n in nodes:
        if (not n["auto_dropped"] and match_key(n.get("route_name") or n["name_vi"] or "") == "bằng tường"
                and re.search("友谊关|友誼關", _ns(n.get("evidence", "")))):
            n["flags"].append("bo_ten_dia_chi_cua_khau")
            n["auto_dropped"] = True

    # --- điểm tham quan (nhãn trong data/place_types.json, hoặc tên mã N bắt đầu bằng từ khóa như đèo/thác/hang/
    #     địa đạo/vịnh…) -> gộp vào thành phố nó thuộc về, không có thì vào điểm đứng trước
    last_city = None
    for n in nodes:
        if n["auto_dropped"]:
            continue
        name = n.get("route_name") or n["name_vi"] or ""
        parent = attraction_parent(name)
        if parent is not False:
            target = parent or last_city
            n["flags"].append("gop_diem_tham_quan")
            if target:
                n["name_vi"] = n["route_name"] = target
            else:
                n["flags"].append("gop_khong_co_diem_truoc")
                continue
        last_city = n.get("route_name") or n["name_vi"] or last_city

    # --- mức bài
    names_all = {m.name for m in mentions}
    missing = sorted(n for n in names_all if n not in labels)
    if missing:
        post_flags.append("thieu_nhan")
    in_route = {match_key(n["name_vi"]) for n in nodes if n["name_vi"]} | {n["name_zh"] for n in nodes}
    canon_by_name = {m.name: (m.canon or ten_viet.get(m.name)) for m in mentions}
    dq_out = sorted(n for n in names_all if labels.get(n) in VISIT and n not in in_route
                    and not (canon_by_name.get(n) and match_key(canon_by_name[n]) in in_route))
    if dq_out:
        post_flags.append("nhan_DQ_ngoai_lo_trinh")
    has = bool(data.get("co_lo_trinh"))
    kept = [n for n in nodes if not n["auto_dropped"]]
    origin = find_missing_origin(body, mentions, labels, ten_viet, kept)
    if origin:
        nodes.insert(0, origin)
        kept.insert(0, origin)
        post_flags.append("them_noi_xuat_phat")
    if has != bool(kept):
        post_flags.append("mau_thuan_co_lo_trinh")
    # --- sót LẦN QUAY LẠI: tên đã có nhãn D/Q và đã nằm trong lộ trình, nhưng có một lần nhắc về sau,
    #     đứng ngay sau động từ di chuyển (回到 / 飞回 / 抵达…), mà giữa lần dùng cuối và lần nhắc đó
    #     lộ trình đã đi sang nơi khác -> rất có thể là một lần quay lại bị bỏ sót.
    used = {n["id"] for n in kept}
    route_pos = [(n["pos"], match_key(n["name_vi"])) for n in kept if n["pos"] is not None]
    last_route_pos = max((p for p, _ in route_pos), default=-1)
    suspects = []
    for m in mentions:
        canon = m.canon or ten_viet.get(m.name)
        if m.id in used or labels.get(m.name) not in VISIT or not canon:
            continue
        key = match_key(canon)
        same = [p for p, k in route_pos if k == key and p < m.start]
        if not same:
            continue
        last = max(same)
        moved_away = any(last < p < m.start and k != key for p, k in route_pos)
        later_same = any(p > m.start and k == key for p, k in route_pos)
        if not moved_away or later_same:
            continue
        pre = strip_marks(body[max(0, m.start - 8): m.start])
        level = "manh" if RETURN_STRONG.search(pre) else \
            "goi_y" if (MOVE_WEAK.search(pre) and m.start > last_route_pos) else None
        if level:
            suspects.append({"id": m.id, "ten": m.name, "muc": level,
                             "ngu_canh": strip_marks(body[max(0, m.start - 25): m.end + 15])})
    if any(x["muc"] == "manh" for x in suspects):
        post_flags.append("co_the_sot_lan_quay_lai")          # bắt buộc người duyệt
    elif suspects:
        post_flags.append("goi_y_lan_quay_lai")               # chỉ để tham khảo

    pos = [n["pos"] for n in kept if n["pos"] is not None]
    if any(b < a for a, b in zip(pos, pos[1:])):
        post_flags.append("thu_tu_khac_vi_tri")          # chỉ để thông tin: bài có thể kể không theo thời gian

    needs_review = any(f in REVIEW_FLAGS for n in nodes for f in n["flags"]) or any(f in REVIEW_FLAGS for f in post_flags)
    return {
        "nodes": nodes,
        "route": nodes_to_route(kept) if has or kept else "",
        "route_raw": nodes_to_route(nodes),
        "has_trajectory": has and bool(kept),
        "missing_labels": missing,
        "missing_ratio": round(len(missing) / len(names_all), 3) if names_all else 0.0,
        "dq_outside_route": dq_out,
        "suspected_returns": suspects,
        "post_flags": post_flags,
        "needs_review": needs_review,
    }
