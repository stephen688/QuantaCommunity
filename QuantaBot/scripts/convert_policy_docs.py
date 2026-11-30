"""GDUFS Skill 知识库 → QuantaBot 政策文档转换脚本。

从 ~/.codex/skills/gdufs-campus/data/*.json 读取,
按"框框用途"筛选并改写为自包含的自然语言政策文档,
输出 demo0 POST /bot/knowledge/policy-docs 可直接录入的 JSON。

转换原则(与 Phase0 C-3 契约及 P0 断言第 5 条对齐):
1. 一条主题一个 docId,正文自包含(无"上述/见附件"指代);
2. _provenance 的 risk_level 翻译进正文口径:
   - official/critical → 保留数字,附"以学校当年通知为准";
   - community         → 改写为"有学长学姐反映……以官方为准",或排除;
3. 分数线(valid_until 已过期 + 面向考生)不转;
4. skill 运维元数据(source_registry/update_manifest)不转。
"""

import json
import sys
from pathlib import Path

DATA_DIR = Path.home() / ".codex/skills/gdufs-campus/data"
OUT_PATH = Path(__file__).with_name("policy-docs-output.json")

MODELS = {}


def load(name: str):
    return json.loads((DATA_DIR / name).read_text(encoding="utf-8"))


def doc(doc_id: str, title: str, content: str) -> dict:
    assert len(doc_id) <= 64, f"docId 超长: {doc_id}"
    assert len(title) <= 200, f"title 超长: {title}"
    assert content.strip(), f"content 为空: {doc_id}"
    return {"docId": doc_id, "title": title, "content": content.strip()}


def list_items(value) -> list:
    """把 dict-of-blocks 或 list 统一摊平成条目列表。"""
    if isinstance(value, list):
        return value
    return list(value.values())


# ---------------------------------------------------------------- admission
def convert_admission() -> list[dict]:
    a = load("admission.json")
    docs = []

    # 1. 奖学金
    sch = a["scholarships"]
    lines = ["以下为广东外语外贸大学奖学金政策(2025 年数据,每年名额与评选细则以学校当年评审通知为准)。", ""]
    for s in sch.get("national", []):
        cond = "、".join(s.get("conditions", []))
        lines.append(f"· {s['name']}:{s['amount']}{s.get('unit', '元/人')},"
                     f"名额 {s.get('quota', '以当年下达为准')} 人(2025 年)。申请条件:{cond}。")
    uni = sch.get("university_scholarships", [])
    if uni:
        lines.append("")
        lines.append("校级奖学金:")
        for s in uni:
            lines.append(f"· {s['name']}:{s['amount']} 元/人,评定比例 {s.get('rate', '以当年通知为准')}。")
    docs.append(doc("policy-scholarship", "奖学金政策(国家与校级)",
                    "\n".join(lines)))

    # 2. 助学金与贷款
    aid = a["financial_aid"]
    lines = ["以下为家庭经济学生资助政策(2025 年数据,具体以学校学生资助中心当年通知为准)。", "",
             "助学金:"]
    for g in aid.get("grants", []):
        lines.append(f"· {g['name']}:{g['amount']}。")
    lines.append("")
    lines.append("助学贷款:")
    for lo in aid.get("loans", []):
        lines.append(f"· {lo['name']}:{lo['amount']}。")
    docs.append(doc("policy-financial-aid", "助学金与助学贷款政策", "\n".join(lines)))

    # 3. 学费与缴费
    tf = a["tuition_fees"]
    lines = ["以下为学费收费标准(2026 年,以录取通知书及财务处最新公示为准)。", ""]
    for c in tf.get("categories", []):
        lines.append(f"· {c['type']}:{c['fee']} {c.get('unit', '元/生·学年')}。")
    if tf.get("note"):
        lines.append("")
        lines.append(f"缴费规定:{tf['note']}。")
    pay = a.get("payment_methods", {})
    if pay:
        lines.append("")
        lines.append(f"缴费方式:{json.dumps(pay, ensure_ascii=False)[:200] if isinstance(pay, str) else '见财务处缴费指引'}。")
    docs.append(doc("policy-tuition", "学费标准与缴费规定", "\n".join(lines)))

    # 4. 新生报到(green_channel 属政策,report 日期类事实保留但标注时效)
    fr = a["freshman_registration"]
    ws = fr.get("welcome_system", {})
    lines = ["以下为新生报到相关制度(2026 级,供高年级学生回答学弟妹咨询参考)。", "",
             f"· 迎新系统:{ws.get('url', 'yx.gdufs.edu.cn')},功能包括{'、'.join(ws.get('functions', []))}。"
             f"登录方式:{ws.get('login', '')}。",
             f"· 报到模式:{fr.get('mode', '')}。",
             f"· 绿色通道:{fr.get('green_channel', '')}。"]
    docs.append(doc("policy-freshman-registration", "新生报到制度与绿色通道", "\n".join(lines)))
    return docs


