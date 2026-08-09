"""纯标准库 QR 编码器（byte 模式，ECC 级别 M，version 1-40 自动选择）。

输出为"模块布尔矩阵"（list[list[bool]]，不含静区），由界面控件自绘。
实现要点：
- Reed-Solomon 纠错码（GF(256)，生成多项式逐次相乘）
- 8 种掩码 + 标准 penalty 评分选择最优掩码（也支持强制掩码，用于标准向量测试）
- 内嵌 ECC 级别 M 的纠错块结构表与校正图形位置表（ISO/IEC 18004）

验证策略：与成熟实现的输出逐模块比对 + ISO 标准向量回归测试。
"""

from __future__ import annotations

from typing import Optional

# --------------------------------------------------------------------------
# GF(256) 对数/指数表（本原多项式 0x11D）
# --------------------------------------------------------------------------
_EXP = [0] * 512
_LOG = [0] * 256
_x = 1
for _i in range(255):
    _EXP[_i] = _x
    _LOG[_x] = _i
    _x <<= 1
    if _x & 0x100:
        _x ^= 0x11D
for _i in range(255, 512):
    _EXP[_i] = _EXP[_i - 255]


def _gexp(n: int) -> int:
    return _EXP[n % 255]


def _glog(n: int) -> int:
    return _LOG[n]


# --------------------------------------------------------------------------
# 纠错块结构（ECC 级别 M）：每版本 (count, total_cw, data_cw, ...) 分组
# --------------------------------------------------------------------------
_RS_BLOCK_TABLE_M = (
    (1, 26, 16), (1, 44, 28), (1, 70, 44), (2, 50, 32), (2, 67, 43),
    (4, 43, 27), (4, 49, 31), (2, 60, 38, 2, 61, 39), (3, 58, 36, 2, 59, 37),
    (4, 69, 43, 1, 70, 44), (1, 80, 50, 4, 81, 51), (6, 58, 36, 2, 59, 37),
    (8, 59, 37, 1, 60, 38), (4, 64, 40, 5, 65, 41), (5, 65, 41, 5, 66, 42),
    (7, 73, 45, 3, 74, 46), (10, 74, 46, 1, 75, 47), (9, 69, 43, 4, 70, 44),
    (3, 70, 44, 11, 71, 45), (3, 67, 41, 13, 68, 42), (17, 68, 42),
    (17, 74, 46), (4, 75, 47, 14, 76, 48), (6, 73, 45, 14, 74, 46),
    (8, 75, 47, 13, 76, 48), (19, 74, 46, 4, 75, 47), (22, 73, 45, 3, 74, 46),
    (3, 73, 45, 23, 74, 46), (21, 73, 45, 7, 74, 46), (19, 75, 47, 10, 76, 48),
    (2, 74, 46, 29, 75, 47), (10, 74, 46, 23, 75, 47), (14, 74, 46, 21, 75, 47),
    (14, 74, 46, 23, 75, 47), (12, 75, 47, 26, 76, 48), (6, 75, 47, 34, 76, 48),
    (29, 74, 46, 14, 75, 47), (13, 74, 46, 32, 75, 47), (40, 75, 47, 7, 76, 48),
    (18, 75, 47, 31, 76, 48),
)

_PATTERN_POSITION_TABLE = (
    (), (6, 18), (6, 22), (6, 26), (6, 30), (6, 34), (6, 22, 38), (6, 24, 42),
    (6, 26, 46), (6, 28, 50), (6, 30, 54), (6, 32, 58), (6, 34, 62),
    (6, 26, 46, 66), (6, 26, 48, 70), (6, 26, 50, 74), (6, 30, 54, 78),
    (6, 30, 56, 82), (6, 30, 58, 86), (6, 34, 62, 90), (6, 28, 50, 72, 94),
    (6, 26, 50, 74, 98), (6, 30, 54, 78, 102), (6, 28, 54, 80, 106),
    (6, 32, 58, 84, 110), (6, 30, 58, 86, 114), (6, 34, 62, 90, 118),
    (6, 26, 50, 74, 98, 122), (6, 30, 54, 78, 102, 126), (6, 26, 52, 78, 104, 130),
    (6, 30, 56, 82, 108, 134), (6, 34, 60, 86, 112, 138), (6, 30, 58, 86, 114, 142),
    (6, 34, 62, 90, 118, 146), (6, 30, 54, 78, 102, 126, 150),
    (6, 24, 50, 76, 102, 128, 154), (6, 28, 54, 80, 106, 132, 158),
    (6, 32, 58, 84, 110, 136, 162), (6, 26, 54, 82, 110, 138, 166),
    (6, 30, 58, 86, 114, 142, 170),
)

