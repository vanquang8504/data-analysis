"""Prompt V2 – BẢN CHỐT 8.4 (= 8.2 + bỏ mục mẹo, ngày đầu là mốc). Đã chạy dev 2 lần: F1 0,996 / 0,989 (kèm lưới an toàn NOT_CITY): một lần gọi, ứng viên đánh dấu ⟦Cn⟧ ngay trong văn bản,
bắt buộc gán nhãn đủ; mỗi điểm lộ trình có 'cap' và 'thuoc' (AI tự quy điểm tham quan / sân bay về thành phố);
KHÔNG suy luận cửa khẩu; đầu ra theo JSON Schema chặt (SCHEMA) khi nhà cung cấp hỗ trợ Structured Outputs.

Cấu trúc 7 phần (Li Wen và cs. 2026). Nội dung codebook dùng chung cho người và máy
(Gilardi và cs. 2023; Halterman & Keith 2025). Ba biến thể a/b/c CHỈ khác cách trình bày, không khác
nội dung, dùng cho kiểm định độ bền vững (Sclar và cs. 2024). Ví dụ là đoạn văn tự viết, không lấy
từ 230 bài vàng để tránh rò rỉ đáp án. Các quy tắc là quy tắc chung, không vá theo từng bài.
"""
import hashlib

LABELS = [('D',
  'đã đến: tác giả có mặt thực tế trong chuyến đi đang kể (tham quan, lưu trú, ăn uống, đi qua sân bay/ga của thành phố đó); kể cả nơi xuất phát / nơi về nếu bài nêu tên, và chặng kế tiếp đã nói rõ '
  'của chính chuyến này. Tác giả có mặt ở một điểm tham quan, đảo, khu vui chơi, sân bay, ga… thì cũng gán D (hoặc Q) và đưa vào lộ trình với cap = "diem_trong_thanh_pho", thuoc = thành phố của nó'),
 ('Q', 'quá cảnh / trung chuyển CÓ dừng: đổi máy bay, chờ xe, qua cửa khẩu, ngủ lại một đêm để đi tiếp'),
 ('X', 'đi ngang qua trên đường, không dừng lại'),
 ('N', 'chỉ nhắc tới, giới thiệu, chỉ đường – tác giả KHÔNG có mặt ở đó trong chuyến này'),
 ('P', 'dự định, muốn đi, hoặc định đi nhưng cuối cùng không đi'),
 ('H', 'hồi tưởng một chuyến đi khác, không thuộc chuyến này'),
 ('S', 'so sánh (像…一样, 比…)'),
 ('M', 'nằm trong tên món ăn, khách sạn, cửa hàng, công ty (北京烤鸭, 上海饭店)'),
 ('K',
  'không phải địa danh, hoặc quá rộng (quốc gia, tỉnh, vùng); kể cả TỪ CHUNG CHUNG không phải tên riêng (xe buýt, nhà ga số 1, sân bay quốc tế, tầng 4, khách sạn, bến tàu…) – luôn là K dù tác giả có '
  'mặt ở đó')]

TOPIC = 'Trích lộ trình di chuyển (chuỗi điểm đến có thứ tự) từ bài du ký tiếng Trung trên Mafengwo (马蜂窝) về Việt Nam.'
ROLE = 'Bạn là người mã hoá dữ liệu địa lý du lịch, làm đúng theo bộ quy tắc (codebook) dưới đây, đọc thông thạo tiếng Trung và biết tên địa danh Việt Nam, Trung Quốc bằng tiếng Việt.'
DESCRIPTION = ['Mỗi lần văn bản nhắc tới một địa danh có thể quan trọng đã được đánh dấu ngay trước tên bằng mã ⟦Cn⟧ (ví dụ ⟦C12⟧会安). Danh sách ứng viên ở cuối gom theo tên.',
 'Điểm lộ trình là nơi tác giả CÓ MẶT THỰC TẾ trong chuyến đi đang kể, ở cấp thành phố / thị trấn / điểm đến lớn. Điểm tham quan bên trong một thành phố gộp vào thành phố đó (巴拿山 thuộc Đà Nẵng, 范五老街 '
 'thuộc TP. Hồ Chí Minh); điểm đến lớn nằm ngoài thành phố và được đi riêng là một điểm riêng (下龙湾, 美山, 占婆岛, 美奈).',
 'Thứ tự là thứ tự THỜI GIAN thực tế, không phải thứ tự xuất hiện trong bài. Quay lại một nơi thì ghi thêm một lần. Không ghi hai lần liền nhau cùng một điểm.',
 'Tên tiếng Việt theo quy ước: thành phố lớn của Việt Nam ghi tên trơn (Hà Nội, Đà Nẵng, TP. Hồ Chí Minh, Hải Phòng, Cần Thơ); điểm khác ở Việt Nam ghi kèm tỉnh trong ngoặc (Nha Trang (Khánh Hòa), '
 'Hội An (Quảng Nam)); thành phố Trung Quốc ghi âm Hán Việt (Quảng Châu, Nam Ninh, Thâm Quyến); nước khác ghi kèm tên nước (Siem Reap (Campuchia)).']
