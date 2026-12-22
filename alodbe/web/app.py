"""ALODBE Web: FastAPI tabanlı Türkçe yönetim paneli ve API.

Panel yalnızca 127.0.0.1'de dinler. Host başlığı denetimi DNS rebinding'i, POST/DELETE
isteklerinde zorunlu 'X-ALODBE' başlığı ve Origin denetimi siteler arası istekleri engeller.
Telefondan erişim yalnızca Tailscale (tailscale serve) üzerinden ve şifreli oturumla mümkündür (remote.py).
"""
from __future__ import annotations

import asyncio
import json
import mimetypes
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Body, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response, StreamingResponse
from starlette.concurrency import run_in_threadpool
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .. import VERSION, voice
from ..academy.practice import comparisons, next_lesson, schedule_practice
from ..intelligence.profiles import profiles
from ..backup import create_backup, list_backups
from ..assistant.api import router as assistant_router
from ..commerce.api import router as commerce_router
from ..guardian.guardian import Busy
from ..intelligence import benchmark, catalog
from ..intelligence.engine import EngineError
from ..modellab import datasets
from ..voice.engine import MAX_SECONDS, RATE
from ..voice.text import understand
from .remote import COOKIE, PUBLIC_PATHS, RemoteAuth, normalize_host

STATIC = Path(__file__).with_name("static")
# Windows kayıt defteri .js için text/plain döndürebilir; tarayıcı ES modüllerini reddeder.
mimetypes.add_type("text/javascript", ".js")
mimetypes.add_type("text/css", ".css")
LOG_FILES = {"alodbe": "alodbe.log", "llama-server": "llama-server.log"}


class ProfileIn(BaseModel):
    profile: str = Field(max_length=16)


class NightIn(BaseModel):
    enabled: bool = Field(strict=True)


class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    conversation_id: int | None = None
    persona: str = "emre"
    voice: bool = False


class SayIn(BaseModel):
    text: str = Field(min_length=1, max_length=1200)
    persona: str = Field(default="emre", max_length=40)


class HeardIn(BaseModel):
    text: str = Field(min_length=1, max_length=1000)
    awake: bool = False
    only_wake: bool = False


class FeedbackIn(BaseModel):
    message_id: int
    positive: bool
    note: str = Field(default="", max_length=500)


class FactIn(BaseModel):
    content: str = Field(min_length=1, max_length=4000)
    source: str = Field(min_length=1, max_length=500)
    scope: str = "shared"
    owner: str | None = None
    memory_type: str = "semantic"
    short_term_hours: float | None = Field(default=None, gt=0, le=720)


class FactUpdateIn(BaseModel):
    content: str = Field(min_length=1, max_length=4000)
    source: str = Field(min_length=1, max_length=500)


class ConflictIn(BaseModel):
    keep: int | None = None


class CorrectionIn(BaseModel):
    message_id: int
    correct_answer: str = Field(min_length=1, max_length=2000)
    note: str = Field(default="", max_length=500)


class JobIn(BaseModel):
    goal: str = Field(min_length=1, max_length=2000)
    priority: int = Field(default=3, ge=1, le=5)
    assignee: str | None = None
    delay_minutes: int | None = Field(default=None, ge=0, le=60 * 24 * 30)
    repeat_hours: int | None = Field(default=None, ge=1, le=24 * 30)


class MeetingIn(BaseModel):
    topic: str = Field(min_length=1, max_length=500)
    participants: list[str]
    organizer: str = "berfin"


class DocumentIn(BaseModel):
    filename: str = Field(min_length=1, max_length=200)
    content: str = Field(min_length=1, max_length=320000)
    topic: str = Field(default="", max_length=200)
    employee: str | None = None


class ResearchIn(BaseModel):
    topic: str = Field(min_length=1, max_length=200)
    employee: str | None = None


class ProgramIn(BaseModel):
    employee: str
    topic: str = Field(min_length=1, max_length=200)
    goal: str = Field(default="", max_length=500)


class StatusIn(BaseModel):
    status: str


class PreferenceIn(BaseModel):
    key: str = Field(min_length=1, max_length=80)
    value: str = Field(min_length=1, max_length=500)


