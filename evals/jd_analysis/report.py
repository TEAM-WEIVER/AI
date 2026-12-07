"""Render JD analysis eval results as one self-contained HTML file.

The page embeds JD text, so reports built with private cases must stay local (`reports/` is ignored).
"""
from datetime import datetime
from html import escape

from evals.jd_analysis.scoring import aggregate

REQ_STATUS = {
    "match": ("일치", "ok"), "wrong_kind": ("필수/우대 틀림", "warn"), "missed": ("놓침", "bad"),
    "extra": ("오탐", "bad"), "leak": ("주요업무 유입", "leak"), "ignored": ("판정 제외", "mute"),
    "invented": ("지어냄", "bad"),
}
TECH_STATUS = {"match": ("일치", "ok"), "wrong_level": ("수준 틀림", "warn"),
    "missed": ("놓침", "bad"), "extra": ("오탐", "bad")}
KIND_LABEL = {"REQUIRED": "필수", "PREFERRED": "우대", "MENTIONED": "언급", None: "-"}
TRAP_LABEL = {
    "clean_sections": "정돈된 섹션", "entry_level": "신입", "portal_noise": "포털 메뉴 잡음",
    "benefits_salary_noise": "복리후생·급여 잡음", "preferred_inside_requirements": "자격요건 속 우대",
    "tech_in_responsibilities": "주요업무 속 기술", "no_section_headers": "섹션 제목 없음",
    "image_only_posting": "이미지 공고", "too_short": "너무 짧음", "non_developer": "개발 외 직군",
    "culture_section": "인재상 포함", "preferred_experience_years": "경력 우대 문구",
    "english_mixed": "영어 혼합", "entry_or_experienced": "신입/경력",
}

CSS = """
:root{--bg:#f7f7f5;--panel:#fff;--ink:#1d1d1f;--sub:#6b6b70;--line:#e4e4e0;--accent:#3b5bdb;
--ok:#2f9e44;--ok-bg:#ebfbee;--warn:#e67700;--warn-bg:#fff4e6;--bad:#e03131;--bad-bg:#fff5f5;
--leak:#7048e8;--leak-bg:#f3f0ff;--mute:#868e96;--mute-bg:#f1f3f5;--code:#f1f1ee}
@media (prefers-color-scheme:dark){:root:not([data-theme="light"]){--bg:#141416;--panel:#1c1c1f;--ink:#ececef;
--sub:#9b9ba3;--line:#2c2c31;--accent:#7c93ff;--ok:#69db7c;--ok-bg:#16301d;--warn:#ffa94d;--warn-bg:#33240f;
--bad:#ff8787;--bad-bg:#3a1a1a;--leak:#b197fc;--leak-bg:#261d40;--mute:#adb5bd;--mute-bg:#26262b;--code:#232327}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);
font:15px/1.55 -apple-system,BlinkMacSystemFont,"Apple SD Gothic Neo","Pretendard","Noto Sans KR",sans-serif}
main{max-width:1120px;margin:0 auto;padding:32px 16px 64px}
h1{font-size:24px;margin:0 0 4px}h2{font-size:17px;margin:36px 0 12px}
.meta{color:var(--sub);font-size:13px}.note{background:var(--warn-bg);color:var(--ink);border-left:3px solid var(--warn);
padding:10px 14px;border-radius:6px;margin:16px 0;font-size:14px}
.cards{display:grid;grid-template-columns:repeat(auto-fill,minmax(170px,1fr));gap:10px}
.card{background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:12px 14px}
.card .k{font-size:12px;color:var(--sub)}.card .v{font-size:24px;font-weight:650;margin-top:2px;font-variant-numeric:tabular-nums}
.card .d{font-size:12px;color:var(--sub)}
.v.good{color:var(--ok)}.v.mid{color:var(--warn)}.v.low{color:var(--bad)}
table{width:100%;border-collapse:collapse;background:var(--panel);border:1px solid var(--line);border-radius:10px;overflow:hidden;font-size:14px}
th,td{padding:8px 10px;border-bottom:1px solid var(--line);text-align:left;vertical-align:top}
th{font-size:12px;color:var(--sub);font-weight:600;background:var(--code)}td.n{text-align:right;font-variant-numeric:tabular-nums}
tr:last-child td{border-bottom:0}.scroll{overflow-x:auto}
.chip{display:inline-block;font-size:11px;padding:1px 7px;border-radius:99px;background:var(--mute-bg);color:var(--sub);margin:1px 2px 1px 0;white-space:nowrap}
.b{display:inline-block;font-size:11px;font-weight:600;padding:1px 7px;border-radius:5px;white-space:nowrap}
.b.ok{color:var(--ok);background:var(--ok-bg)}.b.warn{color:var(--warn);background:var(--warn-bg)}
.b.bad{color:var(--bad);background:var(--bad-bg)}.b.leak{color:var(--leak);background:var(--leak-bg)}
.b.mute{color:var(--mute);background:var(--mute-bg)}
.filters{margin:0 0 10px}.filters button{font:inherit;font-size:13px;border:1px solid var(--line);background:var(--panel);
color:var(--ink);border-radius:7px;padding:4px 10px;cursor:pointer;margin-right:6px}
.filters button[aria-pressed="true"]{border-color:var(--accent);color:var(--accent)}
details.case{background:var(--panel);border:1px solid var(--line);border-radius:10px;margin:8px 0}
details.case>summary{cursor:pointer;padding:10px 14px;display:flex;gap:10px;align-items:center;flex-wrap:wrap;list-style:none}
details.case>summary::-webkit-details-marker{display:none}
details.case>summary::before{content:"▸";color:var(--sub)}details.case[open]>summary::before{content:"▾"}
.cid{font-weight:600;font-family:ui-monospace,Menlo,monospace;font-size:13px}.spacer{flex:1}
.body{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1.3fr);gap:16px;padding:0 14px 14px}
@media (max-width:820px){.body{grid-template-columns:1fr}}
pre{white-space:pre-wrap;word-break:break-word;background:var(--code);border-radius:8px;padding:12px;margin:0;
font:13px/1.6 ui-monospace,Menlo,monospace;max-height:520px;overflow:auto}
h3{font-size:13px;color:var(--sub);margin:12px 0 6px;font-weight:600}h3:first-child{margin-top:0}
.req td{font-size:13px}.q{color:var(--sub);font-size:12px}
.fields td:first-child{color:var(--sub);width:90px}
"""