INSTRUCTIONS = ['Chỉ dùng thông tin có trong bài. Không suy đoán, không thêm nơi bài không nhắc tới.',
 'Gán ĐÚNG MỘT nhãn cho MỖI TÊN trong danh sách ứng viên (không bỏ sót tên nào). Một tên có nhiều lần nhắc thì lấy nhãn mạnh nhất: có ít nhất một lần đã đến thì gán D.',
 "Lộ trình: liệt kê theo thứ tự thời gian các lần đến (nhãn D hoặc Q), mỗi phần tử dùng MÃ của đúng lần nhắc mô tả việc đến nơi đó (ví dụ C12); mã đó PHẢI là mã của chính nơi ghi trong 'thuoc' hoặc "
 'của một điểm thuộc nơi đó – không mượn mã của nơi khác đứng cạnh trong câu, kèm câu trích NGUYÊN VĂN ngắn (tối đa 40 chữ, chép đúng từng chữ trong bài, bỏ mã ⟦…⟧, PHẢI chứa tên địa danh; giữ '
 'nguyên chữ phồn thể/giản thể đúng như trong bài, không tự đổi). Mọi thành phố tác giả THỰC SỰ ĐẶT CHÂN TỚI đều phải có mặt, kể cả khi chỉ xuống máy bay, tàu, xe rồi đi tiếp ngay sang nơi khác mà '
 'không ngủ lại (vd bay tới sân bay thành phố A rồi đi xe thẳng về thị trấn B ngủ → ghi A với loai = "Q", rồi B). Đọc kỹ từng chặng \'A飞B\', \'A到B\', \'A—B\': điểm đến của chặng là nơi tác giả có '
 'mặt.',
 'CẤP ĐỊA DANH – mỗi phần tử lộ trình (kể cả N…, S…) PHẢI có thêm 2 trường: \'cap\' = "thanh_pho" (thành phố/thị trấn), "diem_den_rieng" (điểm đến du lịch có tên riêng mà khách coi là một nơi đến, '
 'thường ở tỉnh/thành khác hoặc ở xa: Vịnh Hạ Long, Vịnh Lan Hạ, Mũi Né, Sa Pa, Phú Quốc, Cát Bà, Mỹ Sơn…) hoặc "diem_trong_thanh_pho" (điểm tham quan, đảo nhỏ, khu vui chơi, núi, tour, bãi biển, '
 "sân bay, ga… thuộc một thành phố và đi về trong ngày: chùa Thiên Mụ, đảo Hòn Mun, khu vui chơi Suối Tiên, bãi Bãi Cháy, Cầu Vàng…); 'thuoc' = tên tiếng Việt chuẩn của THÀNH PHỐ hoặc ĐIỂM ĐẾN mà "
 "điểm đó thuộc về (với thanh_pho/diem_den_rieng thì 'thuoc' là chính nó). Hãy dùng hiểu biết địa lý của bạn để xác định 'thuoc'; không chắc thì chọn thành phố gần nhất mà bài nhắc tới. SÂN BAY, GA, "
 "BẾN XE luôn là diem_trong_thanh_pho, 'thuoc' = thành phố mà tác giả bay/đi TỪ đó hoặc ĐẾN đó (thành phố sân bay phục vụ), KHÔNG theo địa giới hành chính nơi sân bay nằm. CHỌN cap THEO 3 VẾ: (a) "
 'đảo, bãi biển, khu nghỉ dưỡng, khu vui chơi nằm TRONG địa giới một thành phố → luôn diem_trong_thanh_pho của thành phố đó, kể cả khi tác giả ngủ lại ở đó; (b) nơi NGOÀI thành phố mà tác giả NGỦ '
 "LẠI, hoặc là ĐIỂM ĐẾN CHÍNH của một ngày / một chặng (có ngày hay mục riêng trong bài, có trong dòng lịch trình, có tour 'X一日游' mang tên nó) → diem_den_rieng hoặc thanh_pho, là một điểm riêng; (c) "
 'nơi chỉ GHÉ NGẮM DỌC ĐƯỜNG trong một chuyến xe máy, một tour, một lần lên bờ từ tàu (đèo, vịnh, làng, bãi dọc đường) → diem_trong_thanh_pho của thành phố xuất phát chuyến đó. Vế (c) CHỈ áp dụng '
 'cho đèo, vịnh, làng, bãi, đảo, cảnh quan; một THÀNH PHỐ / THỊ TRẤN / PHỐ CỔ khác (có tên trong ngoặc vuông là thành phố) thì LUÔN là thanh_pho riêng, kể cả khi chỉ ghé trong một tour nửa ngày. '
 "'thuoc' KHÔNG được là tên tỉnh, vùng hay quốc gia; cửa khẩu có tên riêng ghi dạng 'Tên cửa khẩu (tỉnh/thành phố)'. Nếu nơi đó có tên tiếng Việt trong NGOẶC VUÔNG ở danh sách ứng viên thì 'thuoc' "
 'PHẢI chép ĐÚNG tên đó (không dịch lại, không đổi cách viết); chỉ tự đặt tên khi nơi đó không có trong danh sách.',
 'NƠI XUẤT PHÁT VÀ NƠI VỀ: nếu bài nêu tên nơi tác giả bắt đầu chuyến đi (从X出发, X飞Y, 从X坐…到Y, 订X往返Y的机票…) thì nơi đó PHẢI đứng ĐẦU lộ trình (kể cả khi bài chỉ nhắc nó qua sân bay, vd 黄花机场 → Trường '
 'Sa). Nơi về đặt CUỐI lộ trình nếu bài nêu tên (回X, Y飞X, vé khứ hồi X往返Y → về X). Thành phố mà tác giả chỉ ở sân bay để chờ chuyển máy bay → loai = "Q". Nếu bài có mục lịch trình / danh sách chặng '
 '(行程, 路线, 具体行程, dòng chuyến bay X—Y, X飞Y…), hãy dùng nó làm khung: điểm đi của chặng ĐẦU TIÊN là nơi xuất phát, điểm đến của chặng CUỐI là nơi về. Câu kể việc xảy ra TRƯỚC chuyến đi (đi công tác, '
 'đang sống, đã ở sẵn tại X…) KHÔNG phải nơi xuất phát. Nếu nơi xuất phát hoặc nơi về chỉ được nhắc qua tên SÂN BAY, GA, BẾN TÀU, CẢNG (vd 白云机场, 北京西站, 北海港…) thì vẫn PHẢI đặt THÀNH PHỐ của nó ở đầu '
 'hoặc cuối lộ trình (bổ sung bằng mã N nếu thành phố đó chưa có trong danh sách). NGOẠI LỆ về tên rộng: nếu nơi xuất phát hoặc nơi về CHỈ được nêu bằng tên vùng hoặc quốc gia (vd 从日本飞河内, 从韩国出发) thì '
 'vẫn ghi tên đó vào đầu / cuối lộ trình, cap = "thanh_pho", \'thuoc\' = tên tiếng Việt của vùng / quốc gia (Nhật Bản, Hàn Quốc…). Ngoại lệ này chỉ dùng cho nơi xuất phát / nơi về khi bài không nêu '
 'thành phố nào cụ thể hơn.',
 "MỖI NƠI MỘT PHẦN TỬ: một nơi trong cùng một lần đến chỉ ghi một phần tử lộ trình. Không vừa dùng mã C vừa bổ sung mã N cho cùng một nơi; không ghi cùng một nơi hai lần với 'cap' khác nhau.",
 'KHÔNG PHẢI CHẶNG ĐI: địa danh chỉ xuất hiện trong câu so sánh (跟X不一样, 比X…), cảm thán, kể về nơi mình sống / quê nhà, hay mẹo chung không gắn với hành trình của chuyến này thì KHÔNG đưa vào lộ '
 'trình (gán S, N hoặc K). Nơi xuất phát / nơi về chỉ lấy khi bài nói rõ tác giả đi từ đó hoặc về đó trong chuyến này (kể cả qua dòng vé, dòng chi phí). Đặc biệt: địa danh chỉ có trong MỤC MẸO / '
 'KINH NGHIỆM CHUNG (小贴士, 攻略, 说说…那些事, cách làm thủ tục, cách đi lại nói chung) thì KHÔNG đưa vào lộ trình. MỐC NƠI XUẤT PHÁT: nếu bài kể theo ngày và NGÀY ĐẦU TIÊN được kể bắt đầu bằng một chặng rõ '
 "ràng (vd 'Day1：从X飞Y', '第一天…X飞往Y') thì nơi xuất phát là X, không lùi xa hơn bằng mục mẹo; dòng lịch trình hoặc dòng vé / chi phí nêu chặng TRƯỚC ngày đầu (vd 从A坐车到X, A飞X) thì vẫn được dùng.",
 "Nơi tác giả đã đến nhưng KHÔNG có trong danh sách ứng viên: thêm vào 'bo_sung' với mã N1, N2…, kèm tên Trung, tên Việt, nhãn và câu trích nguyên văn; có thể dùng mã N trong lộ trình. CHỈ bổ sung "
 'nơi ở cấp thành phố / thị trấn / điểm đến lớn đi riêng (vịnh, đảo, khu du lịch ngoài thành phố). Bãi biển, nhà thờ, chùa, chợ, phố, công viên, sân bay, ga… nằm trong một thành phố thì KHÔNG bổ '
 'sung: nếu thành phố đó đã có trong lộ trình thì bỏ qua; nếu chưa có thì bổ sung TÊN THÀNH PHỐ (kèm câu trích chứa tên điểm đó). Tên địa danh viết bằng CHỮ LATIN (tiếng Anh, tiếng Việt không dấu, '
 "vd 'Cat Ba', 'Sapa town') không được đánh dấu mã C; nếu tác giả có mặt ở đó thì PHẢI bổ sung bằng mã N như trên.",
 "Tên nào có ghi [cần tên Việt] mà bạn gán D hoặc Q thì cho tên tiếng Việt theo quy ước trong 'ten_viet'.",
 "Nếu bài KHÔNG mô tả một chuyến đi (bài hướng dẫn chung, cảm nhận, ký ức khi sống ở Việt Nam…) thì co_lo_trinh = false, lo_trinh rỗng, ghi lý do ngắn bằng tiếng Việt vào 'ly_do'; vẫn phải gán nhãn "
 'cho mọi tên.']
