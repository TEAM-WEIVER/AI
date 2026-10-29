"""Build the selected project sources for direct starter generation."""
import hashlib
from modules.portfolio_documents import pages_text
from modules.portfolio_grouping import build_features, group_pages


def sha(text):return hashlib.sha256(text.encode()).hexdigest()


def build_projects(document):
    pages=[{"page":p["page"],"text":p["cleaned"],"text_sha256":sha(p["cleaned"]),"mixed":False,
            "method":p["selected"],"warnings":p.get("warnings",[])} for p in document["pages"]]
    by_page={p["page"]:p for p in pages}
    if document["source_kind"]=="profile":
        prediction={"groups":[],"assignments":[{"page":p["page"],"group":None,"kind":"unresolved","warnings":[],"reason":"profile_source"} for p in pages]}
    else:
        prediction=group_pages(build_features(document))
    for a in prediction["assignments"]:
        by_page[a["page"]]["mixed"]=a["kind"]=="mixed_review"
    projects=[]
    for g in prediction["groups"]:
        selected=[by_page[n] for n in g["pages"]]
        projects.append({"key":g["id"],"kind":"project","title":"","candidate_title":g["title"],
                         "identity":g["identity"],"pages":selected,"text":pages_text([{"page":p["page"],"cleaned":p["text"]} for p in selected]),
                         "warnings":[a for a in prediction["assignments"] if a["page"] in g["pages"] and a["warnings"]]})
    if not projects:
        projects=[{"key":"unassigned","kind":"unassigned","title":"","candidate_title":None,
                   "identity":"","pages":pages,"text":document["full_text"],"warnings":["project_not_identified"]}]
    return projects
