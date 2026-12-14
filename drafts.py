"""Rascunhos de homologação com persistência local ou adaptador autenticado."""
from contextlib import closing
from dataclasses import dataclass, field
from datetime import datetime
from zoneinfo import ZoneInfo
from lab_config import lab
import json
import hashlib
import continuity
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
            self.labels = {key: ("Rascunho vencido" if review_due(ts) else describe(json.loads(body)))
                           for key, _, ts, body in rows}
            return [row[:3] for row in rows]

    def load(self, key):
        with closing(self.connect()) as db:
            row = db.execute("SELECT revision, updated, payload FROM drafts WHERE owner=? AND id=?",
                             (self.owner, key)).fetchone()
        if not row or review_due(row[1]):
            raise Conflict
        return Draft(key, *row)

    def renew(self, key, revision):
        """Renovação explícita do próprio rascunho local. Não renova tarifas."""
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT updated FROM drafts WHERE owner=? AND id=? AND revision=?",
                             (self.owner, key, revision)).fetchone()
            if not row or not review_due(row[0]):
                raise Conflict
            db.execute("UPDATE drafts SET updated=?, revision=revision+1 WHERE owner=? AND id=? AND revision=?",
                       (time.time(), self.owner, key, revision))

    def save(self, key, revision, body):
        now = time.time()
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if revision:
                row = db.execute("SELECT updated FROM drafts WHERE owner=? AND id=? AND revision=?",
                                 (self.owner, key, revision)).fetchone()
                if not row or review_due(row[0]):
                    raise Conflict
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
            if not row or review_due(draft.updated) or row[0] != draft.saved or draft.stale(draft.data["summary"]):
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
DESTINATION = {"cep_input_fiel", "cidade_input_fiel", "uf_input_fiel", "nf_manual_txt"}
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
    pending: str = field(default="", repr=False)

    backup: str = field(default="", repr=False)
    fingerprint: str = field(default="", repr=False)

    def has_work(self):
        return bool(self.pending or self.revision or self.data.get("pdf") or self.data.get("result")
                    or any(self.data["fields"].get(k) for k in QUANTITIES | DESTINATION))

    def capture(self, state, page):
        """Preserva eventos recebidos antes de uma interrupção da renderização."""
        if page not in ("pedido", "cotacao"):
            return
        self.collect(state, page)
        result = self.data.get("result")
        if page != "cotacao" or not result:
            return
        version = result["version"]
        key = "draft_msg_" + version
        if key in state:
            result["message"] = state[key]
            result["manual"] = state[key] != result.get("generated")
        for i, option in enumerate(result["options"]):
            key = f"draft_opt_{version}_{i}"
            if key in state:
                result["selected"][option.splitlines()[0]] = state[key]

    def reconcile(self, store, rows):
        """Confirma uma resposta perdida somente com a mesma revisão e conteúdo."""
        remote = next((v for k, v, _ in rows if k == self.key), 0)
        if self.pending and remote == self.revision + 1:
            latest = store.load(self.key)
            if latest.revision == remote and latest.saved == self.pending:
                self.revision, self.updated = remote, latest.updated
                self.saved, self.pending = latest.saved, ""
                self.failed = self.data != latest.data
        return remote != self.revision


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


def schedule_retry():
    """Um único despertar por execução. A nova execução revalida a autenticação."""
    start = time.monotonic()

    @st.fragment(run_every=10)
    def wake():
        if time.monotonic() - start >= 9:
            st.rerun(scope="app")

    wake()
    st.caption("Tentativa automática em 10 s enquanto esta tela estiver conectada.")