EXAMPLE_IN = 'Mã bài: VD-1\n标题：五天越南行\n正文：\n我们从⟦C1⟧广州飞到⟦C2⟧河内，在⟦C3⟧河内住了两晚，吃了一家叫⟦C4⟧西贡餐厅的粉。第三天坐车去⟦C5⟧下龙湾，晚上回⟦C6⟧河内。本来想去⟦C7⟧沙巴，没时间。最后从⟦C8⟧河内经⟦C9⟧南宁转车回⟦C10⟧广州。\n\nDanh sách ứng viên:\n广州 [Quảng Châu] – 2 lần: C1, C10\n河内 [Hà Nội] – 4 lần: C2 … C8\n西贡 [TP. Hồ Chí Minh] – 1 lần: C4\n下龙湾 [Vịnh Hạ Long (Quảng Ninh)] – 1 lần: C5\n沙巴 [Sa Pa (Lào Cai)] – 1 lần: C7\n南宁 [Nam Ninh] – 1 lần: C9'
EXAMPLE_OUT = '{\n "co_lo_trinh": true,\n "ly_do": "",\n "nhan": [\n  {\n   "ten": "广州",\n   "nhan": "D"\n  },\n  {\n   "ten": "河内",\n   "nhan": "D"\n  },\n  {\n   "ten": "西贡",\n   "nhan": "M"\n  },\n  {\n   "ten": "下龙湾",\n   "nhan": "D"\n  },\n  {\n   "ten": "沙巴",\n   "nhan": "P"\n  },\n  {\n   "ten": "南宁",\n   "nhan": "Q"\n  }\n ],\n "bo_sung": [],\n "ten_viet": [],\n "lo_trinh": [\n  {\n   "id": "C1",\n   "loai": "D",\n   "bang_chung": "我们从广州飞到河内",\n   "cap": "thanh_pho",\n   "thuoc": "Quảng Châu"\n  },\n  {\n   "id": "C2",\n   "loai": "D",\n   "bang_chung": "飞到河内，在河内住了两晚",\n   "cap": "thanh_pho",\n   "thuoc": "Hà Nội"\n  },\n  {\n   "id": "C5",\n   "loai": "D",\n   "bang_chung": "第三天坐车去下龙湾",\n   "cap": "diem_den_rieng",\n   "thuoc": "Vịnh Hạ Long (Quảng Ninh)"\n  },\n  {\n   "id": "C6",\n   "loai": "D",\n   "bang_chung": "晚上回河内",\n   "cap": "thanh_pho",\n   "thuoc": "Hà Nội"\n  },\n  {\n   "id": "C9",\n   "loai": "Q",\n   "bang_chung": "最后从河内经南宁转车回广州",\n   "cap": "thanh_pho",\n   "thuoc": "Nam Ninh"\n  },\n  {\n   "id": "C10",\n   "loai": "D",\n   "bang_chung": "南宁转车回广州",\n   "cap": "thanh_pho",\n   "thuoc": "Quảng Châu"\n  }\n ]\n}'
OUTPUT = 'Chỉ trả về MỘT đối tượng JSON hợp lệ, không thêm chữ nào khác, theo khuôn mẫu:\n{"co_lo_trinh": true/false, "ly_do": "",\n "nhan": [{"ten": "<tên trong danh sách>", "nhan": "<một trong D Q X N P H S M K>"}],\n "bo_sung": [{"id": "N1", "ten_trung": "", "ten_viet": "", "nhan": "D", "bang_chung": ""}],\n "ten_viet": [{"ten": "<tên cần tên Việt>", "ten_viet": "<tên tiếng Việt>"}],\n "lo_trinh": [{"id": "C12", "loai": "D hoặc Q", "bang_chung": "câu trích nguyên văn", "cap": "thanh_pho | diem_den_rieng | diem_trong_thanh_pho", "thuoc": "tên thành phố/điểm đến tiếng Việt"}]}\nNhắc lại: phải có nhãn cho MỌI tên trong danh sách; MỌI tên đã gán D hoặc Q phải xuất hiện trong lộ trình; câu trích phải chép đúng từng chữ trong bài và chứa tên địa danh; mỗi nơi chỉ một phần tử; mã id phải khớp với nơi ghi trong thuoc; sân bay/ga gộp vào thành phố tác giả đi/đến; từ chung chung (xe buýt, nhà ga…) là K; \'thuoc\' chép đúng tên trong ngoặc vuông nếu có, không dùng tên tỉnh; chọn cap theo 3 vế (trong thành phố / ngủ lại hoặc điểm đến chính / ghé dọc đường); nơi xuất phát chỉ nhắc qua sân bay, bến tàu vẫn phải ghi thành phố của nó; nơi xuất phát / nơi về chỉ có tên vùng, quốc gia thì ghi tên đó; thành phố chỉ đặt chân qua rồi đi tiếp ngay vẫn ghi với loai = "Q"; không lấy địa danh từ mục mẹo / kinh nghiệm chung; ngày đầu tiên được kể là mốc nơi xuất phát.'