class KnowledgeIn(BaseModel):
    topic: str = Field(min_length=1, max_length=200)
    content: str = Field(min_length=1, max_length=4000)
    source: str = Field(min_length=1, max_length=500)


class VerifyIn(BaseModel):
    verified: bool
    note: str = Field(default="", max_length=500)


class SkillTest(BaseModel):
    girdi: str
    beklenen: list[str]


class SkillIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    description: str = Field(default="", max_length=500)
    procedure: str = Field(min_length=1, max_length=4000)
    triggers: list[str]
    tests: list[SkillTest]


class TopicIn(BaseModel):
    topic: str = Field(min_length=1, max_length=200)


class DecisionIn(BaseModel):
    approve: bool


class ModelIn(BaseModel):
    file: str | None = None


class DownloadIn(BaseModel):
    id: str
    accept_license: str


class LoginIn(BaseModel):
    password: str = Field(min_length=1, max_length=200)


class TaskIn(BaseModel):
    goal: str = Field(min_length=1, max_length=2000)


class PacksIn(BaseModel):
    packs: list[str] = Field(min_length=1, max_length=50)


class ExamIn(BaseModel):
    agent: str = Field(min_length=1, max_length=40)
    level: int | None = Field(default=None, ge=1, le=5)


class AskIn(BaseModel):
    message: str = Field(min_length=1, max_length=4000)