# ---------------------------------------------------------------- majors
def convert_majors() -> list[dict]:
    m = load("majors.json")
    docs = []

    tp = m.get("transfer_policy", {})
    lines = ["以下为转专业政策(依据广外校〔2025〕37 号文件,2025 年 12 月 11 日新办法)。",
             "本摘要仅供参考,具体考核内容与时间安排以教务部当年通知为准。", ""]
    lines.append("转专业机会共四次:")
    for op in tp.get("four_opportunities", []):
        desc = op.get("description", "按学校规定申请")
        lines.append(f"· 第 {op['order']} 次:{op['time']}——{desc}。")
    lines.append("")
    lines.append("核心规则:")
    for r in tp.get("core_rules", []):
        lines.append(f"· {r}。")
    docs.append(doc("policy-major-transfer", "转专业政策", "\n".join(lines)))

    dd = m.get("double_degree_projects", {})
    if dd:
        lines = ["以下为双学士学位项目信息(项目每年动态调整,以当年招生章程与教务通知为准)。", ""]
        lines.append(f"· 项目建设:{dd.get('description', '')}。")
        diploma = dd.get("diploma_feature", "")
        if diploma:
            lines.append(f"· 毕业证书:{diploma}。")
        projects = dd.get("projects_2026", [])
        if projects:
            lines.append(f"· 2026 年项目({len(projects)} 项):{'、'.join(projects)}。")
        docs.append(doc("policy-double-degree", "双学士学位项目", "\n".join(lines)))
    return docs


# ---------------------------------------------------------------- campus
def convert_campus() -> list[dict]:
    c = load("campus.json")
    docs = []
    lines = ["以下为校区基本信息(每学年核验,以学校后勤最新通知为准)。", ""]
    for campus in c.get("campuses", []):
        lines.append(f"· {campus.get('name', '')}({campus.get('positioning', '')}):"
                     f"地址 {campus.get('address', '')}。")
    shuttle = c.get("shuttle_bus", {})
    if shuttle:
        lines.append("")
        lines.append(f"校区班车:{shuttle.get('route', '北校区↔南校区')},"
                     f"车程约 {shuttle.get('duration_minutes', 40)} 分钟,"
                     f"乘车点:北校区 {shuttle.get('boarding_points', {}).get('north', '清雅园')}、"
                     f"南校区 {shuttle.get('boarding_points', {}).get('south', '博学楼A座')}。"
                     f"班次时刻以后勤服务中心(电话 {shuttle.get('service_center_phone', '36206181')})最新公示为准。")
    docs.append(doc("policy-campus-shuttle", "校区分布与班车", "\n".join(lines)))
    return docs


# ---------------------------------------------------------------- life_guide
def convert_life_guide() -> list[dict]:
    l = load("life_guide.json")
    docs = []

    # 宿舍:房型为官方(2026 年南校确认),社区经验部分降口径
    d = l.get("dormitory", {})
    south = d.get("south_campus", {})
    lines = ["以下为宿舍配置信息(2026 年南校区数据,宿舍条件可能随楼栋与当年分配调整,以宿舍管理中心为准)。", ""]
    if south:
        lines.append(f"· 南校区:{south.get('room_type', '')},床位 {south.get('bed_size', '')},"
                     f"设施:{'、'.join(south.get('facilities', []))}。")
    north = d.get("north_campus", {})
    if north:
        lines.append(f"· 北校区:{north.get('room_type', '以北校区宿管最新说明为准')}。")
    docs.append(doc("policy-dormitory", "宿舍配置", "\n".join(lines)))

    # 校园网
    n = l.get("campus_network", {})
    if n:
        lines = ["以下为校园网络办理与使用信息(以现代教育技术中心最新通知为准)。", "",
                 f"· 网络:{n.get('name', 'GDUFS-Auto')}。"]
        for key, label in (("supply_hours", "供电/供网时间"), ("devices", "设备数限制"),
                           ("recharge", "充值方式")):
            if n.get(key):
                lines.append(f"· {label}:{n[key]}。")
        cs = n.get("charging_standard", {})
        if cs:
            lines.append(f"· 资费:{cs.get('monthly', '?')} 元/月,"
                         f"{cs.get('half_year', '?')} 元/半年,{cs.get('yearly', '?')} 元/年。")
        docs.append(doc("policy-campus-network", "校园网络", "\n".join(lines)))

    # 医疗服务
    med = l.get("medical_service", {})
    ct = load("contacts.json")
    hospital = ct.get("hospital_info", {})
    lines = ["以下为校内医疗服务信息(以校医院最新公示为准)。", ""]
    for campus_key, info in hospital.items():
        if isinstance(info, dict):
            lines.append(f"· {'北校区' if campus_key == 'north' else campus_key}校医室:"
                         f"位于{info.get('location', '见校医院公告')},"
                         f"设{'、'.join(info.get('departments', [])[:6])}等科室。"
                         f"就诊时间与挂号方式以校医院公告为准。")
    if med.get("reference"):
        lines.append(f"· 补充说明:{med['reference']}。")
    docs.append(doc("policy-medical", "校内医疗服务", "\n".join(lines)))

    # 学习场所
    st = l.get("study_places", {})
    if st:
        lines = ["以下为校内自习与学习场所信息(开放时间以各场馆当期公告为准)。", ""]
        lib = st.get("library_system", {})
        if lib:
            lines.append(f"· 图书馆:两校区馆舍总面积约 {lib.get('total_area_sqm', '?')} 平方米,"
                         f"阅览座位 {lib.get('reading_seats', '?')} 个,"
                         f"开放时间 {lib.get('open_hours', '以馆内公告为准')}。")
        for key, v in st.items():
            if key in ("section", "library_system"):
                continue
            if isinstance(v, dict):
                name = v.get("name", key)
                desc = v.get("description", v.get("note", ""))
                if desc:
                    lines.append(f"· {name}:{desc}")
            elif isinstance(v, str):
                lines.append(f"· {key}:{v}")
        docs.append(doc("policy-study-places", "学习场所", "\n".join(lines)))
    return docs


