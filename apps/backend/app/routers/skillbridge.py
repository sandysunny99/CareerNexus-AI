"""SkillBridge ATS endpoints: ATS score v2, skill gaps, recruiter ranking.

Deterministic (no LLM call, no API key needed). Text in, JSON out; the upload
endpoints reuse the base parser (markitdown) with its size/type checks.
"""

import logging
from typing import Annotated

from fastapi import APIRouter, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field

from app.routers.resumes import _read_upload_content, _validate_upload_type
from app.services.parser import parse_document
from app.skillbridge import ai as sb_ai
from app.skillbridge import applications as apps_store
from app.skillbridge import candidate_report, jd_summary, job_fit, match_jobs
from app.skillbridge import datasets as sb_datasets
from app.skillbridge import profile_memory as mem
from app.skillbridge.evaluate import evaluate
from app.skillbridge.fit import evaluate_fit
from app.skillbridge.jd_analyzer import analyse_jd
from app.skillbridge.recruiter import rank_candidates, to_csv
from app.skillbridge.resume_profile import build_profile
from app.skillbridge.scoring import score_resume

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/skillbridge", tags=["SkillBridge ATS"])

MAX_TEXT = 100_000
MAX_CANDIDATES = 25

TextField = Annotated[str, Field(min_length=20, max_length=MAX_TEXT)]


class JDRequest(BaseModel):
    jd_text: TextField


class ReportRequest(BaseModel):
    resume_text: TextField
    jd_text: TextField
    hours_per_week: float = Field(default=8.0, ge=1, le=60)
    use_ai: bool = False


class MatchJobsRequest(BaseModel):
    resume_text: TextField
    jd_texts: list[TextField] = Field(min_length=1, max_length=20)


class CandidateIn(BaseModel):
    label: str = Field(min_length=1, max_length=200)
    text: TextField


class RankRequest(BaseModel):
    jd_text: TextField
    candidates: list[CandidateIn] = Field(min_length=1, max_length=MAX_CANDIDATES)
    blind: bool = True
    weights: dict[str, float] | None = None
    use_ai: bool = False


@router.post("/analyze-jd")
async def analyze_jd_endpoint(req: JDRequest) -> dict:
    return jd_summary(analyse_jd(req.jd_text))


@router.post("/report")
async def report_endpoint(req: ReportRequest) -> dict:
    semantic = rubric = None
    if req.use_ai:
        semantic = await sb_ai.semantic_score(
            req.jd_text, build_profile(req.resume_text)
        )
        rubric = await sb_ai.llm_rubric(analyse_jd(req.jd_text), req.resume_text)
    return candidate_report(
        req.resume_text,
        req.jd_text,
        req.hours_per_week,
        semantic=semantic,
        rubric=rubric,
    )


@router.get("/ai/status")
async def ai_status_endpoint() -> dict:
    """Which AI parts are on and which models they use (never keys)."""
    return sb_ai.ai_status()


@router.post("/ai/smoke")
async def ai_smoke_endpoint() -> dict:
    """One tiny completion + one embedding: latency and token use."""
    return await sb_ai.smoke()


@router.post("/match-jobs")
async def match_jobs_endpoint(req: MatchJobsRequest) -> list[dict]:
    return match_jobs(req.resume_text, req.jd_texts)


@router.post("/rank", response_model=None)
async def rank_endpoint(
    req: RankRequest, format: Annotated[str, Query(pattern="^(json|csv)$")] = "json"
) -> dict | PlainTextResponse:
    jd = analyse_jd(req.jd_text)
    pairs = [(c.label, c.text) for c in req.candidates]
    ranking = rank_candidates(jd, pairs, blind=req.blind, weight_overrides=req.weights)
    if req.use_ai:
        await _apply_ai_to_ranking(ranking, jd, req.jd_text, dict(pairs), req.weights)
    if format == "csv":
        return PlainTextResponse(to_csv(ranking), media_type="text/csv")
    return ranking


AI_TOP_K = 5