# JSON Schema cho Structured Outputs (OpenAI response_format=json_schema): AI không thể sai tên trường / nhãn
SCHEMA = {'name': 'lo_trinh_bai_du_ky',
 'strict': True,
 'schema': {'type': 'object',
            'properties': {'co_lo_trinh': {'type': 'boolean'},
                           'ly_do': {'type': 'string'},
                           'nhan': {'type': 'array',
                                    'items': {'type': 'object',
                                              'properties': {'ten': {'type': 'string'}, 'nhan': {'type': 'string', 'enum': ['D', 'Q', 'X', 'N', 'P', 'H', 'S', 'M', 'K']}},
                                              'required': ['ten', 'nhan'],
                                              'additionalProperties': False}},
                           'bo_sung': {'type': 'array',
                                       'items': {'type': 'object',
                                                 'properties': {'id': {'type': 'string'},
                                                                'ten_trung': {'type': 'string'},
                                                                'ten_viet': {'type': 'string'},
                                                                'nhan': {'type': 'string', 'enum': ['D', 'Q']},
                                                                'bang_chung': {'type': 'string'}},
                                                 'required': ['id', 'ten_trung', 'ten_viet', 'nhan', 'bang_chung'],
                                                 'additionalProperties': False}},
                           'ten_viet': {'type': 'array',
                                        'items': {'type': 'object',
                                                  'properties': {'ten': {'type': 'string'}, 'ten_viet': {'type': 'string'}},
                                                  'required': ['ten', 'ten_viet'],
                                                  'additionalProperties': False}},
                           'lo_trinh': {'type': 'array',
                                        'items': {'type': 'object',
                                                  'properties': {'id': {'type': 'string'},
                                                                 'loai': {'type': 'string', 'enum': ['D', 'Q']},
                                                                 'bang_chung': {'type': 'string'},
                                                                 'cap': {'type': 'string', 'enum': ['thanh_pho', 'diem_den_rieng', 'diem_trong_thanh_pho']},
                                                                 'thuoc': {'type': 'string'}},
                                                  'required': ['id', 'loai', 'bang_chung', 'cap', 'thuoc'],
                                                  'additionalProperties': False}}},
            'required': ['co_lo_trinh', 'ly_do', 'nhan', 'bo_sung', 'ten_viet', 'lo_trinh'],
            'additionalProperties': False}}