_G15 = (1 << 10) | (1 << 8) | (1 << 5) | (1 << 4) | (1 << 2) | (1 << 1) | 1
_G15_MASK = (1 << 14) | (1 << 12) | (1 << 10) | (1 << 4) | (1 << 1)
_G18 = (1 << 12) | (1 << 11) | (1 << 10) | (1 << 9) | (1 << 8) | (1 << 5) | (1 << 2) | 1

_PAD0 = 0xEC
_PAD1 = 0x11

ECC_M_BITS = 0b00  # 格式信息中 ECC 级别两位编码：L=01 M=00 Q=11 H=10

MAX_VERSION = 40

# byte 模式字符数位宽：v1-9 用 8 位，v10-40 用 16 位
COUNT_BITS = 8


class QRCapacityError(ValueError):
    """数据超过二维码容量。"""


# --------------------------------------------------------------------------
# 纠错块
# --------------------------------------------------------------------------
def _rs_blocks(version: int) -> list[tuple[int, int]]:
    """返回 [(total_cw, data_cw)] 列表（ECC 级别 M）。"""
    if not 1 <= version <= MAX_VERSION:
        raise ValueError(f"无效的二维码版本: {version}")
    spec = _RS_BLOCK_TABLE_M[version - 1]
    blocks = []
    for i in range(0, len(spec), 3):
        count, total_cw, data_cw = spec[i:i + 3]
        for _ in range(count):
            blocks.append((total_cw, data_cw))
    return blocks


def _data_capacity_bytes(version: int) -> int:
    return sum(data for _t, data in _rs_blocks(version))


def capacity_bytes(version: int) -> int:
    """version 下 byte 模式可容纳的最大数据字节数（ECC 级别 M）。"""
    return _data_capacity_bytes(version)


def _needed_bits(version: int, n_bytes: int) -> int:
    count_bits = 8 if version <= 9 else 16
    return 4 + count_bits + 8 * n_bytes


def choose_version(n_bytes: int) -> int:
    """选择能容纳 n_bytes 的最小版本（1-40）。超限抛 QRCapacityError。"""
    if n_bytes <= 0:
        return 1
    for v in range(1, MAX_VERSION + 1):
        if capacity_bytes(v) * 8 >= _needed_bits(v, n_bytes):
            return v
    raise QRCapacityError("配置码文本过长，无法生成二维码（请改用文件导出）")


# --------------------------------------------------------------------------
# BCH 校验（格式信息 / 版本信息）
# --------------------------------------------------------------------------
def _bch_digit(value: int) -> int:
    d = 0
    while value:
        d += 1
        value >>= 1
    return d


def _bch_type_info(data: int) -> int:
    d = data << 10
    while _bch_digit(d) - _bch_digit(_G15) >= 0:
        d ^= _G15 << (_bch_digit(d) - _bch_digit(_G15))
    return ((data << 10) | d) ^ _G15_MASK


def _bch_type_number(version: int) -> int:
    d = version << 12
    while _bch_digit(d) - _bch_digit(_G18) >= 0:
        d ^= _G18 << (_bch_digit(d) - _bch_digit(_G18))
    return (version << 12) | d


# --------------------------------------------------------------------------
# Reed-Solomon
# --------------------------------------------------------------------------
def _rs_generator(degree: int) -> list[int]:
    """degree 次生成多项式系数（GF(256)）。"""
    gen = [1]
    for i in range(degree):
        nxt = [0] * (len(gen) + 1)
        for j, g in enumerate(gen):
            nxt[j] ^= g
            nxt[j + 1] ^= _gexp(_glog(g) + i) if g else 0
        gen = nxt
    return gen


def _poly_remainder(data: list[int], gen: list[int]) -> list[int]:
    """data 乘以 x^degree 后对 gen 取模的余数（即 EC 码字）。"""
    degree = len(gen) - 1
    buf = data + [0] * degree
    for i in range(len(data)):
        coef = buf[i]
        if coef:
            for j, g in enumerate(gen):
                buf[i + j] ^= _gexp(_glog(coef) + _glog(g))
    return buf[len(data):]


# --------------------------------------------------------------------------
# 数据编码与交织
# --------------------------------------------------------------------------
def _encode_data_bits(data: bytes, version: int) -> list[int]:
    """byte 模式：模式标识 + 长度 + 数据 + 终止位 + 填充，返回字节列表。"""
    capacity = _data_capacity_bytes(version)
    bits: list[int] = []

    def put(value: int, n: int) -> None:
        for i in range(n - 1, -1, -1):
            bits.append((value >> i) & 1)

    put(0b0100, 4)  # byte 模式
    count_bits = 8 if version <= 9 else 16
    put(len(data), count_bits)
    for b in data:
        put(b, 8)
    max_bits = capacity * 8
    put(0, min(4, max_bits - len(bits)))            # 终止位
    put(0, (8 - len(bits) % 8) % 8)                 # 补齐到字节边界
    pad = _PAD0
    while len(bits) < max_bits:
        put(pad, 8)
        pad = _PAD0 if pad == _PAD1 else _PAD1
    out = []
    for i in range(0, len(bits), 8):
        byte = 0
        for b in bits[i:i + 8]:
            byte = (byte << 1) | b
        out.append(byte)
    return out