async def _apply_ai_to_ranking(
    ranking: dict, jd, jd_text: str, texts: dict[str, str], weights: dict | None
) -> None:
    """Semantic score for every candidate; the LLM rubric only for the top K (cost-bounded)."""
    rows = ranking["candidates"]
    for i, row in enumerate(rows):
        text = texts[row["source_label"]]
        profile = build_profile(text)
        sem = await sb_ai.semantic_score(jd_text, profile)
        rub = await sb_ai.llm_rubric(jd, text) if i < AI_TOP_K else None
        result = score_resume(
            jd,
            profile,
            semantic_score=sem["score"] if sem else None,
            llm_rubric_score=rub["score"] if rub else None,
            weight_overrides=weights,
        )
        row["deterministic_score"] = row["score"]
        row["score"] = result.final_score
        row["components"] = result.components
        row["ai"] = {
            "semantic": sem["score"] if sem else None,
            "rubric": rub["score"] if rub else None,
            "rubric_spread": rub["spread"] if rub else None,
        }
    order = {"pass": 0, "unknown": 1, "fail": 2}
    rows.sort(key=lambda r: (order[r["gate_status"]], -r["score"]))
    for rank, row in enumerate(rows, start=1):
        row["rank"] = rank
    ranking["ai_top_k"] = AI_TOP_K


async def _file_to_text(file: UploadFile) -> str:
    _validate_upload_type(file)
    content = await _read_upload_content(file)
    if not content:
        raise HTTPException(status_code=400, detail=f"Empty file: {file.filename}")
    try:
        return await parse_document(content, file.filename or "upload")
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"SkillBridge parse failed for {file.filename}: {e}")
        raise HTTPException(status_code=422, detail=f"Could not read {file.filename}.")


@router.post("/extract-text")
async def extract_text_endpoint(file: UploadFile = File(...)) -> dict:
    """Convert one PDF/DOCX upload to text so the UI can score it."""
    return {"filename": file.filename, "text": await _file_to_text(file)}


@router.post("/rank/upload", response_model=None)
async def rank_upload_endpoint(
    jd_text: Annotated[str, Form(min_length=20, max_length=MAX_TEXT)],
    files: list[UploadFile] = File(...),
    blind: Annotated[bool, Form()] = True,
    format: Annotated[str, Query(pattern="^(json|csv)$")] = "json",
) -> dict | PlainTextResponse:
    """Recruiter batch: one JD + several PDF/DOCX resumes."""
    if len(files) > MAX_CANDIDATES:
        raise HTTPException(
            status_code=400, detail=f"At most {MAX_CANDIDATES} resumes per batch."
        )
    candidates = [
        (f.filename or f"resume-{i + 1}", await _file_to_text(f))
        for i, f in enumerate(files)
    ]
    ranking = rank_candidates(analyse_jd(jd_text), candidates, blind=blind)
    if format == "csv":
        return PlainTextResponse(to_csv(ranking), media_type="text/csv")
    return ranking


# ------------------------------------------------------------ job fit & datasets


class ResumeOnlyRequest(BaseModel):
    resume_text: TextField


class CustomTextRequest(BaseModel):
    kind: Annotated[str, Field(pattern="^(jds|resumes)$")]
    name: Annotated[str, Field(min_length=1, max_length=64)]
    text: TextField


class CustomLabelRequest(BaseModel):
    jd: Annotated[str, Field(min_length=1, max_length=80)]
    resume: Annotated[str, Field(min_length=1, max_length=80)]
    label: Annotated[int, Field(ge=0, le=2)]


class CustomTaxonomyRequest(BaseModel):
    skills: dict[str, dict]


class ClearRequest(BaseModel):
    confirm: str


@router.post("/job-fit")
async def job_fit_endpoint(req: ResumeOnlyRequest) -> list[dict]:
    """Which job fits me best: the resume against every dataset JD."""
    return job_fit(req.resume_text)


@router.get("/datasets")
async def datasets_summary_endpoint() -> dict:
    return sb_datasets.dataset_summary()


@router.get("/datasets/items")
async def dataset_items_endpoint() -> dict:
    """Sample + custom JDs and resumes, for the sample loader in the UI."""
    ds = sb_datasets.load_dataset()

    def items(kind: dict[str, str]) -> list[dict]:
        return [
            {
                "id": key,
                "title": next(
                    (ln.strip() for ln in text.splitlines() if ln.strip()), key
                ),
                "source": ds.sources.get(key, "sample"),
                "text": text,
            }
            for key, text in kind.items()
        ]

    return {"jds": items(ds.jds), "resumes": items(ds.resumes)}


@router.get("/datasets/evaluate")
async def evaluate_endpoint() -> dict:
    return evaluate()


def _bad_request(e: ValueError) -> HTTPException:
    return HTTPException(status_code=400, detail=str(e))


