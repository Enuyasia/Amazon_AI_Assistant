# -*- coding: utf-8 -*-
"""Generate a briefing PDF for the boss describing the Amazon AI workflow
and the planned RAG knowledge base."""
import os
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT, TA_CENTER
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle,
    PageBreak, KeepTogether,
)

# --- Chinese font registration ---
FONT_DIR = r"C:\Windows\Fonts"
pdfmetrics.registerFont(TTFont("MSYH", os.path.join(FONT_DIR, "msyh.ttc")))
pdfmetrics.registerFont(TTFont("MSYH-Bold", os.path.join(FONT_DIR, "msyhbd.ttc")))

# --- Styles ---
styles = getSampleStyleSheet()
base = ParagraphStyle(
    "base", parent=styles["Normal"], fontName="MSYH",
    fontSize=10.5, leading=16, textColor=colors.HexColor("#222222"),
)
h1 = ParagraphStyle(
    "h1", parent=base, fontName="MSYH-Bold", fontSize=20, leading=26,
    textColor=colors.HexColor("#0B3D91"), spaceAfter=6, alignment=TA_CENTER,
)
h2 = ParagraphStyle(
    "h2", parent=base, fontName="MSYH-Bold", fontSize=14, leading=20,
    textColor=colors.HexColor("#0B3D91"), spaceBefore=10, spaceAfter=6,
)
h3 = ParagraphStyle(
    "h3", parent=base, fontName="MSYH-Bold", fontSize=11.5, leading=18,
    textColor=colors.HexColor("#1a1a1a"), spaceBefore=6, spaceAfter=3,
)
body = ParagraphStyle("body", parent=base, spaceAfter=4)
bullet = ParagraphStyle("bullet", parent=base, leftIndent=14, bulletIndent=2, spaceAfter=2)
small = ParagraphStyle("small", parent=base, fontSize=9, leading=13,
                        textColor=colors.HexColor("#555555"))
mono = ParagraphStyle("mono", parent=base, fontSize=9, leading=12,
                       textColor=colors.HexColor("#222222"))
caption = ParagraphStyle("caption", parent=small, alignment=TA_CENTER, spaceBefore=2)

BLUE = colors.HexColor("#0B3D91")
LIGHT_BLUE = colors.HexColor("#E8EEF9")
ORANGE = colors.HexColor("#E07A1F")
LIGHT_ORANGE = colors.HexColor("#FBE9D4")
GREEN = colors.HexColor("#2E8540")
LIGHT_GREEN = colors.HexColor("#E2F0E4")
GRAY = colors.HexColor("#AAAAAA")
LIGHT_GRAY = colors.HexColor("#F4F4F4")

OUTPUT = r"C:\Users\曾涵宇\Desktop\Amazon AI\亚马逊AI工作流_汇报.pdf"


def make_stage_row(num, title, desc, human=False):
    badge_color = ORANGE if human else BLUE
    badge_text = "🔴 人工" if human else "🤖 AI"
    num_cell = Paragraph(f'<font color="white"><b>{num}</b></font>', ParagraphStyle(
        "num", parent=base, fontName="MSYH-Bold", fontSize=14, alignment=TA_CENTER,
        textColor=colors.white))
    title_cell = Paragraph(f"<b>{title}</b>", body)
    desc_cell = Paragraph(desc, small)
    badge_cell = Paragraph(f'<font color="white"><b>{badge_text}</b></font>', ParagraphStyle(
        "badge", parent=base, fontSize=9, alignment=TA_CENTER,
        textColor=colors.white, fontName="MSYH-Bold"))
    tbl = Table(
        [[num_cell, title_cell, badge_cell], ["", desc_cell, ""]],
        colWidths=[15 * mm, 115 * mm, 22 * mm],
    )
    tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (0, 1), badge_color),
        ("BACKGROUND", (2, 0), (2, 0), badge_color),
        ("BACKGROUND", (2, 1), (2, 1), LIGHT_GRAY if not human else LIGHT_ORANGE),
        ("BACKGROUND", (1, 0), (1, 1), LIGHT_GRAY if not human else LIGHT_ORANGE),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (1, 0), (1, 1), 8),
        ("RIGHTPADDING", (1, 0), (1, 1), 8),
        ("TOPPADDING", (0, 0), (-1, 0), 5),
        ("BOTTOMPADDING", (0, 1), (-1, 1), 5),
        ("SPAN", (0, 0), (0, 1)),
        ("SPAN", (2, 1), (2, 1)),
        ("LINEBELOW", (0, 1), (-1, 1), 0.3, GRAY),
    ]))
    return tbl


