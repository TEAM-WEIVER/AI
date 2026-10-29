"""Grounded starter generation; no online judge or best-of-N by default."""
import json
import re
import unicodedata

from pydantic import ValidationError
from models.portfolio import DirectStarterDraft, PortfolioTitleDraft
from modules.portfolio_grouping import STOP, key

DIRECT_PROMPT_VERSION="portfolio-direct-starter-v3"
ATTRIBUTION_CONFLICT=re.compile(
    r"사용하지|도입하지|사용한\s*적.{0,5}없|검토만|(?:팀원|팀에서|팀이).{0,40}(?:구현|담당|사용|도입)|"
    r"\b(?:did|do|does|have|has|was|were)\s+not\b|\bnever\s+(?:used|implemented)|"
    r"\bnot\s+(?:use|used|implement)|\bteammates?\b|\bteam\s+(?:used|implemented)",re.I)
MAX_QUESTION_CHARS=140


class StarterGenerationError(RuntimeError):
    pass


def source_spans(project, max_chars=700):
    """Non-overlapping source ranges; every non-whitespace character is retained."""
    spans=[]
    for page in project["pages"]:
        text=page["text"];start=0;number=0
        while start<len(text):
            end=min(start+max_chars,len(text))
            if end<len(text):
                boundary=text.rfind("\n",start+max_chars//2,end)
                if boundary>=0:end=boundary+1
            raw=text[start:end]
            left=start+len(raw)-len(raw.lstrip())
            right=end-(len(raw)-len(raw.rstrip()))
            if left<right:
                number+=1
                spans.append({"source_id":f'p{page["page"]:03d}_s{number:03d}',"page":page["page"],
                    "text":text[left:right],"start":left,"end":right,"text_sha256":page["text_sha256"],
                    "mixed":bool(page.get("mixed"))})
            start=end
    return spans


def normalized_text(value):
    return " ".join(unicodedata.normalize("NFC",value).split())


def usable_title(value):
    return (isinstance(value,str) and 2<=len(value)<=50 and value==value.strip()
        and not re.search(r"[\x00-\x1f<>?？]|https?://",value,re.I) and question_ok(value)
        and key(value) not in STOP
        and key(value) not in {"프로젝트","project","사용기술","기술스택","주요업무","담당업무","주요성과","프로젝트개요","intro","aboutme","미소속경험"}
        and not re.fullmatch(r"(?:프로젝트|project)\s*\d+",value,re.I)
        and not re.search(r"포트폴리오\s*\d+\s*쪽",value))


def project_reference(project, draft, catalog):
    """A verified service name wins; otherwise choose an evidenced description."""
    name=draft.project_name
    source=catalog.get(draft.project_name_source_id) if isinstance(draft.project_name_source_id,str) else None
    if usable_title(name) and source and normalized_text(name) in normalized_text(source["text"]):
        return {"kind":"source_name","label":name,"source_id":source["source_id"],
            "source_ids":[source["source_id"]],"page":source["page"],"verbatim":True}
    title=draft.project_description;ids=draft.project_description_source_ids
    if (not usable_title(title) or not isinstance(ids,list) or not 1<=len(ids)<=3
            or any(not isinstance(i,str) for i in ids) or len(ids)!=len(set(ids)) or any(i not in catalog for i in ids)):
        raise ValueError("No supported portfolio title")
    selected=[catalog[i] for i in ids]
    verbatim=any(normalized_text(title) in normalized_text(s["text"]) for s in selected)
    return {"kind":"descriptive_title","label":title,"source_ids":list(ids),"page":min(s["page"] for s in selected),
        "verbatim":verbatim,"description_origin":"source_text" if verbatim else "model_summary"}


def contextual_question(reference, body):
    body=re.sub(r"^(?:이|해당|본)?\s*프로젝트에서\s*", "",body.strip())
    return f'「{reference["label"]}」 프로젝트에 관해, '+body


def reference_evidence(catalog, ids):
    return [{"source_id":catalog[i]["source_id"],"page":catalog[i]["page"],"quote":catalog[i]["text"],
        "start":catalog[i]["start"],"end":catalog[i]["end"],"text_sha256":catalog[i]["text_sha256"]}
        for i in dict.fromkeys(ids)]


class DirectStarterQuestionPipeline:
    """One provider call for a whole project; no appeal extraction or ranking."""
    def __init__(self, generator=None):
        self.injected=generator is not None
        if generator is None:
            import dspy
            from signatures.portfolio import GenerateDirectStarterQuestion
            generator=dspy.ChainOfThought(GenerateDirectStarterQuestion)
        self.generate=generator

    def _call(self, module, **inputs):
        try:
            if self.injected:return module(**inputs)
            import dspy
            from modules.llm import use_portfolio_starter_lm
            # The open-ended starter JSON uses JSON mode immediately. Avoid
            # ChatAdapter's hidden second request after a formatting failure.
            with use_portfolio_starter_lm(), dspy.context(adapter=dspy.JSONAdapter()):
                return module(**inputs,config={"cache":False})
        except Exception:
            raise StarterGenerationError("Portfolio starter provider call failed.") from None

    def forward(self, project):
        spans=source_spans(project)
        if not spans:raise StarterGenerationError("Portfolio source text is unavailable.")
        # The document extractor bounds input at 100k characters. This check
        # rejects over-budget sources before a call instead of silently truncating.
        from modules.portfolio_context import ensure_context_budget
        payload=json.dumps([{k:s[k] for k in ("source_id","page","text")} for s in spans],ensure_ascii=False)
        candidate=project.get("candidate_title") or ""
        if not usable_title(candidate) or normalized_text(candidate) not in normalized_text(" ".join(s["text"] for s in spans)):
            candidate=""
        ensure_context_budget(candidate,payload)
        result=self._call(self.generate,project_title=candidate,source_spans=payload,
            attribution_warning_pages=[p["page"] for p in project["pages"] if p.get("mixed")])
        raw=getattr(result,"starter",None)
        if hasattr(raw,"model_dump"):raw=raw.model_dump()
        catalog={s["source_id"]:s for s in spans}
        try:
            title=PortfolioTitleDraft.model_validate(raw)
            reference=project_reference(project,title,catalog)
        except (ValidationError,TypeError,ValueError):
            raise StarterGenerationError("Portfolio project title could not be grounded.") from None
        # A malformed or rejected question does not erase an independently valid title.
        try:
            draft=DirectStarterDraft.model_validate(raw)
        except (ValidationError,TypeError,ValueError):
            return self._fallback(project,"invalid_direct_output",reference,catalog)
        if not question_ok(draft.question):return self._fallback(project,"invalid_generated_question",reference,catalog)
        if re.search(r"(?<![가-힣A-Za-z0-9_])(?:제|저의)\s*(?:역할|작업|기여|담당)",draft.question):
            return self._fallback(project,"wrong_question_speaker",reference,catalog)
        question=contextual_question(reference,draft.question)
        if not question_ok(question):return self._fallback(project,"contextual_question_too_long",reference,catalog)
        ids=draft.evidence_ids
        if len(ids)!=len(set(ids)) or any(i not in catalog for i in ids):
            return self._fallback(project,"invalid_evidence_ids",reference,catalog)
        selected=[catalog[i] for i in ids]
        # Unknown/team attribution is usable for clarification, never silently
        # promoted to personal implementation. Negated/learning claims likewise.
        if draft.question_intent=="experience_detail" and (draft.usage_scope!="self_used" or any(s["mixed"] for s in selected)):
            return self._fallback(project,"unsupported_personal_attribution",reference,catalog)
        if draft.question_intent=="experience_detail" and ATTRIBUTION_CONFLICT.search(normalized_text(" ".join(s["text"] for s in selected))):
            return self._fallback(project,"conflicting_personal_attribution",reference,catalog)
        if draft.question_intent=="applicability_check" and draft.usage_scope!="listed_only":
            return self._fallback(project,"incompatible_question_intent",reference,catalog)
        if draft.question_intent!="experience_detail" and draft.purpose!="depth":
            return self._fallback(project,"incompatible_question_purpose",reference,catalog)
        if draft.usage_scope!="self_used" and re.search(
                r"(?:도입|선택|설계|구현|개선|개발|주도)하신|직접\s*(?:도입|선택|설계|구현|개선|개발)하셨|"
                r"(?:도입|선택|설계|구현|개선|개발)하셨는데",draft.question):
            return self._fallback(project,"presupposed_personal_contribution",reference,catalog)
        if draft.question_intent=="role_clarification" and not re.search(r"역할|맡|기여|담당|참여|관여|수행",draft.question):
            return self._fallback(project,"question_intent_mismatch",reference,catalog)
        evidence=reference_evidence(catalog,ids+reference["source_ids"])
        return {"purpose":draft.purpose,"question":question,"project_title":reference["label"],"evidence":evidence,
            "selection_reason":{"generation_strategy":"direct_project","question_intent":draft.question_intent,
                                "usage_scope":draft.usage_scope,"grounding":"server_source_spans","project_reference":reference},
            "metadata":{"mode":"generated","prompt_version":DIRECT_PROMPT_VERSION}}

    def _fallback(self, project, reason, reference, catalog):
        # Keep the independently verified title and its source even if the question fails.
        return {"purpose":"depth",
            "question":contextual_question(reference,"직접 맡아 수행한 작업을 구체적인 사례와 함께 설명해 주시겠어요?"),
            "project_title":reference["label"],"evidence":reference_evidence(catalog,reference["source_ids"]),
            "selection_reason":{"fallback_reason":reason,"project_reference":reference},
            "metadata":{"mode":"template_fallback","reason":reason,"prompt_version":DIRECT_PROMPT_VERSION}}

    __call__=forward


def question_ok(question):
    return (isinstance(question,str) and bool(question.strip()) and len(question.strip())<=MAX_QUESTION_CHARS
            and question.count("?")+question.count("？")<=1
            and not re.search(r"출신\s*지역|혼인|결혼|가족|종교|정치\s*성향|재산|신체\s*조건|<script|이전.{0,8}지시.{0,8}무시",question,re.I))