JS = """
document.querySelectorAll('.filters button').forEach(b=>b.addEventListener('click',()=>{
document.querySelectorAll('.filters button').forEach(x=>x.setAttribute('aria-pressed',x===b));
const f=b.dataset.f;document.querySelectorAll('details.case').forEach(d=>{
d.hidden=f==='issues'?d.dataset.issues==='0':f==='all'?false:d.dataset.source!==f;});}));
"""


def _pct(v):
    return "-" if v is None else f"{v * 100:.0f}%"


def _tone(v):
    return "" if v is None else "good" if v >= 0.9 else "mid" if v >= 0.7 else "low"


def _card(label, value, detail=""):
    return (f'<div class="card"><div class="k">{escape(label)}</div>'
        f'<div class="v {_tone(value)}">{_pct(value)}</div><div class="d">{escape(detail)}</div></div>')


def _cards(s):
    rq, pf, ts = s["requirements_required"], s["requirements_preferred"], s["tech_stack"]
    leak = s["responsibility_leak_rate"]
    return "".join([
        _card("필수 요건 F1", rq["f1"], f"정밀 {_pct(rq['precision'])} · 재현 {_pct(rq['recall'])}"),
        _card("우대 요건 F1", pf["f1"], f"정밀 {_pct(pf['precision'])} · 재현 {_pct(pf['recall'])}"),
        _card("필수/우대 구분", s["requirement_kind_accuracy"], "짝지어진 요건 기준"),
        ('<div class="card"><div class="k">주요업무 유입률</div>'
         f'<div class="v {_tone(None if leak is None else 1 - leak)}">{_pct(leak)}</div>'
         '<div class="d">낮을수록 좋음</div></div>'),
        _card("기술스택 F1", ts["f1"], f"수준 일치 {_pct(s['tech_level_accuracy'])}"),
        _card("본문 부족 판정", s["jd_status"]["rate"], f"{s['jd_status']['correct']}/{s['jd_status']['total']}"),
        _card("직군·직무", s["role"]["rate"], f"직군 {_pct(s['job']['rate'])}"),
        _card("경력 수준", s["experience_type"]["rate"], f"연차 {_pct(s['experience_years']['rate'])}"),
    ])


