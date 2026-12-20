"""Làm sạch bài du ký Mafengwo trước khi gửi cho mô hình.

Bỏ thanh điều hướng, chân trang, khung bình luận của trang web để giảm token và nhiễu.
Bài Polak & Morgan (2024) cho thấy đưa văn bản thừa vào làm precision giảm,
và bài xạ hình xương (Sci Rep 2026) thấy câu lệnh quá dài khiến mô hình bỏ qua chỉ dẫn.
"""
import re
from pathlib import Path

# Dòng điều hướng ở đầu trang (so khớp nguyên dòng)
NAV_LINES = {
    "首页目的地", "首页", "目的地", "去旅行", "订酒店", "社区", "马蜂窝用户的窝消息",
    "已打卡", "打卡", "顶", "Beta", "used queries", "•", "确定",
}
# Dấu hiệu bắt đầu chân trang / khu bình luận: cắt từ đây trở đi
FOOTER_MARKERS = [
    "旅行服务\n", "旅游之前，先上马蜂窝", "© 20", "马蜂窝客服", "举牌子金币",
    "发表回复", "• 旅行相关", "违法和不良信息举报",
    # Khối "bài liên quan" chứa tên địa điểm của bài KHÁC -> rất dễ gây nhiễu, phải cắt
    "相关目的地：", "相关游记", "旅行必带的好物清单", "马蜂窝旅游网\n中国年轻一代",
]


def clean_text(raw: str) -> str:
    text = raw.replace("\r\n", "\n")
    # Cắt chân trang: lấy dấu hiệu xuất hiện sớm nhất nhưng nằm ở nửa sau của bài
    half = len(text) * 0.4
    cuts = [p for m in FOOTER_MARKERS if (p := text.find(m)) > half]
    if cuts:
        text = text[: min(cuts)]

    lines = []
    for line in text.split("\n"):
        s = line.strip()
        if not s or s in NAV_LINES:
            continue
        if s.startswith(("post_id:", "tac_gia_id:", "Đường dẫn :")):
            continue
        if s.startswith("View :"):
            # Ở định dạng thứ hai, toàn bộ thân bài nằm trên dòng "View :", phía trước là khối
            # "相关目的地 / 相关游记" (tên bài khác, nhiều địa danh gây nhiễu) -> bỏ đến "不再显示"
            k = s.find("不再显示")
            s = s[k + len("不再显示"):].strip() if k >= 0 else s[len("View :"):].strip()
            if not s or s.startswith("相关目的地"):
                continue
        if re.fullmatch(r"[\d\s/.,]+", s):          # dòng chỉ có số (lượt thích, lượt xem)
            continue
        if re.fullmatch(r"\d+(分享|收藏)", s):
            continue
        lines.append(s)
    # Tiêu đề "### …" mà ngay sau nó không có nội dung (dòng kế tiếp lại là tiêu đề, là chân trang,
    # hoặc hết bài) là tiêu đề rỗng – thường là tên các album ảnh Mafengwo liệt kê ở cuối bài,
    # không phải nội dung kể chuyện -> bỏ.
    def _empty_heading(i: int) -> bool:
        if not lines[i].startswith("###"):
            return False
        nxt = lines[i + 1] if i + 1 < len(lines) else ""
        return not nxt or nxt.startswith("###") or nxt.startswith(INLINE_FOOTER)
    lines = [l for i, l in enumerate(lines) if not _empty_heading(i)]
    return "\n".join(lines)


def load_post(path: Path) -> str:
    return clean_text(path.read_text(encoding="utf-8", errors="replace"))


# =====================================================================================
# Quy trình V2: tách phần đầu bài (siêu dữ liệu) và thân bài, ghép các dòng bị tách
# =====================================================================================
from dataclasses import dataclass, field as _field

HEADER_PREFIXES = ("Tiêu đề", "Tác giả", "Level", "Ngày đăng", "Follow", "Share", "View",
                   "Thời gian khởi hành", "Thời gian chuyến đi", "Người :", "Chi phí", "Mục lục", "Nội Dung")
META_KEYS = ("出发时间", "出行天数", "人物", "人均费用")
JUNK_LINES = {"去看看>", "不再显示", "----", "。", "，"}
META_RE = {"出发时间": r"出发时间\s*/\s*([\d\-./]+)", "出行天数": r"出行天数\s*/\s*(\d+\s*天)",
           "人物": r"人物\s*/\s*(.{1,8}?)(?=人均费用|\s|$)", "人均费用": r"人均费用\s*/\s*([\dA-Za-z.,]+)"}
# Chân trang dính liền trong cùng một dòng (định dạng thứ ba): cắt từ đây trở đi
INLINE_FOOTER = ("获得积分 发表游记", "本篇游记共含", "举报 关于举牌", "回复游记 小蚂小蜂")


