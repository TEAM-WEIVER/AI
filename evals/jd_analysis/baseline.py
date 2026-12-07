"""Rule-based JD analyzer used as a floor for the LLM analyzer. No model calls.

It reads section headers and keywords only, so it is expected to fail on prose JDs,
headerless pastes and paraphrased requirements. Output follows contract ① and adds `quote`.
"""
import re

SECTION_PATTERNS = [
    ("RESP", r"주요\s*업무|담당\s*(할\s*)?업무|이런\s*일을|하는\s*일|업무\s*내용|responsibilit|what\s+you'?ll\s+do"),
    ("PREF", r"우대|nice\s*to\s*have|preferred|bonus\s*points"),
    ("REQ", r"자격\s*요건|지원\s*자격|필수|이런\s*분을|requirements?|qualifications?"),
    ("CULTURE", r"인재상|일하는\s*방식|이렇게\s*일해요|핵심\s*가치|culture"),
    ("STACK", r"기술\s*스택|사용\s*기술|tech\s*stack"),
    ("NOISE", r"복리\s*후생|전형|접수|근무\s*(지|조건|형태)|급여|혜택|채용\s*절차"),
]
PREFERRED_HINT = re.compile(r"우대|좋아요|좋습니다|반가워|더\s*좋|plus|nice to have", re.I)
EXPERIENCE_ONLY = re.compile(r"^(학력\s*무관[, ]*)?(경력|신입)[^가-힣a-z]*.{0,12}(이상|가능|무관|우대합니다)?$", re.I)

# Display name -> aliases searched in text (lower case). Longer names are matched first.
SKILLS = {
    "Spring Boot": ["spring boot", "springboot", "스프링부트"], "Spring": ["spring", "스프링"],
    "Java": ["java", "자바"], "Kotlin": ["kotlin", "코틀린"], "Python": ["python", "파이썬"],
    "Go": ["go", "golang"], "C++": ["c++"], "TypeScript": ["typescript"], "JavaScript": ["javascript"],
    "Node.js": ["node.js", "nodejs"], "NestJS": ["nestjs"], "React": ["react", "react.js"],
    "Next.js": ["next.js", "nextjs"], "Vue": ["vue", "vue.js"], "HTML": ["html"], "CSS": ["css"],
    "Swift": ["swift"], "SwiftUI": ["swiftui"], "iOS": ["ios"], "Android": ["android"],
    "Jetpack Compose": ["jetpack compose"], "Coroutine": ["coroutine"], "Flow": ["flow"],
    "MySQL": ["mysql"], "PostgreSQL": ["postgresql", "postgres"], "MongoDB": ["mongodb"],
    "Redis": ["redis"], "Kafka": ["kafka"], "JPA": ["jpa"], "SQL": ["sql"],
    "AWS": ["aws"], "Kubernetes": ["kubernetes", "k8s", "쿠버네티스", "cka"], "Docker": ["docker"],
    "Terraform": ["terraform"], "Prometheus": ["prometheus"], "Grafana": ["grafana"],
    "Linux": ["linux", "리눅스"], "Git": ["git"], "gRPC": ["grpc"],
    "Spark": ["spark"], "Airflow": ["airflow"], "BigQuery": ["bigquery"], "Redshift": ["redshift"],
    "PyTorch": ["pytorch"], "Machine Learning": ["머신러닝", "machine learning"], "LLM": ["llm"],
    "RAG": ["rag"], "pgvector": ["pgvector"], "Unreal Engine": ["unreal engine", "언리얼"],
    "Shader": ["셰이더", "shader"], "WebGL": ["webgl"], "Canvas": ["canvas"],
}
ROLE_RULES = [
    ("MOBILE", r"android|ios|모바일\s*앱\s*개발|flutter|swift"),
    ("FULLSTACK", r"풀스택|full\s*-?stack"),
    ("FRONTEND", r"프론트|front\s*-?end"),
    ("DATA_ENGINEERING", r"데이터\s*엔지니어|data\s*engineer"),
    ("AI_ML", r"llm|머신러닝|machine learning|ai\s*엔지니어|ml\s*엔지니어"),
    ("DEVOPS_INFRA", r"devops|인프라|플랫폼\s*엔지니어|sre"),
    ("GAME", r"게임|unreal|unity"),
    ("QA", r"\bqa\b|테스트\s*엔지니어"),
    ("SECURITY", r"보안|security"),
    ("EMBEDDED", r"임베디드|embedded|펌웨어"),
    ("BACKEND", r"백엔드|back\s*-?end|서버"),
]
NON_DEV_JOBS = [("PLANNING", r"기획|\bpm\b|\bpo\b|프로덕트\s*매니저"), ("DESIGN", r"디자이너|디자인")]