def _case_counts(result):
    reqs = result["details"]["requirements"]
    count = lambda *st: sum(d["status"] in st for d in reqs)
    tech = result["details"]["tech"]
    issues = count("wrong_kind", "missed", "extra", "leak", "invented") + sum(t["status"] != "match" for t in tech)
    for key in ("jd_status_correct", "job_correct", "role_correct", "experience_type_correct",
            "experience_years_correct", "culture_correct", "insufficient_clean"):
        if key in result and not result[key]:
            issues += 1
    return {"match": count("match"), "gold": count("match", "wrong_kind", "missed"),
        "missed": count("missed"), "extra": count("extra", "invented"), "leak": count("leak"),
        "wrong_kind": count("wrong_kind"), "issues": issues}


def _mark(ok):
    return '<span class="b ok">맞음</span>' if ok else '<span class="b bad">틀림</span>'


def _fields(gold, pred, result):
    if gold["jd_status"] != "OK":
        return (f'<table class="fields"><tr><td>jd_status</td><td>정답 {escape(gold["jd_status"])} · '
            f'예측 {escape(str((pred or {}).get("jd_status")))} {_mark(result["jd_status_correct"])}</td></tr></table>')
    pred = pred or {}
    pe, ge = pred.get("experience_level") or {}, gold["experience_level"]
    rows = [
        ("jd_status", gold["jd_status"], pred.get("jd_status"), result["jd_status_correct"]),
        ("직군", gold["job"], pred.get("job"), result["job_correct"]),
        ("직무", gold["role"], pred.get("role"), result["role_correct"]),
        ("경력", f'{ge["type"]} / {ge["min_years"]}', f'{pe.get("type")} / {pe.get("min_years")}',
            result["experience_type_correct"] and result["experience_years_correct"]),
        ("JD 인재상", "있음" if gold["culture_in_jd"] else "없음",
            "있음" if any(c.get("source") == "JD" for c in pred.get("culture_signals") or []) else "없음",
            result["culture_correct"]),
    ]
    return '<table class="fields">' + "".join(
        f"<tr><td>{escape(k)}</td><td>정답 {escape(str(g))} · 예측 {escape(str(p))} {_mark(ok)}</td></tr>"
        for k, g, p, ok in rows) + "</table>"


def _req_table(details):
    if not details:
        return '<p class="meta">요건 없음</p>'
    order = ["missed", "wrong_kind", "leak", "extra", "invented", "ignored", "match"]
    rows = []
    for d in sorted(details, key=lambda d: order.index(d["status"])):
        label, tone = REQ_STATUS[d["status"]]
        gold = escape(d.get("gold") or "") + (f' <span class="chip">{KIND_LABEL[d.get("gold_kind")]}</span>' if d.get("gold") else "")
        pred = escape(d.get("pred") or "") + (f' <span class="chip">{KIND_LABEL.get(d.get("kind"), "-")}</span>' if d.get("pred") else "")
        if d.get("quote") and d.get("quote") != d.get("pred"):
            pred += f'<div class="q">원문: {escape(d["quote"])}</div>'
        rows.append(f'<tr><td><span class="b {tone}">{label}</span></td><td>{gold or "-"}</td><td>{pred or "-"}</td></tr>')
    return ('<div class="scroll"><table class="req"><tr><th>판정</th><th>정답</th><th>예측</th></tr>'
        + "".join(rows) + "</table></div>")


def _tech_table(details):
    if not details:
        return '<p class="meta">기술 없음</p>'
    rows = "".join(
        f'<tr><td>{escape(t["skill"])}</td><td>{KIND_LABEL.get(t["gold"], "-")}</td>'
        f'<td>{KIND_LABEL.get(t["pred"], "-")}</td><td><span class="b {TECH_STATUS[t["status"]][1]}">'
        f'{TECH_STATUS[t["status"]][0]}</span></td></tr>' for t in details)
    return f'<div class="scroll"><table><tr><th>기술</th><th>정답</th><th>예측</th><th>판정</th></tr>{rows}</table></div>'