def _meta_and_rest(s: str, meta: dict) -> str:
    """Đọc các trường siêu dữ liệu trong một dòng; trả về phần còn lại (nếu thân bài dính chung dòng)."""
    end = 0
    for k, rx in META_RE.items():
        m = re.search(rx, s)
        if m:
            meta.setdefault(k, m.group(1).strip())
            end = max(end, m.end())
    return s[end:].strip() if end else ""
SENT_END = "。！？!?…"


def _is_cjk(ch: str) -> bool:
    return "\u2e80" <= ch <= "\u9fff" or "\uff00" <= ch <= "\uffef" or "\u3000" <= ch <= "\u303f"


def flatten(lines: list[str]) -> str:
    """Ghép lại các dòng bị trang web tách ra (tên địa danh là liên kết nên nằm riêng một dòng,
    có khi tách cả giữa một từ: "和美" / "奈只有汽车"). Giữa hai ký tự Hán thì nối liền;
    sau dấu kết câu thì xuống dòng; còn lại thì thêm một dấu cách."""
    out = ""
    for ln in lines:
        if not out:
            out = ln
            continue
        a, b = out[-1], ln[0]
        if a in SENT_END:
            out += "\n" + ln
        elif _is_cjk(a) or _is_cjk(b):
            out += ln
        else:
            out += " " + ln
    return out


@dataclass
class PostDoc:
    post_id: str
    title: str = ""
    date: str = ""
    author_id: str = ""
    meta: dict = _field(default_factory=dict)   # 出发时间, 出行天数, 人物, 人均费用
    body: str = ""                               # thân bài đã ghép dòng; mọi vị trí ký tự tính trên chuỗi này
    raw_chars: int = 0
    clean_chars: int = 0
    declared_chars: int = 0                      # số chữ Mafengwo ghi "本篇游记共含N个文字" (0 = không có)

    @property
    def truncated(self) -> bool:
        """Bài bị cắt cụt khi thu thập: số chữ Hán còn lại < 60% số chữ Mafengwo công bố.
        Đây là phép đo trên chính dữ liệu, không phải danh sách viết tay; AI không thể tự biết phần bị mất."""
        return bool(self.declared_chars) and self.han < 0.6 * self.declared_chars

    @property
    def han(self) -> int:
        return sum(1 for ch in self.body if "一" <= ch <= "鿿")

    def header_text(self) -> str:
        parts = [f"标题：{self.title}"] if self.title else []
        parts += [f"{k}：{v}" for k, v in self.meta.items() if v]
        return "\n".join(parts)


def prepare(raw: str, post_id: str = "") -> PostDoc:
    """Đọc một tệp bài thô thành PostDoc. Dòng 'Tác giả' (có quê tác giả) KHÔNG đưa vào thân bài
    để không thành ứng viên địa danh; điểm xuất phát chỉ được tính khi thân bài có nói."""
    doc = PostDoc(post_id=post_id, raw_chars=len(raw))
    m = re.search(r"本篇游记共含\s*(\d+)\s*个文字", raw)
    doc.declared_chars = int(m.group(1)) if m else 0
    for ln in raw.replace("\r\n", "\n").split("\n"):
        s = ln.strip()
        if s.startswith("post_id:") and not doc.post_id:
            m = re.search(r"/i/(\d+)", s)
            doc.post_id = m.group(1) if m else s.split(":", 1)[1].strip()
        elif s.startswith("tac_gia_id:"):
            m = re.search(r"/u/(\d+)", s)
            doc.author_id = m.group(1) if m else ""
    text = clean_text(raw)
    body_lines, in_toc = [], False
    for s in text.split("\n"):
        if s.startswith("Tiêu đề"):
            doc.title = s.split(":", 1)[-1].strip()
            continue
        if s.startswith("Ngày đăng"):
            m = re.search(r"\d{4}-\d{2}-\d{2}(?: \d{2}:\d{2})?", s)
            doc.date = m.group(0) if m else ""
            continue
        if s.startswith("Mục lục"):
            in_toc = True
            continue
        if s.startswith("Nội Dung"):
            in_toc = False
            continue
        if s.startswith(HEADER_PREFIXES):
            rest = _meta_and_rest(s, doc.meta)
            if len(rest) > 100:                 # định dạng thứ ba: thân bài nằm chung dòng với siêu dữ liệu
                body_lines.append(rest)
            continue
        if in_toc:
            continue
        if s in JUNK_LINES:
            continue
        if any(s.lstrip("• ").startswith(k) for k in META_KEYS):
            rest = _meta_and_rest(s, doc.meta)
            if len(rest) > 100:
                body_lines.append(rest)
            continue
        body_lines.append(s)
    body = flatten(body_lines)
    cuts = [p for mk in INLINE_FOOTER if (p := body.find(mk)) > len(body) * 0.4]
    doc.body = body[: min(cuts)].rstrip() if cuts else body
    doc.clean_chars = len(doc.body)
    return doc


def load_doc(path: Path) -> PostDoc:
    return prepare(path.read_text(encoding="utf-8", errors="replace"), path.stem)