@router.post("/datasets/custom/text")
async def add_custom_text(req: CustomTextRequest) -> dict:
    try:
        item_id = sb_datasets.save_custom_text(req.kind, req.name, req.text)
    except ValueError as e:
        raise _bad_request(e) from e
    return {"id": item_id, "summary": sb_datasets.dataset_summary()}


@router.post("/datasets/custom/upload")
async def upload_custom_files(
    kind: Annotated[str, Form(pattern="^(jds|resumes)$")],
    files: list[UploadFile] = File(...),
) -> dict:
    """Add PDF/DOCX/TXT files to the custom JD or resume dataset."""
    if len(files) > MAX_CANDIDATES:
        raise HTTPException(
            status_code=400, detail=f"At most {MAX_CANDIDATES} files per upload."
        )
    added = []
    for f in files:
        name = (f.filename or "file").rsplit(".", 1)[0]
        if (f.filename or "").lower().endswith((".txt", ".md")):
            text = (await _read_upload_content(f)).decode("utf-8", errors="replace")
        else:
            text = await _file_to_text(f)
        try:
            added.append(sb_datasets.save_custom_text(kind, name, text))
        except ValueError as e:
            raise _bad_request(e) from e
    return {"added": added, "summary": sb_datasets.dataset_summary()}


@router.post("/datasets/custom/label")
async def add_custom_label(req: CustomLabelRequest) -> dict:
    try:
        sb_datasets.save_custom_label(req.jd, req.resume, req.label)
    except ValueError as e:
        raise _bad_request(e) from e
    return sb_datasets.dataset_summary()


@router.post("/datasets/custom/taxonomy")
async def add_custom_taxonomy(req: CustomTaxonomyRequest) -> dict:
    try:
        count = sb_datasets.save_custom_taxonomy(req.skills)
    except ValueError as e:
        raise _bad_request(e) from e
    return {"custom_taxonomy_skills": count, "summary": sb_datasets.dataset_summary()}


@router.post("/datasets/custom/clear")
async def clear_custom_datasets(req: ClearRequest) -> dict:
    """Delete all custom datasets. Body must be {"confirm": "DELETE_CUSTOM_DATA"}."""
    if req.confirm != "DELETE_CUSTOM_DATA":
        raise HTTPException(status_code=400, detail="Confirmation token missing.")
    sb_datasets.clear_custom()
    return sb_datasets.dataset_summary()


# ------------------------------------------------------------ profile memory


class MemoryWriteRequest(BaseModel):
    uri: Annotated[str, Field(min_length=6, max_length=300)]
    content: Annotated[str, Field(min_length=1, max_length=20_000)]
    title: Annotated[str, Field(max_length=200)] = ""
    tags: list[Annotated[str, Field(max_length=40)]] = Field(
        default_factory=list, max_length=20
    )


class ImportResumeRequest(BaseModel):
    resume_text: TextField


class MemoryImportRequest(BaseModel):
    payload: dict
    replace: bool = False


@router.get("/memory/ls")
async def memory_ls(uri: str = "sb://") -> dict:
    try:
        return mem.list_dir(uri)
    except ValueError as e:
        raise _bad_request(e) from e


@router.get("/memory/tree")
async def memory_tree(
    uri: str = "sb://", depth: Annotated[int, Query(ge=1, le=6)] = 3
) -> dict:
    try:
        return mem.tree(uri, depth)
    except ValueError as e:
        raise _bad_request(e) from e


@router.get("/memory/read")
async def memory_read(uri: str, level: Annotated[int, Query(ge=0, le=2)] = 2) -> dict:
    try:
        entry = mem.read_entry(uri, level)
    except ValueError as e:
        raise _bad_request(e) from e
    if entry is None:
        raise HTTPException(status_code=404, detail="No entry at that URI.")
    return entry


@router.get("/memory/find")
async def memory_find(
    q: Annotated[str, Query(min_length=1, max_length=200)],
    scope: str = "sb://",
    limit: Annotated[int, Query(ge=1, le=50)] = 10,
) -> list[dict]:
    try:
        return mem.find(q, scope, limit)
    except ValueError as e:
        raise _bad_request(e) from e


@router.post("/memory/write")
async def memory_write(req: MemoryWriteRequest) -> dict:
    try:
        return mem.write_entry(req.uri, req.content, title=req.title, tags=req.tags)
    except ValueError as e:
        raise _bad_request(e) from e


