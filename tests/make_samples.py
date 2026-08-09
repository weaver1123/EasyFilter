"""生成 tests/samples 下的真实感过滤器样本（含注释、编码与换行差异）。"""

from pathlib import Path

OUT = Path(__file__).resolve().parent / "samples"

UTF8_CRLF = (
    "# ======================================================\r\n"
    "# 3.25 赛季过滤器 中文注释示例 作者：xxx\r\n"
    "# Show 高级通货 + 命运卡\r\n"
    "# ======================================================\r\n"
    "\r\n"
    "Show # 顶级通货\r\n"
    "\tBaseType \"Mirror of Kalandra\" \"Exalted Orb\" \"Divine Orb\"\r\n"
    "\tRarity Unique\r\n"
    "\tSetTextColor 255 255 255 # 白色文字\r\n"
    "\tSetBorderColor 255 215 0\r\n"
    "\tSetBackgroundColor 40 40 40 200\r\n"
    "\tSetFontSize 48\r\n"
    "\tPlayAlertSoundPositional 5 300\r\n"
    "\tSetMapIcon\r\n"
    "\tSetMinimapIcon\r\n"
    "\tSetBeam\r\n"
    "\r\n"
    "Hide # 垃圾卷轴\r\n"
    "\tBaseType \"Scroll of Wisdom\"\r\n"
    "\tSetTextColor 90 90 90\r\n"
    "\tSetFontSize 24\r\n"
    "\r\n"
    "Show\r\n"
    "\tClass \"Currency\"\r\n"
    "\tSetTextColor 200 200 200\r\n"
    "\tPlayAlertSound 3 100\r\n"
    "\r\n"
    "Show # 命运卡\r\n"
    "\tClass \"DivinationCard\"\r\n"
    "\tSetBackgroundColor 200 100 255\r\n"
    "\tSetTextColor 255 255 255\r\n"
    "\tSetFontSize 40\r\n"
    "\r\n"
    "Hide\r\n"
    "\tAreaLevel < 60\r\n"
    "\tSetTextColor 30 30 30\r\n"
)

GBK_CRLF = (
    "# 中文注释：国服过滤器（GBK 编码示例）\r\n"
    "Show\r\n"
    "\tBaseType \"Mirror of Kalandra\"\r\n"
    "\tSetTextColor 255 215 0\r\n"
    "\tSetFontSize 45\r\n"
    "Hide\r\n"
    "\tClass \"Map\"\r\n"
    "\tSetBackgroundColor 0 0 0 100\r\n"
)

POE2_CRLF = (
    "# Path of Exile 2 filter sample\r\n"
    "Show\r\n"
    "\tBaseType \"Exalted Orb\"\r\n"
    "\tSetTextColor 255 255 255\r\n"
    "\tSetCornerText 100\r\n"
    "\tSetWaypointBeam\r\n"
    "\tSetFontSize 40\r\n"
    "Hide\r\n"
    "\tClass \"Currency\"\r\n"
    "\tSetTownText 200\r\n"
)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "sample_utf8_bom_crlf.filter").write_bytes(UTF8_CRLF.encode("utf-8-sig"))
    (OUT / "sample_gbk_crlf.filter").write_bytes(GBK_CRLF.encode("gbk"))
    (OUT / "sample_poe2_crlf.filter").write_bytes(POE2_CRLF.encode("utf-8"))
    print("samples written:", list(OUT.glob("*.filter")))


if __name__ == "__main__":
    main()
