"""PostgREST com cliente autenticado. Nenhuma operação aceita owner_id."""
from datetime import datetime
import json
from uuid import UUID

from drafts import Draft, Conflict, Limit, StoreError, describe


def timestamp(value):
    dt = datetime.fromisoformat(value)
    if dt.tzinfo is None:
        raise StoreError
    return dt.timestamp()


class SupabaseStore:
    def __init__(self, client, limit):
        self.db = client
        self.limit = limit
        self.labels = {}

    def query(self):
        return self.db.table("quote_drafts").select(
            "id,revision,updated_at,payload"
        ).is_("archived_at", "null")

    def list(self):
        try:
            rows = self.query().order("updated_at", desc=True).execute().data
            self.labels = {UUID(r["id"]).hex: describe(r["payload"]) for r in rows}
            return [(UUID(r["id"]).hex, r["revision"], timestamp(r["updated_at"])) for r in rows]
        except Exception as exc:
            raise StoreError from exc

    def load(self, key):
        try:
            rows = self.query().eq("id", str(UUID(key))).execute().data
            if len(rows) != 1 or UUID(rows[0]["id"]).hex != key:
                raise Conflict
            row = rows[0]
            return Draft(key, row["revision"], timestamp(row["updated_at"]),
                         json.dumps(row["payload"], ensure_ascii=False, sort_keys=True))
        except Conflict:
            raise
        except Exception as exc:
            raise StoreError from exc

    def write(self, action, key, rev, body=None):
        try:
            args = dict(action_name=action, draft_id=str(UUID(key)), expected_revision=rev, body=body)
            result = self.db.rpc("write_quote_draft", args).execute().data
            if not result:
                raise Conflict
            if action == "discard":
                if result is not True:
                    raise StoreError
                return
            if UUID(result["id"]).hex != key or result["revision"] != rev + 1:
                raise StoreError
            if action == "finish":
                UUID(result["operation"])
                return result["archived"]
            return rev + 1, timestamp(result["updated_at"])
        except Conflict:
            raise
        except Exception as exc:
            if getattr(exc, "code", "") == "P0002" and "draft_limit" in str(exc):
                raise Limit from exc
            raise StoreError from exc

    def save(self, key, revision, body):
        return self.write("save", key, revision, json.loads(body))

    def delete(self, key, revision):
        self.write("discard", key, revision)

    def finalize(self, draft, record):
        return self.write("finish", draft.key, draft.revision, record)