@router.post("/memory/delete")
async def memory_delete(req: dict) -> dict:
    uri = str(req.get("uri", ""))
    try:
        if uri in ("sb://", "sb:"):
            if req.get("confirm") != "DELETE_ALL_MEMORY":
                raise ValueError(
                    "Deleting everything needs {'confirm': 'DELETE_ALL_MEMORY'}."
                )
            mem.delete_all()
            return {"deleted": "all"}
        return {"deleted": mem.delete_uri(uri)}
    except ValueError as e:
        raise _bad_request(e) from e


@router.get("/memory/export")
async def memory_export() -> dict:
    return mem.export_all()


@router.post("/memory/import")
async def memory_import(req: MemoryImportRequest) -> dict:
    try:
        return {"imported": mem.import_all(req.payload, replace=req.replace)}
    except (ValueError, KeyError, TypeError) as e:
        raise HTTPException(status_code=400, detail=f"Import failed: {e}") from e


@router.post("/profile/import-resume")
async def profile_import_resume(req: ImportResumeRequest) -> dict:
    return {"written": mem.import_resume(req.resume_text, source="resume")}


@router.get("/profile")
async def profile_get() -> dict:
    return {
        "text": mem.profile_text(),
        "preferences": mem.get_preferences(),
        "strength": mem.profile_strength(),
        "entries": mem.count_entries(),
    }


@router.post("/profile/preferences")
async def profile_preferences(update: dict) -> dict:
    try:
        return mem.set_preferences(update)
    except ValueError as e:
        raise _bad_request(e) from e


# ------------------------------------------------------------ fit & applications


class FitRequest(BaseModel):
    jd_text: TextField
    resume_text: Annotated[str, Field(max_length=MAX_TEXT)] = ""


class ApplicationCreate(BaseModel):
    company: Annotated[str, Field(min_length=1, max_length=120)]
    role: Annotated[str, Field(min_length=1, max_length=160)]
    jd_text: TextField
    url: Annotated[str, Field(max_length=500)] = ""
    deadline: str | None = None
    status: str = "saved"
    notes: Annotated[str, Field(max_length=5000)] = ""


class ApplicationUpdate(BaseModel):
    status: str | None = None
    note: Annotated[str, Field(max_length=500)] = ""
    notes: Annotated[str | None, Field(max_length=5000)] = None


@router.post("/fit")
async def fit_endpoint(req: FitRequest) -> dict:
    """Gates + five-dimension fit for the profile (or a pasted resume)."""
    text = req.resume_text.strip() or mem.profile_text()
    if len(text) < 20:
        raise HTTPException(
            status_code=400, detail="Build your profile first, or paste a resume."
        )
    return evaluate_fit(req.jd_text, text, mem.get_preferences())


@router.get("/applications")
async def applications_list() -> list[dict]:
    return [
        {k: v for k, v in a.items() if k != "jd_text"}
        for a in apps_store.list_applications()
    ]


@router.get("/applications/dashboard")
async def applications_dashboard() -> dict:
    return apps_store.dashboard()


@router.get("/applications/upskill")
async def applications_upskill(
    include_datasets: bool = False,
    hours_per_week: Annotated[float, Query(ge=1, le=60)] = 8,
) -> dict:
    try:
        return apps_store.upskill(include_datasets, hours_per_week)
    except ValueError as e:
        raise _bad_request(e) from e


@router.post("/applications")
async def applications_create(req: ApplicationCreate) -> dict:
    try:
        return apps_store.create_application(
            req.company,
            req.role,
            req.jd_text,
            url=req.url,
            deadline=req.deadline,
            status=req.status,
            notes=req.notes,
        )
    except KeyError as e:
        raise HTTPException(status_code=409, detail=str(e).strip("'\"")) from e
    except ValueError as e:
        raise _bad_request(e) from e


@router.patch("/applications/{app_id}")
async def applications_update(app_id: str, req: ApplicationUpdate) -> dict:
    try:
        return apps_store.update_application(
            app_id, status=req.status, note=req.note, notes=req.notes
        )
    except KeyError as e:
        raise HTTPException(status_code=404, detail="Application not found.") from e
    except ValueError as e:
        raise _bad_request(e) from e


@router.delete("/applications/{app_id}")
async def applications_delete(app_id: str) -> dict:
    if not apps_store.delete_application(app_id):
        raise HTTPException(status_code=404, detail="Application not found.")
    return {"deleted": app_id}


@router.post("/demo/load")
async def demo_load() -> dict:
    """Seed the synthetic demo profile and applications (replaces applications)."""
    return apps_store.load_demo()
