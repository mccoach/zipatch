# -*- coding: utf-8 -*-

"""已采集颜色事实的纯分类；不访问Excel，不改写原始字段。

Font、Interior和Border分别解释，不把任意1004或区域失败当作固定颜色。
非主题分类不追溯RGB setter与ColorIndex setter的历史操作。
"""

FONT_NON_THEME_HRESULT = -2147352567
FONT_NON_THEME_SCODE = -2147024809
AUTOMATIC_COLOR_INDEX = -4105
NO_FILL_PATTERN = -4142
NO_BORDER_LINE_STYLE = -4142


def classify_color(owner, theme, color_index, *, pattern=None, line_style=None):
    """消费单格或已取得统一资格的字段，返回独立解释记录。

    Font错误签名来自已知setter原生对照；
    Border来自非主题访问契约及固定Color边框的实际对照。
    自动颜色先于非主题分类；未知错误不强制转换为颜色模式。
    本函数不授予区域统一资格，也不追溯历史setter。
    """
    if owner not in ("Font", "Interior", "Border"):
        raise ValueError("颜色分类对象必须是Font、Interior或Border")

    if owner == "Interior" and type(pattern) is int and pattern == NO_FILL_PATTERN:
        return {"mode": "无填充", "basis": "Interior.Pattern=-4142"}

    if (
        owner == "Border"
        and type(line_style) in (int, float)
        and line_style == NO_BORDER_LINE_STYLE
    ):
        return {"mode": "无边框", "basis": "Border.LineStyle=-4142"}

    if (
        owner in ("Font", "Border")
        and type(color_index) in (int, float)
        and color_index == AUTOMATIC_COLOR_INDEX
    ):
        return {
            "mode": "自动颜色",
            "basis": owner + ".ColorIndex=-4105",
        }

    if type(theme) is int and 1 <= theme <= 12:
        return {
            "mode": "主题颜色",
            "basis": owner + ".ThemeColor",
            "theme": theme,
        }

    if owner == "Interior" and type(theme) is int and theme == 0:
        return {
            "mode": "非主题颜色",
            "basis": "Interior.ThemeColor=0；已知配置原生对照",
        }

    if (
        owner in ("Font", "Border")
        and type(theme) is dict
        and theme.get("status") == "读取失败"
        and theme.get("error_type") == "com_error"
        and type(theme.get("HRESULT")) is int
        and theme["HRESULT"] == FONT_NON_THEME_HRESULT
        and type(theme.get("SCODE")) is int
        and theme["SCODE"] == FONT_NON_THEME_SCODE
        and type(color_index) in (int, float)
        and color_index >= 0
    ):
        return {
            "mode": "非主题颜色",
            "basis": (
                owner + ".ThemeColor已知非主题错误签名；"
                "ColorIndex为非负索引；"
                + (
                    "已知配置原生对照"
                    if owner == "Font" else
                    "Border非主题访问契约及固定Color边框原生对照"
                )
            ),
        }

    return {
        "mode": "未确定",
        "basis": "现有字段未匹配已确认分类；原值及失败信息分别保留",
    }


def explain_sheet_colors(reads):
    """COM释放后补充颜色解释，原始返回和原始错误保持独立。"""
    def font(definition):
        if type(definition) is not dict:
            return
        if "ThemeColor" in definition and "ColorIndex" in definition:
            definition["ColorMode"] = classify_color(
                "Font", definition["ThemeColor"], definition["ColorIndex"],
            )
        single = definition.get("SingleCellReturns")
        if type(single) is dict:
            font(single)

    def fill(definition):
        if type(definition) is dict and "Pattern" in definition:
            definition["ColorMode"] = classify_color(
                "Interior", definition.get("ThemeColor"),
                definition.get("ColorIndex"), pattern=definition["Pattern"],
            )

    def borders(definition):
        if type(definition) is not dict:
            return
        for label in (
            "左", "上", "下", "右", "左上至右下", "左下至右上",
        ):
            edge = definition.get(label)
            if type(edge) is dict and "LineStyle" in edge:
                edge["ColorMode"] = classify_color(
                    "Border", edge.get("ThemeColor"), edge.get("ColorIndex"),
                    line_style=edge["LineStyle"],
                )

    for read in reads:
        for definition, _ in read.styles:
            font(definition.get("Font"))
        for record in read.rich_text:
            for run in record.get("runs", ()):
                font(run.get("Font"))
        for definition, _ in read.fills:
            fill(definition)
        for definition, _ in read.borders:
            borders(definition)
        for definition, _ in read.display_formats:
            font(definition.get("Font"))
            characters = definition.get("CharactersFont")
            if type(characters) is dict:
                for run in characters.get("runs", ()):
                    font(run.get("Font"))
            fill(definition.get("Interior"))
            borders(definition.get("Borders"))

FONT_MIXED_ERROR_RETURN = -2146826273


def uniform_font_return(value):
    """判断已有字体返回能否作为统一事实继承，不改写原始返回。

    成功Null、字段失败及特殊对象不提供统一资格。
    已实测混合字符Color返回的错误形式数值同样不得继承；
    单字符仍取得该原值时由采集记录保留并注明完整性限制。
    不把合法负枚举、自动颜色索引或零值一律当成错误。
    """
    import math

    if type(value) in (str, bool):
        return True
    if type(value) in (int, float):
        return (
            value != FONT_MIXED_ERROR_RETURN
            and (type(value) is int or math.isfinite(value))
        )
    return False