def make_arrow():
    t = Table([[Paragraph('<para alignment="center">▼</para>', small)]], colWidths=[152 * mm])
    t.setStyle(TableStyle([("TOPPADDING", (0, 0), (-1, -1), 0),
                            ("BOTTOMPADDING", (0, 0), (-1, -1), 0)]))
    return t


def build():
    doc = SimpleDocTemplate(
        OUTPUT, pagesize=A4,
        leftMargin=18 * mm, rightMargin=18 * mm,
        topMargin=18 * mm, bottomMargin=18 * mm,
        title="亚马逊 AI 调研工作流 · 项目汇报",
        author="研发团队",
    )
    story = []

    # ===== COVER =====
    story.append(Spacer(1, 40 * mm))
    story.append(Paragraph("亚马逊 AI 调研工作流", h1))
    story.append(Paragraph("项目进展与 RAG 知识库规划汇报", ParagraphStyle(
        "sub", parent=h1, fontSize=14, textColor=colors.HexColor("#555555"),
        spaceAfter=30)))
    story.append(Spacer(1, 20 * mm))

    kv = [
        ["项目名称", "亚马逊 Listing 智能生成工作流"],
        ["覆盖产品", "Lightning HDMI / AirTag 配件 / GPS 追踪器 / 钱包追踪卡 / 无线 CarPlay / 无线 HDMI 套装 / 无线 HDMI 适配器"],
        ["项目阶段", "已上线运行 + 持续优化迭代中"],
        ["本期重点", "Stage 8 自审闭环升级 + 规划 RAG 品类知识库"],
    ]
    cover_tbl = Table([[Paragraph(f"<b>{k}</b>", body), Paragraph(v, body)] for k, v in kv],
                     colWidths=[30 * mm, 122 * mm])
    cover_tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (0, -1), LIGHT_BLUE),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
        ("RIGHTPADDING", (0, 0), (-1, -1), 8),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
        ("GRID", (0, 0), (-1, -1), 0.3, GRAY),
    ]))
    story.append(cover_tbl)
    story.append(PageBreak())

    # ===== SECTION 1: 一句话说清楚 =====
    story.append(Paragraph("一、项目在做什么", h2))
    story.append(Paragraph(
        "把研发同事发来的产品资料（Word / PDF），自动转换成可以直接上架亚马逊的英文 Listing "
        "（标题 + 五点描述）和中文对照版，全流程由 AI 驱动，关键节点保留人工审核。",
        body))
    story.append(Spacer(1, 6))

    io_data = [
        [Paragraph("<b>输入</b>", body),
         Paragraph("<b>处理过程</b>", body),
         Paragraph("<b>输出</b>", body)],
        [Paragraph("📄 产品资料（Word / PDF）<br/>包含产品规格、卖点初稿", small),
         Paragraph("🤖 8 阶段 AI 流水线<br/>🔴 6 处人工审核把关", small),
         Paragraph("📝 英文 Listing（标题+五点）<br/>📝 中文对照版<br/>📊 竞品白皮书<br/>📊 产品战略报告", small)],
    ]
    io_tbl = Table(io_data, colWidths=[50 * mm, 52 * mm, 50 * mm])
    io_tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), BLUE),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("BACKGROUND", (0, 1), (0, 1), LIGHT_BLUE),
        ("BACKGROUND", (1, 1), (1, 1), LIGHT_ORANGE),
        ("BACKGROUND", (2, 1), (2, 1), LIGHT_GREEN),
        ("ALIGN", (0, 0), (-1, 0), "CENTER"),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 8),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
        ("RIGHTPADDING", (0, 0), (-1, -1), 8),
        ("GRID", (0, 0), (-1, -1), 0.3, GRAY),
    ]))
    story.append(io_tbl)
    story.append(Spacer(1, 10))

    story.append(Paragraph(
        "<b>价值</b>：单品从产品资料到可上架 Listing，全程 1–2 小时完成，"
        "其中 AI 处理约 25 分钟，人工审核累计约 30–60 分钟。"
        "AI 承担重复性起草与分析工作，人工专注于关键决策与质量把关。",
        body))
    story.append(PageBreak())

    # ===== SECTION 2: 8 STAGE PIPELINE =====
    story.append(Paragraph("二、8 阶段流水线详解", h2))
    story.append(Paragraph(
        "<font color='#888888'>图例：🤖 AI 自动处理 · 🔴 人工审核（流程会暂停等待点击）</font>",
        small))
    story.append(Spacer(1, 4))

    stages = [
        ("1", "产品规格提取", "解析上传的 Word/PDF，用 AI 浓缩成结构化产品规格，人工确认/修改", False),
        ("1.5", "产品规格确认", "研发/运营在网页上确认 AI 提取的规格是否准确", True),
        ("2", "BSR 类目 & 关键词矩阵", "AI 生成亚马逊分类路径与核心关键词矩阵", False),
        ("2.5", "关键词审核", "人工审核关键词覆盖是否到位", True),
        ("3", "卖家精灵竞品搜索", "AI Agent 自动调用卖家精灵搜索 Top30 竞品（约 5–10 分钟）", False),
        ("4", "相似度打分", "AI 给每个竞品打相似度分数", False),
        ("4.5", "竞品人工筛选", "人工从 Top30 中挑出真正要对标的竞品并确认", True),
        ("5", "竞品数据抓取", "爬取被选中竞品的完整 Listing 内容（约 10–15 分钟）", False),
        ("6", "竞品白皮书生成", "AI 综合所有竞品数据生成白皮书（可多轮修订）", False),
        ("6.5", "白皮书审核", "人工审核白皮书结论，不通过则循环修订", True),
        ("7", "产品战略分析", "AI 基于白皮书生成产品战略与市场定位（可多轮修订）", False),
        ("7.5", "战略分析审核", "人工审核战略方向", True),
        ("8", "英文标题 + 五点描述", "AI 起草 → AI 自审 → AI 自改（最多 2 轮）→ 达到 8 分交人工", False),
        ("8.5", "Listing 人工审核", "人工审核英文 Listing（可多轮修订）", True),
        ("9", "中文对照版生成", "AI 翻译成中文对照版供国内团队对照使用", False),
    ]
    for s in stages:
        story.append(make_stage_row(*s))
        story.append(Spacer(1, 2))

    story.append(PageBreak())

    # ===== SECTION 3: 本期改进 =====
    story.append(Paragraph("三、本期改进：Stage 8 自审闭环升级", h2))
    story.append(Paragraph(
        "原流程：AI 写初稿 → AI 只审一次 → 直接交人工审核。"
        "问题：AI 审完给出的评分和违规报告对应的是<b>原稿</b>，但人工看到的已经是<b>改过的稿子</b>，"
        "报告和稿子对不上；而且改完之后没有再验证一次，修改质量无人保证。",
        body))
    story.append(Spacer(1, 6))

    story.append(Paragraph("<b>新流程（已上线）</b>：", h3))

    flow_old = Paragraph(
        "<b>旧：</b><br/>"
        "起草 → 自审 → 自改 → 人工审<br/>"
        "<font color='#C0392B'>报告对不上稿子；改完没验证</font>",
        ParagraphStyle("old", parent=body, leftIndent=0, textColor=colors.HexColor("#555555")))
    flow_new = Paragraph(
        "<b>新：</b><br/>"
        "起草 → 自审 ↔ 自改（最多 2 轮）→ 达到 8 分 → 人工审<br/>"
        "<font color='#2E8540'>每一版都重新审；质量线不达标不交人工</font>",
        body)
    flow_tbl = Table([[flow_old, flow_new]], colWidths=[76 * mm, 76 * mm])
    flow_tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (0, 0), LIGHT_GRAY),
        ("BACKGROUND", (1, 0), (1, 0), LIGHT_GREEN),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 8),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
        ("LEFTPADDING", (0, 0), (-1, -1), 10),
        ("RIGHTPADDING", (0, 0), (-1, -1), 10),
        ("BOX", (0, 0), (0, 0), 0.5, GRAY),
        ("BOX", (1, 0), (1, 0), 0.5, GREEN),
    ]))
    story.append(flow_tbl)
    story.append(Spacer(1, 10))

    story.append(Paragraph("<b>通过条件</b>（任一满足即交人工）：", h3))
    for t in [
        "合规状态 = Pass",
        "质量评分 ≥ 8.0 分",
        "无合规违规项",
        "或已完成 2 轮自改（强制交人工）",
    ]:
        story.append(Paragraph(f"• {t}", bullet))
    story.append(PageBreak())

    # ===== SECTION 4: RAG 知识库规划 =====
    story.append(Paragraph("四、下一步规划：RAG 品类知识库", h2))
    story.append(Paragraph(
        "<b>问题观察：</b>当前 AI 写 Listing 质量平均在 6–7 分，输出容易陷入"
        "\"堆规格、缺场景、无差异化\"的套路化文案。核心原因是 prompt 里<b>没有"
        "优秀样本作为锚点</b>——AI 不知道 9 分文案长什么样，5 分差在哪里。",
        body))
    story.append(Spacer(1, 6))

    story.append(Paragraph("<b>解决方案：品类知识库 + 两段式参考</b>", h3))
    story.append(Paragraph(
        "建立一个按品类组织的 Listing 案例知识库，AI 在写文案前先查库，学习同品类"
        "高分文案的表达风格，同时参考本次用户筛选的竞品。知识库会随着每次流程"
        "运行<b>自动积累</b>竞品数据，无需人工维护。",
        body))
    story.append(Spacer(1, 6))

    # KB schema visual
    kb_data = [
        [Paragraph("<b>📚 Listing 知识库（按品类组织）</b>", body)],
        [Paragraph("无线 CarPlay 适配器 · 无线 HDMI 套装 · 无线 HDMI 适配器 · Lightning HDMI 线 · "
                  "儿童 GPS 追踪器 · AirTag 儿童配件 · 钱包追踪卡 · …（可自动扩充新品类）", small)],
        [Paragraph("每个品类存储：✓ 真实竞品标题+五点 &nbsp;&nbsp; ✓ 1–10 分评分 "
                  "&nbsp;&nbsp; ✓ 9 分优秀案例（学习）&nbsp;&nbsp; ✓ 5 分反面案例（避坑）", small)],
    ]
    kb_tbl = Table(kb_data, colWidths=[152 * mm])
    kb_tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (0, 0), BLUE),
        ("TEXTCOLOR", (0, 0), (0, 0), colors.white),
        ("BACKGROUND", (0, 1), (0, 2), LIGHT_BLUE),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 8),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
        ("LEFTPADDING", (0, 0), (-1, -1), 10),
        ("RIGHTPADDING", (0, 0), (-1, -1), 10),
        ("BOX", (0, 0), (-1, -1), 0.5, BLUE),
    ]))
    story.append(kb_tbl)
    story.append(Spacer(1, 10))

    story.append(Paragraph("<b>知识库自动积累机制</b>", h3))
    for t in [
        "<b>被动入库</b>：每次 Stage 5 爬完竞品详情后，自动归档到对应品类池子，库随使用越来越厚。",
        "<b>主动补全</b>：某品类高分样本不足 5 条时，系统自动触发搜索 Agent 抓取 BSR Top。",
        "<b>自动评分</b>：新入库的竞品由 AI 按统一标尺打分（1–10 分），分数过低不会污染参考池。",
        "<b>新品类扩展</b>：上新品时 AI 自动归类；若找不到合适品类，自动建议新建叶子，"
        "人工一键确认后即完成扩容，无需改代码、无需重新部署。",
    ]:
        story.append(Paragraph(f"• {t}", bullet))
    story.append(PageBreak())

    # ===== SECTION 5: 核心写作方法论 =====
    story.append(Paragraph("五、核心方法论：Listing 内容配比原则", h2))
    story.append(Paragraph(
        "这是整个 RAG 知识库要服务的核心写作哲学。不是让 AI 去堆产品参数，"
        "而是让 AI 写出<b>以用户为中心、以市场洞察为驱动</b>的高转化文案。",
        body))
    story.append(Spacer(1, 8))

    # The 50/30/20 pie-chart-like visualization
    ratio_header = Table(
        [[Paragraph('<para alignment="center"><font color="white" size="14"><b>'
                   '标题 & 五点描述 · 内容构成黄金比例'
                   '</b></font></para>', body)]],
        colWidths=[152 * mm])
    ratio_header.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), BLUE),
        ("TOPPADDING", (0, 0), (-1, -1), 8),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
    ]))
    story.append(ratio_header)

    # ratio bars
    ratio_rows = [
        ("50%", "市场调研驱动",
         "人群画像 · 产品痛点 · 竞品优秀要点参考",
         "基于 Stage 6 白皮书与 Stage 7 战略报告，由真实市场数据和竞品洞察驱动写作方向",
         LIGHT_BLUE, BLUE, 50),
        ("30%", "产品特性融合",
         "我们自己产品的规格、材质、差异化卖点",
         "以 benefit 形式承接，不是干巴巴堆参数；严格控制不超过 30%，避免沦为规格说明书",
         LIGHT_ORANGE, ORANGE, 30),
        ("20%", "COSMO 场景词 & 关键词埋入",
         "搜索流量关键词 · COSMO 语义场景词",
         "自然融入句子，不做关键词堆砌；traffic 词进标题，conversion 词分布到五点",
         LIGHT_GREEN, GREEN, 20),
    ]

    for pct, name, sub, desc, bg, fg, width_pct in ratio_rows:
        pct_cell = Paragraph(
            f'<para alignment="center"><font color="white" size="18"><b>{pct}</b></font></para>',
            body)
        name_cell = Paragraph(f"<b>{name}</b><br/>"
                              f"<font size='9' color='#555555'>{sub}</font>", body)
        desc_cell = Paragraph(desc, small)

        bar_width = 90 * mm * (width_pct / 50)  # normalized against the biggest chunk
        bar_data = [[Paragraph(
            f'<para alignment="center"><font color="white" size="9"><b>{pct} 主导</b></font></para>',
            body)]]
        bar = Table(bar_data, colWidths=[bar_width])
        bar.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, -1), fg),
            ("TOPPADDING", (0, 0), (-1, -1), 3),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ]))

        row = Table(
            [[pct_cell, name_cell, bar],
             ["", desc_cell, ""]],
            colWidths=[20 * mm, 55 * mm, 77 * mm])
        row.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (0, 1), fg),
            ("BACKGROUND", (1, 0), (2, 1), bg),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("SPAN", (0, 0), (0, 1)),
            ("SPAN", (1, 1), (2, 1)),
            ("TOPPADDING", (0, 0), (-1, -1), 6),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ("LEFTPADDING", (1, 0), (-1, -1), 10),
            ("RIGHTPADDING", (1, 0), (-1, -1), 10),
            ("BOX", (0, 0), (-1, -1), 0.4, GRAY),
        ]))
        story.append(row)
        story.append(Spacer(1, 4))

    story.append(Spacer(1, 8))
    story.append(Paragraph(
        "<b>为什么是这个比例？</b>", h3))
    for t in [
        "产品特性只占 30%：避免 AI 陷入\"规格罗列\"陷阱。买家不为参数买单，为解决问题买单。",
        "市场洞察占 50%：痛点场景、人群画像和竞品要点才是转化的主战场——这是 Stage 6/7 调研成果真正变现的地方。",
        "关键词埋入占 20%：SEO 必需品，但比例一旦过高就触发亚马逊反堆砌算法，也让买家阅读体验变差。",
    ]:
        story.append(Paragraph(f"• {t}", bullet))

    story.append(PageBreak())

    # ===== SECTION 6: 知识库在配比下的作用 =====
    story.append(Paragraph("六、知识库如何服务这个配比", h2))
    story.append(Paragraph(
        "知识库不是用来替代 AI 创作，而是给 AI 的每一个配比环节提供可对照的优秀范例，"
        "让 50/30/20 从抽象原则变成可落地的写作输出。",
        body))
    story.append(Spacer(1, 8))

    map_data = [
        [Paragraph("<b>配比环节</b>", body),
         Paragraph("<b>知识库提供的输入</b>", body),
         Paragraph("<b>AI 如何使用</b>", body)],
        [Paragraph("50%<br/>市场洞察", body),
         Paragraph("同品类 9 分案例里的<b>场景句式</b>和<b>痛点表达</b>"
                   "（如 iShare 的 Meeting/Church/Classroom 多场景铺陈）", small),
         Paragraph("学习表达风格，结合本次 Stage 6 白皮书里的真实痛点输出", small)],
        [Paragraph("30%<br/>产品特性", body),
         Paragraph("5 分反面案例展示<b>怎么把特性写死</b>（如 vnilrgle 的裸参数堆砌）", small),
         Paragraph("避雷清单：不把特性写成规格表，用 benefit 翻译", small)],
        [Paragraph("20%<br/>关键词埋入", body),
         Paragraph("9 分案例里关键词<b>如何自然嵌入完整句子</b>而非逗号拼接", small),
         Paragraph("学习关键词与场景词的融合方式，避开堆砌红线", small)],
    ]
    map_tbl = Table(map_data, colWidths=[25 * mm, 60 * mm, 67 * mm])
    map_tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), BLUE),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("BACKGROUND", (0, 1), (0, -1), LIGHT_BLUE),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 8),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
        ("RIGHTPADDING", (0, 0), (-1, -1), 8),
        ("GRID", (0, 0), (-1, -1), 0.3, GRAY),
    ]))
    story.append(map_tbl)
    story.append(Spacer(1, 10))

    story.append(Paragraph("<b>两段式参考（AI 写作时的输入结构）</b>", h3))
    two_data = [
        [Paragraph("<b>A. 战术锚点</b><br/>本次用户筛选的竞品", body),
         Paragraph("告诉 AI<b>这个市场正在打什么点</b>——"
                  "用户选出来的竞品代表当下市场共识", small)],
        [Paragraph("<b>B. 质量基准</b><br/>知识库同品类 Top3 高分 + 1 条反例", body),
         Paragraph("告诉 AI<b>9 分长什么样、5 分差在哪</b>——"
                  "锁定表达风格与质量上限", small)],
    ]
    two_tbl = Table(two_data, colWidths=[55 * mm, 97 * mm])
    two_tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (0, 0), LIGHT_ORANGE),
        ("BACKGROUND", (0, 1), (0, 1), LIGHT_GREEN),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 8),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
        ("LEFTPADDING", (0, 0), (-1, -1), 10),
        ("RIGHTPADDING", (0, 0), (-1, -1), 10),
        ("GRID", (0, 0), (-1, -1), 0.3, GRAY),
    ]))
    story.append(two_tbl)
    story.append(Spacer(1, 8))
    story.append(Paragraph(
        "<font color='#C0392B'><b>硬约束</b>：A 用于理解买点分布，B 用于学习表达风格，"
        "<b>不得整句照搬</b>。所有数字（英尺、IP 等级、电池续航）必须有出处，不准编造。</font>",
        small))

    story.append(PageBreak())

    # ===== SECTION 7: 预期效果 + 里程碑 =====
    story.append(Paragraph("七、预期效果与后续里程碑", h2))

    kpi_data = [
        [Paragraph("<b>指标</b>", body),
         Paragraph("<b>当前</b>", body),
         Paragraph("<b>目标</b>", body)],
        [Paragraph("Listing AI 自审平均分", small),
         Paragraph("6.5–7.0 分", small),
         Paragraph("<font color='#2E8540'><b>8.5–9.0 分</b></font>", small)],
        [Paragraph("人工修订轮次", small),
         Paragraph("平均 2–3 轮", small),
         Paragraph("<font color='#2E8540'><b>平均 ≤ 1 轮</b></font>", small)],
        [Paragraph("新品类接入时间", small),
         Paragraph("需人工搭建模板", small),
         Paragraph("<font color='#2E8540'><b>首次运行即自动冷启动</b></font>", small)],
        [Paragraph("竞品数据资产", small),
         Paragraph("每次用完即弃", small),
         Paragraph("<font color='#2E8540'><b>持续积累的结构化资产</b></font>", small)],
    ]
    kpi_tbl = Table(kpi_data, colWidths=[60 * mm, 45 * mm, 47 * mm])
    kpi_tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), BLUE),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 7),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
        ("RIGHTPADDING", (0, 0), (-1, -1), 8),
        ("GRID", (0, 0), (-1, -1), 0.3, GRAY),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, LIGHT_GRAY]),
    ]))
    story.append(kpi_tbl)
    story.append(Spacer(1, 12))

    story.append(Paragraph("<b>开发里程碑</b>", h3))

    ms_data = [
        [Paragraph("<b>阶段</b>", body),
         Paragraph("<b>交付物</b>", body),
         Paragraph("<b>状态</b>", body)],
        [Paragraph("Stage 8 自审闭环升级", small),
         Paragraph("AI 自审-自改 2 轮循环，8 分质量门槛", small),
         Paragraph("<font color='#2E8540'><b>✅ 已完成</b></font>", small)],
        [Paragraph("品类树与打分标尺", small),
         Paragraph("3 大类 7 叶子品类树 + 基于 5 个评分范例的统一标尺", small),
         Paragraph("📝 待开发", small)],
        [Paragraph("被动入库 + 自动评分", small),
         Paragraph("Stage 5 爬完竞品自动归档 + AI 评分", small),
         Paragraph("📝 待开发", small)],
        [Paragraph("主动搜索 Agent", small),
         Paragraph("品类样本不足时自动触发抓取", small),
         Paragraph("📝 待开发", small)],
        [Paragraph("50/30/20 配比写作 Prompt 重构", small),
         Paragraph("Stage 8 prompt 按新配比 + 两段式参考重写", small),
         Paragraph("📝 待开发", small)],
        [Paragraph("新品类自动扩展", small),
         Paragraph("上新品时自动建议/建叶子，人工一键确认", small),
         Paragraph("📝 待开发", small)],
    ]
    ms_tbl = Table(ms_data, colWidths=[55 * mm, 67 * mm, 30 * mm])
    ms_tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), BLUE),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("GRID", (0, 0), (-1, -1), 0.3, GRAY),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, LIGHT_GRAY]),
    ]))
    story.append(ms_tbl)
    story.append(Spacer(1, 18))

    # Footer
    story.append(Paragraph(
        "<font color='#888888'>—— 本文档用于项目进展汇报 · "
        "技术细节与代码实现以项目仓库为准 ——</font>",
        ParagraphStyle("footer", parent=small, alignment=TA_CENTER)))

    doc.build(story)
    print(f"PDF generated: {OUTPUT}")


if __name__ == "__main__":
    build()