def _labels_text(sep="- ") -> str:
    return "\n".join(f"{sep}{k}: {v}" for k, v in LABELS)


def _num(items) -> str:
    return "\n".join(f"{i}. {t}" for i, t in enumerate(items, 1))


def build_system(variant: str = "a") -> str:
    if variant == "a":      # chuẩn: tiêu đề markdown theo đúng thứ tự 7 phần
        return (f"# Chủ đề\n{TOPIC}\n\n# Vai trò\n{ROLE}\n\n# Mô tả\n{_num(DESCRIPTION)}\n\n"
                f"# Nhãn\n{_labels_text()}\n\n# Chỉ dẫn\n{_num(INSTRUCTIONS)}\n\n"
                f"# Ví dụ\nĐầu vào:\n{EXAMPLE_IN}\n\nĐầu ra:\n{EXAMPLE_OUT}\n\n# Đầu ra\n{OUTPUT}")
    if variant == "b":      # đảo thứ tự: khuôn đầu ra và nhãn lên đầu
        return (f"# Đầu ra\n{OUTPUT}\n\n# Nhãn\n{_labels_text()}\n\n# Chủ đề\n{TOPIC}\n\n# Vai trò\n{ROLE}\n\n"
                f"# Chỉ dẫn\n{_num(INSTRUCTIONS)}\n\n# Mô tả\n{_num(DESCRIPTION)}\n\n"
                f"# Ví dụ\nĐầu vào:\n{EXAMPLE_IN}\n\nĐầu ra:\n{EXAMPLE_OUT}")
    if variant == "c":      # văn bản thường, không markdown, gạch đầu dòng thay cho đánh số
        bl = lambda xs: "\n".join(f"* {x}" for x in xs)
        return (f"CHỦ ĐỀ: {TOPIC}\n----\nVAI TRÒ: {ROLE}\n----\nMÔ TẢ:\n{bl(DESCRIPTION)}\n----\n"
                f"NHÃN:\n{_labels_text('* ')}\n----\nCHỈ DẪN:\n{bl(INSTRUCTIONS)}\n----\n"
                f"VÍ DỤ — đầu vào:\n{EXAMPLE_IN}\nVÍ DỤ — đầu ra:\n{EXAMPLE_OUT}\n----\nĐẦU RA: {OUTPUT}")
    raise ValueError(f"Không có biến thể prompt '{variant}' (chọn a, b, c)")


