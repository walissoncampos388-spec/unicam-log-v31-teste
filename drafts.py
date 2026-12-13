"""Rascunhos de homologação. Sem conexão com o histórico ou com o Supabase."""
from contextlib import closing
from dataclasses import dataclass, field
from datetime import datetime
from zoneinfo import ZoneInfo
from lab_config import lab
import json
import os
from pathlib import Path
import sqlite3
import time
import uuid

import streamlit as st


class StoreError(Exception):
    pass


class Conflict(Exception):
    pass


class Limit(Exception):
    pass


class LocalStore:
    def __init__(self, directory, owner, limit=10):
        if not owner or limit < 1 or not Path(directory).is_absolute():
            raise ValueError("Configuração de rascunhos inválida")
        root = Path(directory).resolve()
        if root.is_relative_to(Path(__file__).resolve().parent):
            raise ValueError("Use uma pasta privada fora do projeto")
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
        if root.stat().st_mode & 0o077 or root.stat().st_uid != os.getuid():
            raise PermissionError("Pasta de homologação sem isolamento")
        self.path = root / "drafts.sqlite3"
        self.owner = str(owner)
        self.labels = {}
        self.limit = limit
        with closing(self.connect()) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS drafts (
                owner TEXT, id TEXT, revision INTEGER, updated REAL, payload TEXT,
                PRIMARY KEY (owner, id))""")

    def connect(self):
        return sqlite3.connect(self.path, timeout=2)

    def list(self):
        with closing(self.connect()) as db:
            rows = db.execute("SELECT id, revision, updated, payload FROM drafts WHERE owner=? ORDER BY updated DESC",
                              (self.owner,)).fetchall()
            self.labels = {key: describe(json.loads(body)) for key, _, _, body in rows}
            return [row[:3] for row in rows]

    def load(self, key):
        with closing(self.connect()) as db:
            row = db.execute("SELECT revision, updated, payload FROM drafts WHERE owner=? AND id=?",
                             (self.owner, key)).fetchone()
        if not row:
            raise Conflict
        return Draft(key, *row)

    def save(self, key, revision, body):
        now = time.time()
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if revision:
                result = db.execute("""UPDATE drafts SET revision=revision+1, updated=?, payload=?
                    WHERE owner=? AND id=? AND revision=?""", (now, body, self.owner, key, revision))
                if not result.rowcount:
                    raise Conflict
            else:
                if db.execute("SELECT count(*) FROM drafts WHERE owner=?", (self.owner,)).fetchone()[0] >= self.limit:
                    raise Limit
                db.execute("INSERT INTO drafts VALUES (?,?,1,?,?)", (self.owner, key, now, body))
        return revision + 1, now

    def finalize(self, draft, record):
        # Histórico sintético, separado do histórico da aplicação.
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("""CREATE TABLE IF NOT EXISTS test_history
                       (owner TEXT, id TEXT, revision INTEGER, record TEXT, snapshot TEXT,
                        PRIMARY KEY(owner,id,revision))""")
            row = db.execute("SELECT payload FROM drafts WHERE owner=? AND id=? AND revision=?",
                             (self.owner, draft.key, draft.revision)).fetchone()
            if not row or row[0] != draft.saved or draft.stale(draft.data["summary"]):
                raise Conflict
            db.execute("INSERT INTO test_history VALUES (?,?,?,?,?)",
                       (self.owner, draft.key, draft.revision, json.dumps(record), row[0]))
            archive = os.getenv("UNICAM_AUTO_ARCHIVE", "1") == "1"
            if archive:
                db.execute("DELETE FROM drafts WHERE owner=? AND id=?", (self.owner, draft.key))
        return archive

    def delete(self, key, revision):
        with closing(self.connect()) as db, db:
            if not db.execute("DELETE FROM drafts WHERE owner=? AND id=? AND revision=?",
                              (self.owner, key, revision)).rowcount:
                raise Conflict


QUANTITIES = {k + "_un" for k in "calc berm shor cam saia crop gola tsh polo vest conj bone sacola regata body outros".split()}
QUOTE = QUANTITIES | set("cep_input_fiel cidade_input_fiel uf_input_fiel ultimo_cep nf_manual_txt box_regra_divisao_fardo volumes_reais medidas_reais peso_real comprimento largura altura".split())
ORDER = set("pdf_vol split_mode393 destino_pdf confirma_destino confirma_cliente confirma_total".split())


def order_key(k):
    return k in ORDER or k.startswith(("nf_req_", "split_"))


def stamp(ts):
    return datetime.fromtimestamp(ts, ZoneInfo("America/Sao_Paulo")).strftime("%d/%m/%Y %H:%M:%S SP")


def describe(data):
    fields = data.get("fields", {})
    pdf = data.get("pdf", {})
    destinations = pdf.get("destinations", [])
    index = fields.get("destino_pdf", 0)
    dest = destinations[index] if destinations and 0 <= index < len(destinations) else {}
    name = str(dest.get("name", "")).split()
    if dest and pdf.get("seen"):
        import hashlib
        batch = hashlib.sha256("|".join(sorted(pdf["seen"])).encode()).hexdigest()[:12]
        prefix = f"nf_req_{batch}_{dest.get('order', '')}_"
        name = str(fields.get(prefix+"name", dest.get("name", ""))).split()
        if data.get("step") == "pedido":
            fields = dict(fields, cidade_input_fiel=fields.get(prefix+"city_v2", dest.get("city")),
                          uf_input_fiel=fields.get(prefix+"uf", dest.get("uf")))
    short = " ".join(w[0].upper() + "." for w in name[:2]) or "Sem nome"
    city = fields.get("cidade_input_fiel") or dest.get("city") or "—"
    uf = fields.get("uf_input_fiel") or dest.get("uf") or "—"
    count = sum(fields.get(k, 0) for k in QUANTITIES)
    weight = data.get("summary", [None]*6)[5]
    if data.get("step") == "pedido":
        count = sum(data.get("send", [r["Quantidade"] for r in pdf.get("rows", [])]))
        weight = data.get("order_weight")
    kg = f"{weight:.2f} kg" if weight is not None else "peso pendente"
    stage = "Pedido" if data.get("step") == "pedido" else "Cotação"
    return f"{short} · {city}/{uf} · {count} peças · {kg} · {stage}"


def ttl_seconds(options):
    minutes = int(os.getenv("UNICAM_QUOTE_MINUTES", "30"))
    limits = json.loads(os.getenv("UNICAM_CARRIER_MINUTES", "{}"))
    for name, limit in limits.items():
        if any(name.casefold() in o.splitlines()[0].casefold() for o in options):
            minutes = min(minutes, int(limit))
    return max(0, minutes * 60)


def review_due(ts):
    return time.time() - ts >= int(os.getenv("UNICAM_RETENTION_DAYS", "7")) * 86400


@dataclass
class Draft:
    key: str = field(default_factory=lambda: uuid.uuid4().hex)
    revision: int = 0
    updated: float = 0
    saved: str = ""
    failed: bool = False

    def __post_init__(self):
        self.data = json.loads(self.saved) if self.saved else {"fields": {}, "step": "cotacao"}

    def restore(self, state, page):
        for k, v in self.data["fields"].items():
            if (page == "cotacao" and k in QUOTE) or (page == "pedido" and order_key(k)):
                if k not in state:
                    state[k] = v

    def collect(self, state, page):
        fields = self.data["fields"]
        for k in list(state):
            if (page == "cotacao" and k in QUOTE) or (page == "pedido" and order_key(k)):
                fields[k] = state[k]
        self.data["step"] = page

    def stale(self, inputs):
        result = self.data.get("result")
        return bool(result and (result["inputs"] != inputs or
                                not result["time"] <= time.time() < min(result.get("expires", 0), result["time"] + ttl_seconds(result["options"]))))


def current():
    return st.session_state.get("_draft")


def activate(draft):
    s = st.session_state
    for k in list(s):
        if k in QUOTE or order_key(k) or k.startswith(("frete_opcao_", "txt_area_print_", "draft_msg_", "draft_opt_")) or k in (
            "frete_calculado_ok", "label_dest", "label_n", "label_mode394", "_quote_operations",
            "_confirm_delete", "_draft_review", "_draft_import", "_draft_editor"
        ):
            del s[k]
    s["_draft"] = draft
    s.tela_ativa = draft.data["step"]
    draft.restore(s, s.tela_ativa)
    st.rerun()


def begin(profile, allowed):
    s = st.session_state
    directory = os.getenv("UNICAM_DRAFT_DIR")
    owner = profile["id"]
    enabled = bool((directory or lab()) and "cotacao" in allowed)
    if "_draft_owner" in s and (not enabled or s["_draft_owner"] != owner):
        from database import clear_session
        clear_session()
        st.rerun()
    if not enabled:
        return None
    s["_draft_owner"] = owner
    try:
        limit = int(os.getenv("UNICAM_DRAFT_LIMIT", "10"))
        if not 1 <= limit <= 10:
            raise ValueError
        if lab():
            from database import client
            from supabase_drafts import SupabaseStore
            store = SupabaseStore(client(), limit)
        else:
            store = LocalStore(directory, owner, limit)
        rows = store.list()
    except (OSError, sqlite3.Error, ValueError, StoreError, RuntimeError):
        if current():
            current().failed = True
        st.error("Sem confirmação do armazenamento. Mantenha a sessão aberta.")
        if st.button("Reconectar"):
            st.rerun()
        st.stop()
    draft = s.setdefault("_draft", Draft())
    if draft.revision and not any(k == draft.key and v == draft.revision for k, v, _ in rows):
        draft.failed = True
    if draft.revision and review_due(draft.updated):
        st.info("Prazo de retenção atingido. Revise ou descarte o rascunho. Nada foi excluído.")
    if rows and not draft.revision and not draft.failed:
        st.caption("Rascunho disponível. Abra Rascunhos no menu lateral para continuar.")
    with st.sidebar.expander(f"Rascunhos de homologação · {len(rows)}/{store.limit}", expanded=bool(rows and not draft.revision)):
        if draft.failed:
            st.warning("Alterações locais pendentes. Salve ou carregue outra versão para substituí-las.")
            if st.button("Salvar como cópia", key="draft_copy"):
                draft.key, draft.revision, draft.saved = uuid.uuid4().hex, 0, ""
                persist(store, draft)
                if not draft.failed:
                    st.rerun()
                st.stop()
        if st.button("Iniciar nova cotação", key="draft_new", disabled=draft.failed):
            if len(rows) >= store.limit:
                st.warning("Limite atingido. Descarte um rascunho primeiro.")
            else:
                activate(Draft())
        if rows:
            labels = {k: f"{store.labels[k]} · {stamp(ts)} · {k[:6]} · v{rev}" +
                      (" · Revisar retenção" if review_due(ts) else "") for k, rev, ts in rows}
            key = st.selectbox("Último salvamento", list(labels), format_func=labels.get, key="draft_pick")
            rev = next(r for k, r, _ in rows if k == key)
            if draft.revision and not any(k == draft.key and v == draft.revision for k, v, _ in rows):
                draft.failed = True
                st.warning("Outra sessão alterou ou descartou este rascunho.")
            try:
                if st.button("Continuar cotação", key="draft_continue"):
                    loaded = store.load(key)
                    if loaded.data["step"] in allowed:
                        activate(loaded)
                    else:
                        st.warning("Etapa indisponível para este perfil.")
                if st.button("Descartar rascunho", key="draft_delete"):
                    s["_confirm_delete"] = (key, rev)
                if s.get("_confirm_delete") == (key, rev):
                    st.warning("Excluir esta versão definitivamente?")
                    if st.button("Confirmar descarte", key="draft_confirm"):
                        store.delete(key, rev)
                        if draft.key == key:
                            activate(Draft())
                        st.rerun()
                    if st.button("Cancelar", key="draft_cancel"):
                        s.pop("_confirm_delete", None)
                        st.rerun()
            except Conflict:
                st.warning("Versão alterada. Reabra a lista.")
            except (sqlite3.Error, OSError, ValueError, StoreError):
                st.error("Rascunho indisponível. Tente novamente.")
    draft.restore(s, s.tela_ativa)
    return store


def persist(store, draft):
    slot = st.empty()
    try:
        body = json.dumps(draft.data, sort_keys=True, ensure_ascii=False, allow_nan=False)
        if draft.failed and draft.revision and not any(
            k == draft.key and v == draft.revision for k, v, _ in store.list()
        ):
            raise Conflict
        if body != draft.saved:
            slot.caption("Salvando alterações…")
            draft.revision, draft.updated = store.save(draft.key, draft.revision, body)
            draft.saved = body
        draft.failed = False
        slot.caption("Rascunho salvo automaticamente · " + stamp(draft.updated))
    except Conflict:
        draft.failed = True
        slot.warning("Conflito entre sessões. Alterações não salvas. Salve como cópia ou reabra a versão atual.")
    except Limit:
        draft.failed = True
        slot.warning("Limite atingido. Descarte um rascunho para salvar.")
    except (sqlite3.Error, OSError, TypeError, ValueError, StoreError):
        draft.failed = True
        slot.error("Falha no salvamento. Mantenha a tela aberta e tente novamente.")
    if draft.failed and st.button("Tentar salvar novamente", key="retry_" + draft.key):
        st.rerun()


def finish(store, page):
    if store and page in ("pedido", "cotacao"):
        draft = current()
        draft.collect(st.session_state, page)
        fields = draft.data["fields"]
        if draft.revision or draft.data.get("pdf") or draft.data.get("result") or any(
            fields.get(k) for k in QUANTITIES | {"cep_input_fiel", "cidade_input_fiel", "uf_input_fiel", "nf_manual_txt"}
        ):
            persist(store, draft)


def results(draft, inputs, options):
    """Only a deliberate calculation can timestamp a new set of offers."""
    previous = draft.data.get("result", {})
    if not options:
        st.warning("Sem novas tarifas. A versão anterior continua pendente de revalidação.")
        if previous:
            previous["time"] = 0
        return
    if previous.get("manual"):
        draft.data["previous_message"] = previous["message"]
    now = time.time()
    draft.data["result"] = {
        "inputs": inputs, "options": options, "time": now, "expires": now + ttl_seconds(options),
        "selected": previous.get("selected", {}), "version": uuid.uuid4().hex,
    }


def choose(draft, options):
    result = draft.data["result"]
    selected = []
    for i, option in enumerate(options):
        title = option.splitlines()[0]
        key = f"draft_opt_{result['version']}_{i}"
        checked = st.checkbox(title.replace("*", ""), value=result["selected"].get(title, True), key=key)
        st.caption("\n".join(option.splitlines()[1:]))
        result["selected"][title] = checked
        if checked:
            selected.append(option)
    return selected


def message(draft, generated):
    result = draft.data["result"]
    key = "draft_msg_" + result["version"]
    if draft.data.get("previous_message"):
        with st.expander("Texto manual anterior · confira as novas tarifas"):
            st.text(draft.data["previous_message"])
    if result.get("manual"):
        if st.button("Usar mensagem gerada com as opções atuais"):
            result["manual"] = False
            st.session_state[key] = generated
        else:
            st.caption("Texto manual preservado. Confira as opções e os valores antes de enviar.")
    elif generated != result.get("generated"):
        st.session_state[key] = generated
    if key not in st.session_state:
        st.session_state[key] = result.get("message", generated)
    text = st.text_area("Pré-visualização:", height=250, key=key)
    result.update(message=text, generated=generated, manual=text != generated)
    return text


def commercial_actions(store, draft, inputs, record):
    """Cada clique passa pelo servidor depois da confirmação do salvamento."""
    if draft.failed or draft.stale(inputs):
        return
    finalize = st.button("Salvar cotação no histórico", key="finish_" + draft.key)
    share = st.button("Validar e compartilhar", key="share_" + draft.key)
    if not (finalize or share):
        return
    try:
        latest = store.load(draft.key)
        if latest.revision != draft.revision or latest.data != draft.data:
            raise Conflict
        if latest.stale(inputs):
            st.warning("Tarifas vencidas. Recalcule antes de prosseguir.")
            return
        if finalize:
            archived = store.finalize(draft, record)
            st.session_state["_draft_receipt"] = (
                "Histórico de homologação confirmado. " +
                ("Rascunho arquivado." if archived else "Rascunho mantido."))
            activate(Draft())
        else:
            st.success("Compartilhamento simulado. Nenhuma mensagem enviada.")
            st.text(record["Cotação"])
    except (Conflict, StoreError, sqlite3.Error, OSError, ValueError):
        draft.failed = True
        st.error("Ação sem confirmação. Confira o histórico e a versão antes de repetir.")