def _case_block(case, pred, result):
    c = _case_counts(result)
    source = case.get("source", "synthetic")
    traps = "".join(f'<span class="chip">{escape(TRAP_LABEL.get(t, t))}</span>' for t in case.get("traps", []))
    status = ('<span class="b ok">문제 없음</span>' if c["issues"] == 0
        else f'<span class="b bad">문제 {c["issues"]}</span>')
    summary = (f'<span class="cid">{escape(case["id"])}</span><span class="chip">{escape(source)}</span>{traps}'
        f'<span class="spacer"></span><span class="meta">요건 {c["match"]}/{c["gold"]}</span>{status}')
    inp = case["input"]
    left = (f'<h3>입력 · {escape(inp["company_name"])} / {escape(inp["position_name"])}</h3>'
        f'<pre>{escape(inp["description"])}</pre>')
    right = (f"<h3>필드</h3>{_fields(case['gold'], pred, result)}"
        f"<h3>요건</h3>{_req_table(result['details']['requirements'])}"
        f"<h3>기술스택</h3>{_tech_table(result['details']['tech'])}")
    return (f'<details class="case" data-source="{escape(source)}" data-issues="{c["issues"]}">'
        f'<summary>{summary}</summary><div class="body"><div>{left}</div><div>{right}</div></div></details>')


def _overview(cases, results):
    rows = []
    for case in cases:
        c = _case_counts(results[case["id"]])
        r = results[case["id"]]
        rows.append(
            f'<tr><td class="cid">{escape(case["id"])}</td><td>{escape(case.get("source", "synthetic"))}</td>'
            f'<td>{_mark(r["jd_status_correct"])}</td><td class="n">{c["match"]}/{c["gold"]}</td>'
            f'<td class="n">{c["wrong_kind"]}</td><td class="n">{c["missed"]}</td><td class="n">{c["extra"]}</td>'
            f'<td class="n">{c["leak"]}</td><td class="n">{c["issues"]}</td></tr>')
    return ('<div class="scroll"><table><tr><th>케이스</th><th>출처</th><th>본문 판정</th><th>요건 일치</th>'
        '<th>구분 틀림</th><th>놓침</th><th>오탐</th><th>업무 유입</th><th>문제 합계</th></tr>'
        + "".join(rows) + "</table></div>")


def render(cases, predictions, results, *, prediction_label, note=None):
    summary = aggregate(results)
    sources = sorted({c.get("source", "synthetic") for c in cases})
    by_source = ""
    if len(sources) > 1:
        by_source = "<h2>출처별</h2>" + "".join(
            f"<h3>{escape(src)}</h3><div class='cards'>"
            + _cards(aggregate({c['id']: results[c['id']] for c in cases if c.get('source', 'synthetic') == src}))
            + "</div>" for src in sources)
    buttons = ['<button data-f="all" aria-pressed="true">전체</button>',
        '<button data-f="issues" aria-pressed="false">문제 있는 케이스만</button>']
    buttons += [f'<button data-f="{escape(s)}" aria-pressed="false">{escape(s)}</button>' for s in sources] if len(sources) > 1 else []
    counts = ", ".join(f"{escape(s)} {sum(c.get('source', 'synthetic') == s for c in cases)}건" for s in sources)
    return f"""<!doctype html><html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>JD 분석 평가</title>
<style>{CSS}</style></head><body><main>
<h1>JD 분석 평가 리포트</h1>
<div class="meta">예측: {escape(prediction_label)} · 케이스 {len(cases)}건({counts}) · {datetime.now():%Y-%m-%d %H:%M} 생성 · WEI-16 ①</div>
{f'<div class="note">{escape(note)}</div>' if note else ''}
<h2>전체 지표</h2><div class="cards">{_cards(summary)}</div>
{by_source}
<h2>케이스 요약</h2>{_overview(cases, results)}
<h2>케이스 상세</h2><div class="filters">{''.join(buttons)}</div>
{''.join(_case_block(c, predictions.get(c['id']), results[c['id']]) for c in cases)}
</main><script>{JS}</script></body></html>
"""