USER_TEMPLATE = ("Mã bài: {post_id}{part}\n{header}\n正文：\n{marked}\n\n"
                 "{prev}Danh sách ứng viên:\n{cands}\n\nHãy trả về JSON.")

REPAIR_TEMPLATE = ("SỬA_NHÃN. Mã bài: {post_id}. Lần trả lời trước chưa gán nhãn cho các tên dưới đây. "
                   "Theo đúng bộ quy tắc, hãy gán MỘT nhãn (D Q X N P H S M K) cho từng tên, dựa vào các đoạn trích.\n\n"
                   "{items}\n\nChỉ trả về JSON: {{\"nhan\": [{{\"ten\": \"<tên>\", \"nhan\": \"<nhãn>\"}}], \"ten_viet\": []}}")


def build_user(post_id: str, header: str, marked: str, cands: str, part: str = "", prev_route: list[str] | None = None) -> str:
    prev = ""
    if prev_route:
        prev = ("Các điểm lộ trình đã có từ phần trước của bài (đừng lặp lại nếu đoạn này chỉ kể tiếp cùng nơi đó): "
                + " → ".join(prev_route) + "\n\n")
    return USER_TEMPLATE.format(post_id=post_id, part=part, header=header, marked=marked, prev=prev, cands=cands)


def prompt_hash(variant: str) -> str:
    """Mã băm của prompt (ghi vào manifest / bản đăng ký trước)."""
    h = hashlib.sha256((build_system(variant) + USER_TEMPLATE + REPAIR_TEMPLATE).encode("utf-8"))
    return h.hexdigest()[:16]