def _strip_bullet(line):
    return re.sub(r"^[\s\-·•*▪●◦]+", "", line).strip()


def _section_of(line):
    """Return the section a header line opens, or None for a content line."""
    bare = re.sub(r"[\[\]【】()<>:：#]", " ", line).strip()
    if not bare or len(bare) > 25 or re.match(r"^[\-·•*]", line.strip()):
        return None
    for name, pattern in SECTION_PATTERNS:
        if re.search(pattern, bare, re.I):
            return name
    return None


def _find_skills(text):
    lower, found = text.lower(), []
    for name, aliases in sorted(SKILLS.items(), key=lambda kv: -max(len(a) for a in kv[1])):
        for alias in aliases:
            pattern = re.escape(alias) if not alias[0].isalnum() else rf"(?<![a-z0-9]){re.escape(alias)}(?![a-z0-9])"
            m = re.search(pattern, lower)
            if m:
                found.append(name)
                lower = lower[:m.start()] + " " * (m.end() - m.start()) + lower[m.end():]
                break
    return found


def _experience(text):
    if re.search(r"경력\s*무관|경력은\s*따지지|신입\s*/\s*경력|경력\s*/\s*신입", text):
        return {"type": "ANY", "min_years": None}
    if re.search(r"신입", text):
        return {"type": "ENTRY", "min_years": None}
    m = re.search(r"(\d+)\s*년\s*(이상|↑)|경력\s*(\d+)\s*년|(\d+)\+?\s*years", text)
    if m:
        years = int(next(g for g in m.groups() if g and g.isdigit()))
        return {"type": "EXPERIENCED", "min_years": years}
    return {"type": "UNKNOWN", "min_years": None}


def analyze(company_name, position_name, description, url=None):
    lines = [line for line in description.splitlines() if line.strip()]
    section, requirements, responsibilities, culture, stack_lines = None, [], [], [], []
    for raw in lines:
        opened = _section_of(raw)
        if opened:
            section = opened
            continue
        line = _strip_bullet(raw)
        if section in ("REQ", "PREF"):
            if EXPERIENCE_ONLY.match(line) and not _find_skills(line):
                continue
            kind = "PREFERRED" if section == "PREF" or PREFERRED_HINT.search(line) else "REQUIRED"
            requirements.append({"kind": kind, "text": line, "quote": line, "skills": _find_skills(line)})
        elif section == "RESP":
            responsibilities.append(line)
        elif section == "CULTURE":
            culture.append(line)
        elif section == "STACK":
            stack_lines.append(line)

    if len(description.strip()) < 60 or not requirements:
        return {"jd_status": "INSUFFICIENT", "job": None, "role": None, "experience_level": None,
            "responsibilities": [], "requirements": [], "tech_stack": [], "culture_signals": []}

    level = {}
    for r in requirements:
        for s in r["skills"]:
            if r["kind"] == "REQUIRED" or level.get(s) != "REQUIRED":
                level[s] = r["kind"]
    for s in _find_skills("\n".join(responsibilities + stack_lines)):
        level.setdefault(s, "MENTIONED")

    title = f"{position_name}\n{description}".lower()
    job = next((j for j, p in NON_DEV_JOBS if re.search(p, position_name.lower())), "DEVELOPER")
    if job == "DEVELOPER":
        role = next((r for r, p in ROLE_RULES if re.search(p, position_name.lower())), None) \
            or next((r for r, p in ROLE_RULES if re.search(p, title)), "OTHER_DEV")
    else:
        role = position_name
    return {
        "jd_status": "OK", "job": job, "role": role, "experience_level": _experience(description),
        "responsibilities": responsibilities, "requirements": requirements,
        "tech_stack": [{"skill": s, "level": lv} for s, lv in level.items()],
        "culture_signals": [{"text": c, "source": "JD", "source_url": None} for c in culture],
    }


def predict(cases):
    return {c["id"]: analyze(**c["input"]) for c in cases}