# ---------------------------------------------------------------- contacts
def convert_contacts() -> list[dict]:
    ct = load("contacts.json")
    docs = []
    lines = ["以下为各学院官网入口(网址可能变更,以学校官网最新公示为准)。", ""]
    for _code, info in ct.get("school_websites", {}).items():
        if isinstance(info, dict):
            lines.append(f"· {info.get('name', '')}:{info.get('url', '')}")
        else:
            lines.append(f"· {_code}:{info}")
    cc = ct.get("campus_card", {})
    if cc:
        lines.append("")
        lines.append("校园卡:")
        lines.append(f"· 功能:{'、'.join(cc.get('functions', []))}。")
        recharge = cc.get("recharge_methods", [])
        if recharge:
            paths = "、".join(r.get("name", "") for r in recharge if isinstance(r, dict))
            lines.append(f"· 充值渠道:{paths}。")
    docs.append(doc("policy-contacts", "学院官网与校园卡服务", "\n".join(lines)))
    return docs


# ---------------------------------------------------------------- schools
def convert_schools() -> list[dict]:
    s = load("schools.json")
    lines = ["以下为学校学院设置概况(学院调整以学校最新公示为准)。", ""]
    for school in s.get("schools", []):
        lines.append(f"· {school['name']}({school.get('campus', '') == 'north' and '北校区' or '南校区'}):"
                     f"{school.get('description', '')[:80]}")
    return [doc("policy-schools", "学院设置概况", "\n".join(lines))]


# ---------------------------------------------------------------- faq(按主题合并)
FAQ_THEME_MAP = {
    "宿舍生活": "faq-dormitory", "入学准备": "faq-freshman", "报到流程": "faq-freshman",
    "选课学业": "faq-academic", "学习场所": "faq-academic", "转专业": "faq-academic",
    "保研考研": "faq-academic", "英语考试": "faq-exam", "财务缴费": "faq-finance",
    "校园安全": "faq-safety", "心理健康": "faq-safety", "食堂餐饮": "faq-daily-life",
    "出行交通": "faq-daily-life", "社团活动": "faq-campus-life", "老生忠告": "faq-campus-life",
    "军训": "faq-campus-life", "兼职实习": "faq-career", "毕业就业": "faq-career",
    "国际交流": "faq-career",
}
FAQ_THEME_TITLE = {
    "faq-dormitory": "宿舍生活常见问答", "faq-freshman": "入学与报到常见问答",
    "faq-academic": "学业(选课/转专业/考研)常见问答", "faq-exam": "英语考试常见问答",
    "faq-finance": "财务缴费常见问答", "faq-safety": "校园安全与心理常见问答",
    "faq-daily-life": "日常生活(餐饮/出行)常见问答", "faq-campus-life": "校园生活常见问答",
    "faq-career": "实习就业与国际交流常见问答",
}


def convert_faq() -> list[dict]:
    f = load("faq.json")
    grouped: dict[str, list] = {}
    for faq in f.get("faqs", []):
        theme = FAQ_THEME_MAP.get(faq["category"])
        if theme is None:
            continue
        grouped.setdefault(theme, []).append(faq)

    docs = []
    for theme, faqs in grouped.items():
        lines = [f"以下为{FAQ_THEME_TITLE[theme]}汇总(经验性内容供参考,涉及政策处均以学校官方通知为准)。", ""]
        for faq in faqs:
            lines.append(f"问:{faq['question']}")
            lines.append(f"答:{faq['answer']}")
            lines.append("")
        docs.append(doc(theme, FAQ_THEME_TITLE[theme], "\n".join(lines)))
    return docs


def main():
    if not DATA_DIR.exists():
        sys.exit(f"找不到知识库目录: {DATA_DIR}")
    all_docs: list[dict] = []
    for converter in (convert_admission, convert_majors, convert_campus,
                      convert_life_guide, convert_contacts, convert_schools, convert_faq):
        all_docs.extend(converter())

    OUT_PATH.write_text(
        json.dumps(all_docs, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"共生成 {len(all_docs)} 篇政策文档 → {OUT_PATH}")
    for d in all_docs:
        print(f"  {d['docId']:<28} {d['title']}({len(d['content'])} 字)")


if __name__ == "__main__":
    main()