def _rs_encode_all(data_bytes: list[int], version: int) -> list[int]:
    """分块纠错并交织，返回完整码字序列（数据 + EC）。"""
    blocks = _rs_blocks(version)
    dcdata: list[list[int]] = []
    ecdata: list[list[int]] = []
    offset = 0
    for total_cw, data_cw in blocks:
        block_data = data_bytes[offset:offset + data_cw]
        offset += data_cw
        ec_cw = total_cw - data_cw
        gen = _rs_generator(ec_cw)
        ec = _poly_remainder(block_data, gen)
        dcdata.append(block_data)
        ecdata.append(ec)
    out: list[int] = []
    max_dc = max(len(d) for d in dcdata)
    for i in range(max_dc):
        for d in dcdata:
            if i < len(d):
                out.append(d[i])
    max_ec = max(len(e) for e in ecdata)
    for i in range(max_ec):
        for e in ecdata:
            if i < len(e):
                out.append(e[i])
    return out


# --------------------------------------------------------------------------
# 模块放置
# --------------------------------------------------------------------------
def _mask_func(pattern: int):
    def _apply(i: int, j: int) -> bool:
        if pattern == 0:
            return (i + j) % 2 == 0
        if pattern == 1:
            return i % 2 == 0
        if pattern == 2:
            return j % 3 == 0
        if pattern == 3:
            return (i + j) % 3 == 0
        if pattern == 4:
            return (i // 2 + j // 3) % 2 == 0
        if pattern == 5:
            return (i * j) % 2 + (i * j) % 3 == 0
        if pattern == 6:
            return ((i * j) % 2 + (i * j) % 3) % 2 == 0
        return ((i * j) % 3 + (i + j) % 2) % 2 == 0
    return _apply


def _build_matrix(version: int, codewords: list[int], mask: int, test: bool = False) -> list[list[bool]]:
    size = version * 4 + 17
    mod: list[list[Optional[bool]]] = [[None] * size for _ in range(size)]

    def set_module(row: int, col: int, value: bool) -> None:
        if 0 <= row < size and 0 <= col < size:
            mod[row][col] = value

    # 定位图形 + 分隔符
    def probe(row0: int, col0: int) -> None:
        for r in range(-1, 8):
            for c in range(-1, 8):
                if 0 <= row0 + r < size and 0 <= col0 + c < size:
                    dark = (
                        (0 <= r <= 6 and c in (0, 6))
                        or (0 <= c <= 6 and r in (0, 6))
                        or (2 <= r <= 4 and 2 <= c <= 4)
                    )
                    mod[row0 + r][col0 + c] = dark

    probe(0, 0)
    probe(size - 7, 0)
    probe(0, size - 7)

    # 校正图形
    pos = _PATTERN_POSITION_TABLE[version - 1]
    for r_pos in pos:
        for c_pos in pos:
            if mod[r_pos][c_pos] is not None:
                continue
            for r in range(-2, 3):
                for c in range(-2, 3):
                    dark = r in (-2, 2) or c in (-2, 2) or (r == 0 and c == 0)
                    set_module(r_pos + r, c_pos + c, dark)

    # 时序图形
    for r in range(8, size - 8):
        if mod[r][6] is None:
            mod[r][6] = r % 2 == 0
    for c in range(8, size - 8):
        if mod[6][c] is None:
            mod[6][c] = c % 2 == 0

    # 格式信息（ECC 级别 M → 两位编码 00）；test 模式下留空用于掩码评分
    if test:
        fmt_bits = 0
    else:
        fmt_bits = _bch_type_info((ECC_M_BITS << 3) | mask)
    for i in range(15):
        bit = ((fmt_bits >> i) & 1) == 1
        if i < 6:
            set_module(i, 8, bit)
        elif i < 8:
            set_module(i + 1, 8, bit)
        else:
            set_module(size - 15 + i, 8, bit)
    for i in range(15):
        bit = ((fmt_bits >> i) & 1) == 1
        if i < 8:
            set_module(8, size - i - 1, bit)
        elif i < 9:
            set_module(8, 15 - i, bit)
        else:
            set_module(8, 15 - i - 1, bit)
    # 固定深色模块（test 模式下置空）
    set_module(size - 8, 8, not test)

    # 版本信息（v>=7）；test 模式下留空用于掩码评分
    if version >= 7:
        ver_bits = _bch_type_number(version) if not test else 0
        for i in range(18):
            bit = ((ver_bits >> i) & 1) == 1
            set_module(i // 3, i % 3 + size - 11, bit)
            set_module(i % 3 + size - 11, i // 3, bit)

    # 数据区（蛇形放置）
    mask_f = _mask_func(mask)
    inc = -1
    row = size - 1
    bit_index = 7
    byte_index = 0
    for col in range(size - 1, 0, -2):
        if col <= 6:
            col -= 1
        col_range = (col, col - 1)
        while True:
            for c in col_range:
                if mod[row][c] is None:
                    dark = False
                    if byte_index < len(codewords):
                        dark = ((codewords[byte_index] >> bit_index) & 1) == 1
                    if mask_f(row, c):
                        dark = not dark
                    mod[row][c] = dark
                    bit_index -= 1
                    if bit_index == -1:
                        byte_index += 1
                        bit_index = 7
            row += inc
            if row < 0 or size <= row:
                row -= inc
                inc = -inc
                break

    return [[bool(cell) for cell in row_cells] for row_cells in mod]


# --------------------------------------------------------------------------
# penalty 评分
# --------------------------------------------------------------------------
def _lost_point(modules: list[list[bool]]) -> int:
    size = len(modules)
    total = 0
    # N1: 连续同色 >=5
    container = [0] * (size + 1)
    for row in modules:
        prev = row[0]
        length = 1
        for cell in row[1:]:
            if cell == prev:
                length += 1
            else:
                if length >= 5:
                    container[length] += 1
                length = 1
                prev = cell
        if length >= 5:
            container[length] += 1
    for col in range(size):
        prev = modules[0][col]
        length = 1
        for row in range(1, size):
            cell = modules[row][col]
            if cell == prev:
                length += 1
            else:
                if length >= 5:
                    container[length] += 1
                length = 1
                prev = cell
        if length >= 5:
            container[length] += 1
    total += sum(container[n] * (n - 2) for n in range(5, size + 1))
    # N2: 2x2 同色块
    for row in range(size - 1):
        for col in range(size - 1):
            c = modules[row][col]
            if c == modules[row][col + 1] == modules[row + 1][col] == modules[row + 1][col + 1]:
                total += 3
    # N3: 10111010000 模式
    for row in range(size):
        for col in range(size - 10):
            seg = modules[row][col:col + 11]
            if seg == [1, 0, 1, 1, 1, 0, 1, 0, 0, 0, 0] or seg == [0, 0, 0, 0, 1, 0, 1, 1, 1, 0, 1]:
                total += 40
    for col in range(size):
        for row in range(size - 10):
            seg = [modules[row + i][col] for i in range(11)]
            if seg == [1, 0, 1, 1, 1, 0, 1, 0, 0, 0, 0] or seg == [0, 0, 0, 0, 1, 0, 1, 1, 1, 0, 1]:
                total += 40
    # N4: 深色占比偏离 50%
    dark = sum(sum(r) for r in modules)
    total += (int(abs(dark * 100 / (size * size) - 50)) // 5) * 10
    return total


# --------------------------------------------------------------------------
# 对外 API
# --------------------------------------------------------------------------
class QrCode:
    """编码结果。"""

    def __init__(self, data: bytes, version: int, mask: int, modules: list[list[bool]]):
        self.data = data
        self.version = version
        self.mask = mask
        self.modules = modules

    @property
    def size(self) -> int:
        return len(self.modules)


def make_qr(data: bytes | str, mask: Optional[int] = None, force_version: Optional[int] = None) -> QrCode:
    """编码文本为 QR 码。mask 不传时自动选最优；force_version 供测试固定版本。"""
    if isinstance(data, str):
        data = data.encode("utf-8")
    version = force_version if force_version is not None else choose_version(len(data))
    if version is not None:
        needed = _needed_bits(version, len(data))
        if capacity_bytes(version) * 8 < needed:
            raise QRCapacityError("配置码文本过长，无法生成二维码（请改用文件导出）")
    data_bytes = _encode_data_bits(data, version)
    codewords = _rs_encode_all(data_bytes, version)

    if mask is not None:
        chosen = mask
    else:
        chosen = 0
        best = -1
        for m in range(8):
            matrix = _build_matrix(version, codewords, m, test=True)
            score = _lost_point(matrix)
            if best < 0 or score < best:
                best = score
                chosen = m
    modules = _build_matrix(version, codewords, chosen)
    return QrCode(data=data, version=version, mask=chosen, modules=modules)


def matrix_with_quiet_zone(modules: list[list[bool]], quiet: int = 4) -> list[list[bool]]:
    """为模块矩阵添加静区，返回完整矩阵（供绘制）。"""
    size = len(modules)
    total = size + quiet * 2
    out = [[False] * total for _ in range(total)]
    for r in range(size):
        for c in range(size):
            out[r + quiet][c + quiet] = modules[r][c]
    return out