def create_app(core, on_shutdown=None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(_app):
        yield
        # uvicorn sinyali yeniden yükseltmeden önce çalışır: llama-server alt süreci kapatılır.
        if on_shutdown:
            on_shutdown()

    app = FastAPI(title="ALODBE", version=VERSION, docs_url=None, redoc_url=None, openapi_url=None,
                  lifespan=lifespan)
    port = core.config.port
    allowed_hosts = {f"127.0.0.1:{port}", f"localhost:{port}", f"[::1]:{port}"}
    local_origins = {f"http://{h}" for h in allowed_hosts}
    remote = RemoteAuth(core.config.raw.get("remote", {}))
    app.state.remote = remote

    def secure(response):
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Content-Security-Policy"] = "default-src 'self'; frame-ancestors 'none'"
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.middleware("http")
    async def guard(request: Request, call_next):
        headers = request.headers
        host = (headers.get("host") or "").lower()
        # Tailscale Funnel = herkese açık internet: her durumda reddedilir.
        if remote.is_funnel(headers):
            return secure(JSONResponse({"detail": "Herkese açık erişim kapalı"}, status_code=403))
        is_local = host in allowed_hosts and not remote.is_forwarded(headers)
        remote_host = None if is_local else remote.remote_host(headers)
        if not is_local and remote_host is None:
            return secure(JSONResponse({"detail": "Yalnızca yerel erişim"}, status_code=403))
        request.state.remote = remote_host is not None
        if remote_host is not None and request.url.path not in PUBLIC_PATHS \
                and not remote.valid(request.cookies.get(COOKIE)):
            if request.url.path.startswith("/api/"):
                return secure(JSONResponse({"detail": "Giriş gerekli"}, status_code=401))
            return secure(RedirectResponse("/login", status_code=303))
        if request.method not in ("GET", "HEAD", "OPTIONS"):
            origin = (headers.get("origin") or "").lower()
            if remote_host is None:
                origin_ok = not origin or origin in local_origins
            else:  # uzaktan: Origin yalnızca https://<izinli Tailscale adı>[:port] olabilir
                origin_ok = not origin or (origin.startswith("https://") and
                                           normalize_host(origin[len("https://"):]) == remote_host)
            if headers.get("x-alodbe") != "1" or not origin_ok:
                return secure(JSONResponse({"detail": "İstek reddedildi"}, status_code=403))
        return secure(await call_next(request))

    @app.get("/login")
    def login_page():
        return FileResponse(STATIC / "login.html")

    @app.post("/api/login")
    def login(request: Request, body: LoginIn):
        if not request.state.remote:
            return {"ok": True, "remote": False}
        if remote.locked():
            raise HTTPException(429, "Çok fazla hatalı deneme; 5 dakika sonra tekrar deneyin")
        token = remote.login(body.password)
        if not token:
            raise HTTPException(401, "Şifre yanlış")
        response = JSONResponse({"ok": True, "remote": True})
        response.headers["Set-Cookie"] = remote.cookie(token)
        return response

    @app.post("/api/logout")
    def logout(request: Request):
        remote.logout(request.cookies.get(COOKIE))
        response = JSONResponse({"ok": True})
        response.headers["Set-Cookie"] = remote.clear_cookie()
        return response

    @app.get("/api/remote")
    def remote_status(request: Request):
        return {"enabled": remote.enabled, "hosts": sorted(remote.hosts), "this_request_remote": request.state.remote,
                "method": "tailscale serve", "funnel": "kapalı (reddedilir)"}

    def fail(exc: Exception):
        if isinstance(exc, Busy):
            raise HTTPException(503, str(exc))
        if isinstance(exc, KeyError):
            raise HTTPException(404, str(exc).strip("'\""))
        if isinstance(exc, PermissionError):
            raise HTTPException(403, str(exc))
        raise HTTPException(400, str(exc))

    def guarded(fn, *args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except (Busy, KeyError, PermissionError, ValueError, EngineError, RuntimeError) as exc:
            fail(exc)

    # -- sağlık ve durum ------------------------------------------------------------
    @app.get("/api/health")
    def health():
        return core.health()

    @app.get("/api/status")
    def status():
        return {"health": core.health(), "modules": core.modules(), "engine": core.engine.status(),
                "academy": core.academy.status(), "scheduler": core.scheduler.status(),
                "counts": core.memory.counts(), "voice": voice.status(core.config, core.voice), "office": core.office.status(),
                "tasks": core.tasks.status(),
                "model_lab": datasets.status(core.memory)}

    # -- sohbet ---------------------------------------------------------------------
    @app.post("/api/chat")
    def chat(body: ChatIn):
        return guarded(core.agent.chat, body.message, body.conversation_id, body.persona)

    @app.post("/api/chat/stream")
    async def stream_chat(body: ChatIn):
        # Son önizleme yeterli. Yavaş istemcide ara metinler bellekte birikmez.
        async def events():
            loop = asyncio.get_running_loop()
            previews = asyncio.Queue(maxsize=1)

            def publish(text):
                if previews.full():
                    previews.get_nowait()
                previews.put_nowait(text)

            def preview(text):
                if not loop.is_closed():
                    loop.call_soon_threadsafe(publish, text)

            task = asyncio.create_task(run_in_threadpool(guarded, core.agent.chat, body.message,
                                                          body.conversation_id, body.persona, preview, body.voice))
            task.add_done_callback(lambda t: publish(None))
            try:
                while True:
                    part = await previews.get()
                    if part is None:
                        break
                    yield json.dumps({"preview": part}) + "\n"
                yield json.dumps({"result": await task}) + "\n"
            except HTTPException as exc:
                yield json.dumps({"error": str(exc.detail)}) + "\n"
            finally:
                if not task.done():
                    task.cancel()
        return StreamingResponse(events(), media_type="application/x-ndjson")

    @app.post("/api/feedback")
    def feedback(body: FeedbackIn):
        return guarded(core.academy.record_feedback, body.message_id, body.positive, body.note)

    @app.post("/api/corrections")
    def correction(body: CorrectionIn):
        return guarded(core.academy.record_correction, body.message_id, body.correct_answer, body.note)

    @app.get("/api/errors")
    def errors():
        return {"errors": core.academy.errors(), "lessons": core.memory.lessons(100)}

    @app.get("/api/conversations")
    def conversations():
        return core.memory.conversations()

    @app.get("/api/conversations/{conversation_id}")
    def conversation(conversation_id: int):
        return core.memory.history(conversation_id, limit=500)

    @app.post("/api/agent/task")
    def task(body: TaskIn):
        return guarded(core.tasks.submit, body.goal)

    @app.get("/api/tasks")
    def tasks(status: str = ""):
        return {"jobs": core.tasks.jobs(status or None), "status": core.tasks.status()}

    @app.post("/api/tasks")
    def submit_task(body: JobIn):
        scheduled = time.time() + body.delay_minutes * 60 if body.delay_minutes else None
        return guarded(core.tasks.submit, body.goal, body.priority, body.assignee, scheduled,
                       body.repeat_hours * 3600 if body.repeat_hours else None, "user")

    @app.get("/api/tasks/{job_id}")
    def get_task(job_id: int):
        return guarded(core.tasks.job, job_id)

    @app.post("/api/tasks/{job_id}/{action}")
    def task_action(job_id: int, action: str):
        actions = {"pause": core.tasks.pause, "resume": core.tasks.resume, "cancel": core.tasks.cancel,
                   "retry": core.tasks.retry}
        if action not in actions:
            raise HTTPException(404, "Bilinmeyen işlem")
        return guarded(actions[action], job_id)

    @app.get("/api/tasks-legacy")
    def legacy_tasks():
        return core.memory.query("SELECT * FROM tasks ORDER BY id DESC LIMIT 50")

    # -- hafıza ----------------------------------------------------------------------
    @app.get("/api/memory/facts")
    def facts(q: str = "", scope: str = "", owner: str = "", memory_type: str = ""):
        if q:
            return core.memory.search(q, limit=50)
        return core.memory.facts(200, scope or None, owner or None, memory_type or None)

    @app.post("/api/memory/facts")
    def add_fact(body: FactIn):
        owner = guarded(core.office.resolve, body.owner) if body.owner else None
        expires = time.time() + body.short_term_hours * 3600 if body.short_term_hours else None
        memory_type = "short" if expires else body.memory_type
        fact_id = guarded(core.memory.add_fact, body.content, body.source, "user", 1.0, True, memory_type,
                          body.scope, owner, expires, "panel")
        core.memory.event("hafiza", "panel bilgisi", f"#{fact_id}")
        return {"id": fact_id, "conflicts": core.memory.query(
            "SELECT * FROM fact_conflicts WHERE status='open' AND (fact_a=? OR fact_b=?)", (fact_id, fact_id))}

    @app.put("/api/memory/facts/{fact_id}")
    def update_fact(fact_id: int, body: FactUpdateIn):
        return {"id": guarded(core.memory.update_fact, fact_id, body.content, body.source)}

    @app.get("/api/memory/facts/{fact_id}/history")
    def fact_history(fact_id: int):
        return core.memory.fact_history(fact_id)

    @app.get("/api/memory/conflicts")
    def conflicts(status: str = "open"):
        return core.memory.conflicts(status)

    @app.post("/api/memory/conflicts/{conflict_id}")
    def resolve_conflict(conflict_id: int, body: ConflictIn):
        return guarded(core.memory.resolve_conflict, conflict_id, body.keep)

    @app.get("/api/memory/stats")
    def memory_stats():
        return {"by_scope": core.memory.query("SELECT scope, owner, count(*) AS n FROM facts WHERE active=1 "
                                              "GROUP BY scope, owner"),
                "by_type": core.memory.query("SELECT memory_type, count(*) AS n FROM facts WHERE active=1 "
                                             "GROUP BY memory_type"),
                "counts": core.memory.counts()}

    @app.delete("/api/memory/facts/{fact_id}")
    def delete_fact(fact_id: int):
        if not core.memory.deactivate_fact(fact_id):
            raise HTTPException(404, "Etkin bilgi bulunamadı")
        return {"ok": True}

    @app.get("/api/preferences")
    def preferences():
        return core.memory.preference_rows()

    @app.post("/api/preferences")
    def set_preference(body: PreferenceIn):
        guarded(core.memory.set_preference, body.key, body.value, "panel")
        return {"ok": True}

    # -- akademi --------------------------------------------------------------------
    @app.get("/api/academy")
    def academy():
        return {"status": core.academy.status(), "events": core.memory.events(50),
                "lessons": core.memory.lessons(30), "research": core.academy.research_items(50),
                "skills": core.academy.skills()}

    @app.post("/api/academy/knowledge")
    def knowledge(body: KnowledgeIn):
        return guarded(core.academy.ingest_knowledge, body.topic, body.content, body.source)

    @app.post("/api/academy/research/{item_id}/verify")
    def verify(item_id: int, body: VerifyIn):
        return guarded(core.academy.verify_research, item_id, body.verified, body.note)

    @app.post("/api/academy/skills")
    def create_skill(body: SkillIn):
        return guarded(core.academy.create_skill, body.name, body.description, body.procedure, body.triggers,
                       [t.model_dump() for t in body.tests])

    @app.post("/api/academy/skills/draft")
    def draft_skill(body: TopicIn):
        return guarded(core.academy.draft_skill_with_model, body.topic)

    @app.post("/api/academy/skills/rollback/{name}")
    def rollback(name: str):
        return guarded(core.academy.rollback_skill, name)

    @app.post("/api/academy/skills/{skill_id}/{action}")
    def skill_action(skill_id: int, action: str):
        actions = {"test": core.academy.test_skill, "approve": core.academy.approve_skill,
                   "activate": core.academy.activate_skill}
        if action not in actions:
            raise HTTPException(404, "Bilinmeyen işlem")
        return guarded(actions[action], skill_id)

    @app.post("/api/academy/documents")
    def document(body: DocumentIn):
        employee = guarded(core.office.resolve, body.employee) if body.employee else None
        return guarded(core.academy.ingest_document, body.filename, body.content, body.topic, employee)

    @app.post("/api/academy/research")
    def research(body: ResearchIn):
        employee = guarded(core.office.resolve, body.employee) if body.employee else "berna"
        return guarded(core.agent.run_tool, "web_arastir", {"konu": body.topic, "uzman": employee}, "akademi")

    # -- Akademi V2: eğitim onay merkezi ve sınavlar -------------------------------------
    @app.get("/api/academy/v2/status")
    def training_status():
        return core.training.status()

    @app.get("/api/academy/v2/packs")
    def training_packs():
        return core.training.packs()

    @app.get("/api/academy/v2/packs/{pack_id}/items")
    def training_items(pack_id: str, status: str | None = None):
        return core.training.items(pack_id, status)

    @app.post("/api/academy/v2/approve")
    def training_approve(body: PacksIn):
        return guarded(core.training.approve, body.packs)

    @app.post("/api/academy/v2/reject")
    def training_reject(body: PacksIn):
        return guarded(core.training.reject, body.packs)

    @app.post("/api/academy/v2/items/{item_id}/reject")
    def training_reject_item(item_id: str):
        return guarded(core.training.reject_item, item_id)

    @app.get("/api/academy/v2/exams")
    def exams():
        return {"summary": core.training.exam_summary(), "runs": core.training.runs(50)}

    @app.post("/api/academy/v2/exams")
    def schedule_exam(body: ExamIn):
        if body.level is None:
            return guarded(core.training.schedule_all, body.agent)
        return [guarded(core.training.schedule_exam, body.agent, body.level)]

    @app.get("/api/academy/v2/exams/{run_id}")
    def exam_run(run_id: int):
        return guarded(core.training.run, run_id) | {"answers": core.training.answers(run_id)}

    @app.post("/api/academy/v2/exams/{run_id}/cancel")
    def exam_cancel(run_id: int):
        return guarded(core.training.cancel, run_id)

    @app.get("/api/academy/v2/retraining")
    def retraining():
        return core.training.retraining()

    @app.post("/api/academy/v2/weekly-report")
    def weekly_report():
        return core.training.weekly_report()

    @app.get("/api/academy/programs")
    def programs():
        return core.academy.programs()

    @app.post("/api/academy/programs")
    def create_program(body: ProgramIn):
        employee = guarded(core.office.resolve, body.employee)
        return guarded(core.academy.create_program, employee, body.topic, body.goal)

    @app.post("/api/academy/programs/{program_id}/status")
    def program_status(program_id: int, body: StatusIn):
        return guarded(core.academy.set_program_status, program_id, body.status)

    @app.post("/api/academy/improve")
    def improve():
        return guarded(core.academy.propose_improvements, 3)

    @app.get("/api/reports/daily")
    def daily():
        return core.academy.daily_report()

    @app.get("/api/reports")
    def reports():
        return core.memory.query("SELECT day, content, created_at FROM reports ORDER BY day DESC LIMIT 30")

    @app.get("/api/modellab")
    def modellab():
        return datasets.status(core.memory)

    @app.post("/api/modellab/export")
    def export():
        return guarded(datasets.export, core.memory, core.config.data_dir / "datasets")

    # -- modeller -------------------------------------------------------------------
    @app.get("/api/work-mode")
    def work_mode():
        engine = core.engine
        return {"profile": getattr(engine, "profile", "balanced"), "profiles": profiles(core.config.model),
                "metrics": getattr(engine, "last_metrics", {}), "cache_hits": core.memory.cache_hits,
                "cache_misses": core.memory.cache_misses, "night": core.scheduler.night.status(),
                "next": next_lesson(core.memory), "comparisons": comparisons(core.memory)[:12],
                "active": core.memory.one("SELECT id, agent, level, answered, total FROM exam_runs "
                                          "WHERE status IN ('queued','running') ORDER BY id LIMIT 1")}

    @app.post("/api/work-mode/profile")
    def set_profile(body: ProfileIn):
        with core.training._control:
            if core.memory.one("SELECT id FROM exam_runs WHERE status IN ('queued','running') LIMIT 1"):
                raise HTTPException(409, "Sınav bitince profili değiştirebilirsiniz.")
            guarded(core.engine.set_profile, body.profile)
        return {"profile": core.engine.profile}

    @app.get("/api/work-mode/morning")
    def morning(unread: bool = False):
        return core.scheduler.night.reports(unread)

    @app.post("/api/work-mode/morning/{day}/read")
    def read_morning(day: str):
        return guarded(core.scheduler.night.acknowledge, day)

    @app.post("/api/work-mode/night")
    def set_night(body: NightIn):
        return guarded(core.scheduler.night.enable, body.enabled)

    @app.post("/api/work-mode/practice")
    def start_practice():
        return guarded(schedule_practice, core.training)

    @app.get("/api/models")
    def models():
        return {"engine": core.engine.status(), "installed": core.engine.installed_models(),
                "catalog": catalog.catalog(), "download": core.downloader.state,
                "evaluations": benchmark.latest(core.memory)}

    @app.post("/api/models/load")
    def load(body: ModelIn = Body(default=ModelIn())):
        return guarded(core.engine.load, body.file)

    @app.post("/api/models/unload")
    def unload():
        return guarded(core.engine.unload)

    @app.post("/api/models/download")
    def download(body: DownloadIn):
        return guarded(core.downloader.start, body.id, body.accept_license, "panel")

    @app.post("/api/models/benchmark")
    def run_benchmark():
        return guarded(benchmark.run, core.engine, core.memory)

    # -- guardian -------------------------------------------------------------------
    @app.get("/api/guardian")
    def guardian():
        return core.guardian.status()

    @app.get("/api/approvals")
    def approvals():
        return core.guardian.approvals()

    @app.post("/api/approvals/{approval_id}")
    def decide(approval_id: int, body: DecisionIn):
        result = guarded(core.guardian.decide_approval, approval_id, body.approve)
        if not body.approve:
            core.tasks.approval_finished(approval_id, False, "Kullanıcı onay vermedi")
        return result

    @app.post("/api/approvals/{approval_id}/execute")
    def execute(approval_id: int):
        result = guarded(core.agent.execute_approval, approval_id)
        core.tasks.approval_finished(approval_id, result["status"] == "done", result["output"])
        return result

    # -- ofis ve bakım --------------------------------------------------------------
    @app.get("/api/office")
    def office():
        return core.office.status()

    @app.post("/api/office/{employee_id}/ask")
    def ask(employee_id: str, body: AskIn):
        return guarded(core.agent.chat, body.message, None, employee_id)

    @app.get("/api/office/state")
    def office_state():
        jobs = core.memory.query("SELECT id, title, status, assignee, priority FROM jobs WHERE parent_id IS NULL "
                                 "ORDER BY CASE WHEN status IN ('running','queued','waiting_approval','paused') THEN 0 "
                                 "ELSE 1 END, id DESC LIMIT 6")
        meeting = core.memory.one("SELECT id, topic, status FROM meetings WHERE status IN ('running','planned') "
                                  "ORDER BY id DESC LIMIT 1")
        res = core.guardian.resources()
        return {"characters": core.states.snapshot(), "jobs": jobs, "meeting": meeting,
                "engine": {"state": core.engine.status()["state"], "model": core.engine.model_file},
                "resources": {"alodbe_gb": round(res["alodbe_ram_bytes"] / 1024 ** 3, 2),
                              "budget_gb": round(res["alodbe_ram_budget_bytes"] / 1024 ** 3, 1),
                              "system_percent": res["system_ram_percent"], "cpu_percent": res["cpu_percent"]}}

    @app.get("/api/employees")
    def employees():
        perf = {row["employee"]: row for row in core.academy.performance(core.office)}
        states = {row["employee"]: row for row in core.states.snapshot()}
        result = []
        for e in core.office.status()["employees"]:
            facts = core.memory.one("SELECT count(*) AS n FROM facts WHERE active=1 AND scope='employee' AND owner=?",
                                    (e["id"],))["n"]
            result.append(e | {"performance": perf[e["id"]], "state": states[e["id"]], "expert_facts": facts})
        return result

    @app.get("/api/performance")
    def performance():
        return core.academy.performance(core.office)

    @app.get("/api/meetings")
    def meetings():
        return core.meetings.meetings()

    @app.post("/api/meetings")
    def create_meeting(body: MeetingIn):
        meeting = guarded(core.meetings.create, body.topic, body.participants, body.organizer)
        return guarded(core.meetings.start, meeting["id"])

    @app.get("/api/meetings/{meeting_id}")
    def get_meeting(meeting_id: int):
        return guarded(core.meetings.meeting, meeting_id)

    @app.get("/api/voice")
    def voice_status():
        return voice.status(core.config, core.voice)

    @app.post("/api/voice/warm")
    def voice_warm():
        guarded(core.voice.warm)
        return voice.status(core.config, core.voice)

    @app.post("/api/voice/hear")
    async def voice_hear(request: Request, awake: bool = False, only_wake: bool = False):
        # Ses bellekte kalır. Sınırı aşan gövde okunmadan bırakılır.
        pcm = bytearray()
        async for chunk in request.stream():
            pcm += chunk
            if len(pcm) > MAX_SECONDS * RATE * 2:
                raise HTTPException(413, f"Bir konuşma en fazla {MAX_SECONDS} saniye olabilir")
        return await run_in_threadpool(guarded, core.voice.hear, bytes(pcm), awake, only_wake)

    @app.post("/api/voice/understand")
    def voice_understand(body: HeardIn):
        return understand(body.text, body.awake, body.only_wake, core.voice.wake_word)

    @app.post("/api/voice/say")
    def voice_say(body: SayIn):
        profile = core.office.get(guarded(core.office.resolve, body.persona)).voice
        speed = profile.get("rate", 1) / max(0.5, profile.get("pitch", 1))  # perde istemcide oynatma hızıyla değişir
        return Response(guarded(core.voice.say, body.text, speed), media_type="audio/wav")

    @app.get("/api/logs")
    def logs(name: str = "alodbe", lines: int = 200):
        if name not in LOG_FILES:
            raise HTTPException(404, "Bilinmeyen günlük")
        path = core.config.data_dir / "logs" / LOG_FILES[name]
        if not path.exists():
            return {"name": name, "lines": []}
        lines = max(10, min(int(lines), 1000))
        with path.open("rb") as handle:
            handle.seek(0, 2)
            size = handle.tell()
            handle.seek(max(0, size - 256 * 1024))
            text = handle.read().decode("utf-8", "replace")
        return {"name": name, "lines": text.splitlines()[-lines:]}

    @app.post("/api/backup")
    def backup():
        path = guarded(create_backup, core.memory, core.config, "panel")
        return {"path": str(path)}

    @app.get("/api/backups")
    def backups():
        return list_backups(core.config)

    app.include_router(commerce_router(core, guarded))
    app.include_router(assistant_router(core, guarded))

    @app.get("/")
    def index():
        return FileResponse(STATIC / "index.html")

    app.mount("/static", StaticFiles(directory=STATIC), name="static")
    return app