def protect(draft):
    scope = st.session_state["_draft_scope"]
    if draft.updated:
        st.caption("Última confirmação · " + stamp(draft.updated))
    try:
        snapshot = json.dumps([draft.key, draft.revision, draft.updated, draft.saved,
                               draft.pending, draft.data], ensure_ascii=False, allow_nan=False)
        fingerprint = hashlib.sha256(snapshot.encode()).hexdigest()
        if draft.fingerprint == fingerprint:
            token = draft.backup if continuity.read(scope, draft.backup) else None
        else:
            token = continuity.keep(scope, draft.backup, snapshot)
            if token:
                draft.fingerprint = fingerprint
    except (ValueError, TypeError, RuntimeError):
        token = None
    if token:
        draft.backup = token
        st.caption("Pendente · cópia temporária no servidor por até 15 min. "
                   "Mantenha a tela aberta até sincronizar.")
    else:
        st.warning("Pendente apenas nesta sessão. Não feche a tela.")


def recovery(scope, draft, allowed):
    for token in continuity.available(scope):
        if token == draft.backup:
            continue
        snapshot = continuity.read(scope, token)
        if not snapshot:
            continue
        key, revision, updated, saved, pending, data = json.loads(snapshot)
        if data["step"] not in allowed:
            continue
        label = "Pedido" if data["step"] == "pedido" else "Cotação"
        if st.button(f"Recuperar edição pendente · {label} · {key[:6]}",
                     key="recover_" + token, disabled=draft.has_work(), use_container_width=True):
            if draft.has_work() or not continuity.read(scope, token):
                st.warning("Edição indisponível. Atualize a página.")
                return
            restored = Draft(key, revision, updated, saved, failed=True, pending=pending)
            restored.data = data
            restored.backup = token
            restored.fingerprint = hashlib.sha256(snapshot.encode()).hexdigest()
            activate(restored)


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
    if not owner:
        st.stop()
    s["_draft_owner"] = owner
    if lab():
        import lab_config
        environment = ("lab", tuple(sorted(lab_config.APPROVED_REFS)))
    else:
        environment = ("local", str(Path(directory).resolve()))
    scope = environment, str(owner)
    if s.setdefault("_draft_scope", scope) != scope:
        st.error("Ambiente alterado. Reabra a sessão.")
        st.stop()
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
        draft = s.setdefault("_draft", Draft())
        conflict = draft.reconcile(store, rows)
    except (OSError, sqlite3.Error, ValueError, StoreError, RuntimeError, Conflict):
        if current():
            draft = current()
            draft.capture(s, s.tela_ativa)
            draft.failed = draft.has_work()
            if draft.failed:
                protect(draft)
        st.error("Conexão ou armazenamento indisponível. Salvamento sem confirmação.")
        schedule_retry()
        if st.button("Reconectar"):
            st.rerun()
        st.stop()
    recovery(scope, draft, allowed)
    if conflict:
        draft.failed = True
        draft.capture(s, s.tela_ativa)
        st.warning("Conflito entre sessões. O rascunho foi alterado ou descartado.")
    if draft.revision and review_due(draft.updated):
        if isinstance(store, LocalStore):
            draft.failed = True
        st.info("Prazo de retenção atingido. Revise ou descarte o rascunho. Nada foi excluído.")
    if not draft.has_work():
        st.caption("Antes de sair, confira o horário de sincronização. Dados ainda no celular podem ser perdidos sem rede.")
    if (rows and not draft.has_work() and not draft.failed
            and not (isinstance(store, LocalStore) and review_due(rows[0][2]))):
        recent, _, ts = rows[0]
        if st.button("Retomar último rascunho · " + stamp(ts), key="resume_recent", use_container_width=True):
            try:
                latest = store.load(recent)
                if latest.data["step"] in allowed:
                    activate(latest)
                st.warning("Etapa indisponível para este perfil.")
            except (Conflict, StoreError, OSError, sqlite3.Error, ValueError):
                st.warning("Não foi possível abrir o rascunho. Tente novamente.")
        st.caption("Outros rascunhos estão no menu lateral.")
    with st.sidebar.expander(f"Rascunhos de homologação · {len(rows)}/{store.limit}", expanded=bool(rows and not draft.revision)):
        if draft.failed:
            st.warning("Sincronização pendente. Mantenha esta sessão aberta.")
        if conflict:
            if st.button("Salvar como cópia", key="draft_copy", disabled=len(rows) >= store.limit):
                draft.key, draft.revision, draft.saved, draft.pending = uuid.uuid4().hex, 0, "", ""
                persist(store, draft)
                if not draft.failed:
                    st.rerun()
                st.stop()
        if st.button("Iniciar nova cotação", key="draft_new", disabled=draft.failed) and not draft.failed:
            if len(rows) >= store.limit:
                st.warning("Limite atingido. Descarte um rascunho primeiro.")
            else:
                activate(Draft())
        if rows:
            labels = {k: f"{store.labels[k]} · {stamp(ts)} · {k[:6]} · v{rev}" +
                      (" · Revisar retenção" if review_due(ts) else "") for k, rev, ts in rows}
            key = st.selectbox("Último salvamento", list(labels), format_func=labels.get, key="draft_pick")
            rev, saved_at = next((r, ts) for k, r, ts in rows if k == key)
            expired = isinstance(store, LocalStore) and review_due(saved_at)
            replace = not draft.failed or st.checkbox(
                "Aceito perder as alterações locais ao abrir outra versão",
                key="replace_" + draft.key)
            try:
                if expired:
                    st.info("O prazo local terminou. Renovar o acesso não atualiza as tarifas.")
                    if st.button("Renovar acesso ao rascunho", key="renew_local"):
                        store.renew(key, rev)
                        if draft.key == key and draft.revision == rev:
                            draft.revision += 1
                            draft.updated = time.time()
                        st.rerun()
                if st.button("Continuar cotação", key="draft_continue",
                             disabled=expired or not replace) and replace and not expired:
                    loaded = store.load(key)
                    if loaded.data["step"] in allowed:
                        continuity.forget(scope, draft.backup)
                        activate(loaded)
                    else:
                        st.warning("Etapa indisponível para este perfil.")
                can_delete = not (draft.failed and draft.key == key)
                if st.button("Descartar rascunho", key="draft_delete", disabled=not can_delete) and can_delete:
                    s["_confirm_delete"] = (key, rev)
                if can_delete and s.get("_confirm_delete") == (key, rev):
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
        if isinstance(store, LocalStore) and draft.revision and review_due(draft.updated):
            raise StoreError
        if draft.failed and draft.reconcile(store, store.list()):
            raise Conflict
        if body != draft.saved:
            slot.caption("Salvando alterações…")
            draft.pending = body
            draft.revision, draft.updated = store.save(draft.key, draft.revision, body)
            draft.saved = body
        continuity.forget(st.session_state["_draft_scope"], draft.backup)
        draft.backup = draft.fingerprint = ""
        draft.pending = ""
        draft.failed = False
        slot.caption("Rascunho salvo automaticamente · Sincronizado · " + stamp(draft.updated))
    except Conflict:
        draft.failed = True
        slot.warning("Conflito entre sessões. Alterações não salvas. Salve como cópia ou reabra a versão atual.")
    except Limit:
        draft.failed = True
        slot.warning("Limite atingido. Descarte um rascunho para salvar.")
    except (sqlite3.Error, OSError, TypeError, ValueError, StoreError):
        draft.failed = True
        if isinstance(store, LocalStore) and draft.revision and review_due(draft.updated):
            slot.warning("Renove o rascunho no menu lateral para salvar.")
        else:
            slot.error("Falha no salvamento. Mantenha a tela aberta.")
            schedule_retry()
    if draft.failed:
        protect(draft)
    if draft.failed and st.button("Tentar salvar novamente", key="retry_" + draft.key):
        st.rerun()


def finish(store, page):
    if store and page in ("pedido", "cotacao"):
        draft = current()
        draft.collect(st.session_state, page)
        if draft.has_work():
            persist(store, draft)
    elif store and current().failed:
        st.warning("Edição pendente. Volte ao trabalho para sincronizar.")
        if st.button("Voltar à edição", key="return_pending"):
            st.session_state.tela_ativa = current().data["step"]
            st.rerun()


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
