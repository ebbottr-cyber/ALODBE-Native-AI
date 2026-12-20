"""ALODBE Web: FastAPI tabanlı Türkçe yönetim paneli ve API.

Panel yalnızca 127.0.0.1'de dinler. Host başlığı denetimi DNS rebinding'i, POST/DELETE
isteklerinde zorunlu 'X-ALODBE' başlığı ve Origin denetimi siteler arası istekleri engeller.
"""
from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Body, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .. import VERSION, voice
from ..backup import create_backup, list_backups
from ..guardian.guardian import Busy
from ..intelligence import benchmark, catalog
from ..intelligence.engine import EngineError
from ..modellab import datasets

STATIC = Path(__file__).with_name("static")


class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    conversation_id: int | None = None
    persona: str = "assistant"


class FeedbackIn(BaseModel):
    message_id: int
    positive: bool
    note: str = Field(default="", max_length=500)


class FactIn(BaseModel):
    content: str = Field(min_length=1, max_length=4000)
    source: str = Field(min_length=1, max_length=500)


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


class TaskIn(BaseModel):
    goal: str = Field(min_length=1, max_length=2000)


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

    @app.middleware("http")
    async def guard(request: Request, call_next):
        host = (request.headers.get("host") or "").lower()
        if host not in allowed_hosts:
            return JSONResponse({"detail": "Yalnızca yerel erişim"}, status_code=403)
        if request.method not in ("GET", "HEAD", "OPTIONS"):
            origin = request.headers.get("origin")
            if request.headers.get("x-alodbe") != "1" or (origin and origin.lower() not in
                                                         {f"http://{h}" for h in allowed_hosts}):
                return JSONResponse({"detail": "İstek reddedildi"}, status_code=403)
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Content-Security-Policy"] = "default-src 'self'; frame-ancestors 'none'"
        response.headers["Cache-Control"] = "no-store"
        return response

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
                "counts": core.memory.counts(), "voice": voice.status(), "office": core.office.status(),
                "model_lab": datasets.status(core.memory)}

    # -- sohbet ---------------------------------------------------------------------
    @app.post("/api/chat")
    def chat(body: ChatIn):
        return guarded(core.agent.chat, body.message, body.conversation_id, body.persona)

    @app.post("/api/feedback")
    def feedback(body: FeedbackIn):
        return guarded(core.academy.record_feedback, body.message_id, body.positive, body.note)

    @app.get("/api/conversations")
    def conversations():
        return core.memory.conversations()

    @app.get("/api/conversations/{conversation_id}")
    def conversation(conversation_id: int):
        return core.memory.history(conversation_id, limit=500)

    @app.post("/api/agent/task")
    def task(body: TaskIn):
        return guarded(core.agent.run_task, body.goal)

    @app.get("/api/tasks")
    def tasks():
        return core.memory.query("SELECT * FROM tasks ORDER BY id DESC LIMIT 50")

    # -- hafıza ----------------------------------------------------------------------
    @app.get("/api/memory/facts")
    def facts(q: str = ""):
        return core.memory.search(q, limit=50) if q else core.memory.facts()

    @app.post("/api/memory/facts")
    def add_fact(body: FactIn):
        fact_id = guarded(core.memory.add_fact, body.content, body.source, "user", 1.0, True)
        core.memory.event("hafiza", "panel bilgisi", f"#{fact_id}")
        return {"id": fact_id}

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
        return guarded(core.guardian.decide_approval, approval_id, body.approve)

    @app.post("/api/approvals/{approval_id}/execute")
    def execute(approval_id: int):
        return guarded(core.agent.execute_approval, approval_id)

    # -- ofis ve bakım --------------------------------------------------------------
    @app.get("/api/office")
    def office():
        return core.office.status()

    @app.post("/api/office/{employee_id}/ask")
    def ask(employee_id: str, body: AskIn):
        return guarded(core.agent.chat, body.message, None, employee_id)

    @app.post("/api/backup")
    def backup():
        path = guarded(create_backup, core.memory, core.config, "panel")
        return {"path": str(path)}

    @app.get("/api/backups")
    def backups():
        return list_backups(core.config)

    @app.get("/")
    def index():
        return FileResponse(STATIC / "index.html")

    app.mount("/static", StaticFiles(directory=STATIC), name="static")
    return app
