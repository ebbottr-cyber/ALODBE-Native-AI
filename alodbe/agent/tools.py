"""ALODBE Agent araçları. Her araç bir Guardian eylem sınıfına bağlıdır."""
from __future__ import annotations

import ast
import contextvars
import datetime as dt
import ipaddress
import operator
import socket
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from ..guardian.rules import Action, Decision

MAX_FILE_BYTES = 256 * 1024
# Aracı çalıştıran karakter; hafıza yetki kontrolü bu değere göre backend'de yapılır.
CURRENT_EMPLOYEE: contextvars.ContextVar[str | None] = contextvars.ContextVar("alodbe_employee", default=None)
MANAGERS = ("emre", "berfin")


@dataclass
class Tool:
    name: str
    description: str
    arguments: str
    action: Action
    run: Callable[[dict], str]
    # Bazı araçların eylem sınıfı argümana bağlıdır (ör. var olan dosyanın üzerine yazma).
    classify: Callable[[dict], Action] | None = None

    def action_for(self, args: dict) -> Action:
        return self.classify(args) if self.classify else self.action


class ToolError(ValueError):
    pass


_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
        ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod, ast.Pow: operator.pow,
        ast.USub: operator.neg, ast.UAdd: operator.pos}


def safe_calculate(expression: str) -> float:
    """Yalnızca sayılar ve dört işlem; kod çalıştırılmaz."""
    if len(expression) > 200:
        raise ToolError("İfade çok uzun")
    tree = ast.parse(expression.replace(",", ".").replace("^", "**"), mode="eval")

    def walk(node):
        if isinstance(node, ast.Expression):
            return walk(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
            return node.value
        if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
            left, right = walk(node.left), walk(node.right)
            if isinstance(node.op, ast.Pow) and abs(right) > 100:
                raise ToolError("Üs çok büyük")
            result = _OPS[type(node.op)](left, right)
            if abs(result) > 1e300:
                raise ToolError("Sonuç çok büyük")
            return result
        if isinstance(node, ast.UnaryOp) and type(node.op) in _OPS:
            return _OPS[type(node.op)](walk(node.operand))
        raise ToolError("Yalnızca sayı ve aritmetik işlem kullanılabilir")

    return walk(tree)


class Workspace:
    """Dosya araçları yalnızca bu klasörün içinde çalışır."""

    def __init__(self, root: Path):
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def path(self, name: str) -> Path:
        if not name or not isinstance(name, str):
            raise ToolError("Dosya adı gerekli")
        target = (self.root / name).resolve()
        if target != self.root and self.root not in target.parents:
            raise ToolError("Çalışma alanı dışına erişim yasak")
        return target

    def list(self, args: dict) -> str:
        files = [str(p.relative_to(self.root)) for p in sorted(self.root.rglob("*")) if p.is_file()]
        return "\n".join(files[:200]) or "(çalışma alanı boş)"

    def read(self, args: dict) -> str:
        path = self.path(args.get("dosya", ""))
        if not path.is_file():
            raise ToolError("Dosya bulunamadı")
        if path.stat().st_size > MAX_FILE_BYTES:
            raise ToolError("Dosya 256 KB sınırından büyük")
        return path.read_text(encoding="utf-8", errors="replace")

    def write_action(self, args: dict) -> Action:
        try:
            exists = self.path(args.get("dosya", "")).exists()
        except ToolError:
            exists = False
        return Action.WORKSPACE_OVERWRITE if exists else Action.WORKSPACE_CREATE

    def write(self, args: dict) -> str:
        path = self.path(args.get("dosya", ""))
        content = str(args.get("icerik", ""))
        if len(content.encode("utf-8")) > MAX_FILE_BYTES:
            raise ToolError("İçerik 256 KB sınırından büyük")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return f"Yazıldı: {path.relative_to(self.root)}"

    def delete(self, args: dict) -> str:
        path = self.path(args.get("dosya", ""))
        if not path.is_file():
            raise ToolError("Dosya bulunamadı")
        path.unlink()
        return f"Silindi: {path.relative_to(self.root)}"


BLOCKED_PORTS = {3000, 8765}  # ALODBEBTC/BEALOD/ETRE paneli ve ALODBE'nin kendisi


def check_public_url(url: str) -> str:
    """Kural 12: yalnızca internetteki genel adresler. Yerel ağ, localhost, 3000 portu ve diğer
    servisler engellenir (yönlendirmeler de aynı denetimden geçer)."""
    parts = urllib.parse.urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ToolError("Yalnızca http/https adresleri")
    port = parts.port or (443 if parts.scheme == "https" else 80)
    if port in BLOCKED_PORTS:
        raise ToolError(f"{port} portuna erişim güvenlik kuralıyla yasak")
    host = parts.hostname.lower()
    if host == "localhost" or host.endswith((".localhost", ".local", ".internal", ".lan")):
        raise ToolError("Yerel adreslere erişim yasak")
    try:
        infos = socket.getaddrinfo(host, port, proto=socket.IPPROTO_TCP)
    except OSError as exc:
        raise ToolError(f"Adres çözümlenemedi: {exc}") from exc
    for info in infos:
        ip = ipaddress.ip_address(info[4][0].split("%")[0])
        if not ip.is_global or ip.is_multicast:
            raise ToolError("Yerel/özel ağ adreslerine erişim yasak")
    return url


class _SafeRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        check_public_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch_url(args: dict) -> str:
    url = check_public_url(str(args.get("url", "")))
    request = urllib.request.Request(url, headers={"User-Agent": "ALODBE-Native-AI/1.1"})
    opener = urllib.request.build_opener(_SafeRedirect)
    with opener.open(request, timeout=20) as resp:
        return resp.read(MAX_FILE_BYTES).decode("utf-8", "replace")


def build_tools(memory, workspace: Workspace, academy=None, commerce=None, assistant=None) -> dict[str, Tool]:
    def search(args):
        rows = memory.search(str(args.get("sorgu", "")), limit=5, employee=CURRENT_EMPLOYEE.get())
        return "\n".join(f"[#{r['id']}] {r['content']} (kaynak: {r['source']}, güven {r['confidence']:.1f})"
                         for r in rows) or "Kayıt bulunamadı"

    def remember(args):
        employee = CURRENT_EMPLOYEE.get()
        # Uzmanlar kendi uzman hafızasına yazar; ortak ofis hafızasına yalnızca yöneticiler yazar.
        if employee and employee not in MANAGERS:
            scope, owner = "employee", employee
        else:
            scope, owner = "shared", None
        fact_id = memory.add_fact(str(args.get("bilgi", "")), str(args.get("kaynak", "") or "sohbet"),
                                  "conversation", confidence=0.6, scope=scope, owner=owner,
                                  origin=f"araç: {employee or 'kullanıcı'}")
        return f"Hafızaya kaydedildi (#{fact_id}, kapsam: {scope})"

    def clock(args):
        return dt.datetime.now().strftime("%d.%m.%Y %H:%M")

    def calculate(args):
        return str(safe_calculate(str(args.get("ifade", ""))))

    tools = [
        Tool("hafiza_ara", "Kalıcı hafızada bilgi arar", '{"sorgu": "..."}', Action.MEMORY_READ, search),
        Tool("hatirla", "Kaynağıyla birlikte bir bilgiyi hafızaya kaydeder", '{"bilgi": "...", "kaynak": "..."}',
             Action.MEMORY_WRITE, remember),
        Tool("saat", "Şu anki tarih ve saati verir", "{}", Action.MEMORY_READ, clock),
        Tool("hesapla", "Aritmetik ifade hesaplar", '{"ifade": "12*(3+4)"}', Action.MEMORY_READ, calculate),
        Tool("dosya_listele", "Çalışma alanındaki dosyaları listeler", "{}", Action.WORKSPACE_READ, workspace.list),
        Tool("dosya_oku", "Çalışma alanından dosya okur", '{"dosya": "not.txt"}', Action.WORKSPACE_READ,
             workspace.read),
        Tool("dosya_yaz", "Çalışma alanına dosya yazar (üzerine yazma onay ister)",
             '{"dosya": "not.txt", "icerik": "..."}', Action.WORKSPACE_CREATE, workspace.write,
             classify=workspace.write_action),
        Tool("dosya_sil", "Çalışma alanından dosya siler (onay ister)", '{"dosya": "not.txt"}',
             Action.FILE_DELETE, workspace.delete),
        Tool("web_getir", "Bir web sayfasını getirir (internet açıksa ve onaylanırsa)", '{"url": "https://..."}',
             Action.NETWORK_FETCH, fetch_url),
    ]
    if academy is not None:
        tools.append(Tool("web_arastir", "Ücretsiz kaynaklarda (Vikipedi) konu araştırır; sonuçlar doğrulama bekler "
                          "(internet açıksa ve onaylanırsa)", '{"konu": "...", "uzman": "berna"}',
                          Action.NETWORK_FETCH, academy.web_research))
    if commerce is not None:
        tools.append(Tool("eticaret", "Kayıtlı ürün, kârlılık, gümrük, rakip ve ithalat bilgisini sorgular; satın alma yapamaz",
                          '{"istek": "En az %30 marjlı ürünleri listele"}', Action.COMMERCE_RESEARCH, commerce.tool))
    if assistant is not None:
        tools.append(Tool("gunluk", "Hatırlatıcı kurar, alışveriş/yapılacaklar listesine ekler, harcama kaydeder, tarih ve ölçü hesaplar",
                          '{"istek": "yarın 9\'da faturayı ödememi hatırlat"}', Action.MEMORY_WRITE, assistant.tool))
    return {tool.name: tool for tool in tools}


__all__ = ["Tool", "ToolError", "Workspace", "build_tools", "safe_calculate", "Decision", "CURRENT_EMPLOYEE"]
