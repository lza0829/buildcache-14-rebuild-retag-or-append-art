from __future__ import annotations
import base64
import hashlib
from fastapi import HTTPException
from app.db import db
from app.services.common import now, row, rows

HISTORY_REPLACE = "改挂"
HISTORY_APPEND = "追加"
HISTORY_MODES = (HISTORY_REPLACE, HISTORY_APPEND)


def _artifact_bytes(fingerprint: str, name: str, size_kb: int, at: str) -> bytes:
    """同一指纹行永远还原出同一串产物字节，外发柜按字符串取物才可复核对账。"""
    header = f"BUILD-ARTIFACT|{fingerprint}|{name}|{size_kb}KB|{at}\n".encode("utf-8")
    block = hashlib.sha256(fingerprint.encode("utf-8")).digest()
    body = bytearray()
    target = max(size_kb, 1) * 1024
    while len(body) < target:
        block = hashlib.sha256(block).digest()
        body.extend(block)
    return header + bytes(body[:target])


def overview(project_id: int = 1) -> dict:
    with db() as conn:
        p = row(conn.execute("SELECT * FROM projects WHERE id=?", (project_id,)).fetchone())
        pol = row(conn.execute("SELECT * FROM policy WHERE id=1").fetchone())
        depth = conn.execute(
            "SELECT COUNT(*) AS c FROM cache_entries WHERE project_id=? AND state='有效'",
            (project_id,),
        ).fetchone()["c"]
        size = conn.execute(
            "SELECT COALESCE(SUM(size_kb),0) AS s FROM cache_entries WHERE project_id=? AND state='有效'",
            (project_id,),
        ).fetchone()["s"]
        return {"工程": p, "策钉": pol, "有效条数": depth, "占用KB": size}


def list_projects() -> list[dict]:
    with db() as conn:
        return rows(conn.execute("SELECT * FROM projects ORDER BY id").fetchall())


def list_modules(project_id: int) -> list[dict]:
    with db() as conn:
        return rows(
            conn.execute(
                "SELECT * FROM modules WHERE project_id=? ORDER BY id", (project_id,)
            ).fetchall()
        )


def list_changes(project_id: int) -> list[dict]:
    with db() as conn:
        return rows(
            conn.execute(
                "SELECT * FROM changes WHERE project_id=? ORDER BY id DESC LIMIT 40",
                (project_id,),
            ).fetchall()
        )


def add_change(project_id: int, path: str, digest: str) -> dict:
    with db() as conn:
        cur = conn.execute(
            "INSERT INTO changes(project_id, path, digest, state, at) VALUES (?,?,?,?,?)",
            (project_id, path, digest, "待编", now()),
        )
        cid = cur.lastrowid
        conn.execute(
            "INSERT INTO events(project_id, kind, detail, at) VALUES (?,?,?,?)",
            (project_id, "变更", f"{path}:{digest}", now()),
        )
        return row(conn.execute("SELECT * FROM changes WHERE id=?", (cid,)).fetchone())


def list_jobs(project_id: int) -> list[dict]:
    with db() as conn:
        return rows(
            conn.execute(
                "SELECT * FROM jobs WHERE project_id=? ORDER BY id DESC LIMIT 40",
                (project_id,),
            ).fetchall()
        )


def list_cache(project_id: int) -> list[dict]:
    with db() as conn:
        return rows(
            conn.execute(
                "SELECT * FROM cache_entries WHERE project_id=? ORDER BY id",
                (project_id,),
            ).fetchall()
        )


def list_artifacts(project_id: int) -> list[dict]:
    with db() as conn:
        return rows(
            conn.execute(
                "SELECT * FROM artifacts WHERE project_id=? ORDER BY id DESC LIMIT 40",
                (project_id,),
            ).fetchall()
        )


def get_policy() -> dict:
    with db() as conn:
        return row(conn.execute("SELECT * FROM policy WHERE id=1").fetchone())


def set_policy(**kwargs) -> dict:
    allowed = {"max_entries", "ttl_min", "auto_invalidate", "freeze", "recompile_history"}
    fields = {k: v for k, v in kwargs.items() if k in allowed and v is not None}
    if not fields:
        return get_policy()
    if "recompile_history" in fields and fields["recompile_history"] not in HISTORY_MODES:
        raise HTTPException(status_code=400, detail="重编史册听法只能是 改挂 或 追加")
    sets = ", ".join(f"{k}=?" for k in fields)
    with db() as conn:
        conn.execute(f"UPDATE policy SET {sets} WHERE id=1", tuple(fields.values()))
        conn.execute(
            "INSERT INTO events(project_id, kind, detail, at) VALUES (1, '策钉', ?, ?)",
            (str(fields), now()),
        )
        return row(conn.execute("SELECT * FROM policy WHERE id=1").fetchone())


def decide_hit(project_id: int, key_digest: str, force_miss: bool = False) -> dict:
    with db() as conn:
        pol = row(conn.execute("SELECT * FROM policy WHERE id=1").fetchone())
        if pol.get("freeze") == "是":
            return {"结果": "冻结拒裁", "命中": "否", "说明": "策钉冻结中"}
        ent = row(
            conn.execute(
                "SELECT * FROM cache_entries WHERE project_id=? AND key_digest=? AND state='有效'",
                (project_id, key_digest),
            ).fetchone()
        )
        hit = bool(ent) and not force_miss
        cur = conn.execute(
            "INSERT INTO jobs(project_id, change_id, kind, state, cache_hit, at) VALUES (?,?,?,?,?,?)",
            (project_id, None, "命中判", "完成", "是" if hit else "否", now()),
        )
        jid = cur.lastrowid
        if hit:
            conn.execute(
                "UPDATE cache_entries SET hits=hits+1 WHERE id=?", (ent["id"],)
            )
            detail = f"命中 {key_digest}"
        else:
            # 未命中：可能是首编，也可能是同键重编（旧有效格仍在）
            mode = pol["recompile_history"]
            t = now()
            key_tag = hashlib.sha1(key_digest.encode("utf-8")).hexdigest()[:6]
            fp = f"fp-{key_tag}-{jid}"
            size = 100 + (jid % 50)
            old = row(
                conn.execute(
                    "SELECT * FROM cache_entries WHERE project_id=? AND key_digest=? AND state='有效' "
                    "ORDER BY id DESC LIMIT 1",
                    (project_id, key_digest),
                ).fetchone()
            )
            old_fp = old["artifact_fp"] if old else ""
            if old:
                # 两档一致：有效缓存格只能配对新指纹，旧格先作废，绝不同键双有效
                conn.execute(
                    "UPDATE cache_entries SET state='作废' WHERE project_id=? AND key_digest=? AND state='有效'",
                    (project_id, key_digest),
                )
            depth = conn.execute(
                "SELECT COUNT(*) AS c FROM cache_entries WHERE project_id=? AND state='有效'",
                (project_id,),
            ).fetchone()["c"]
            if depth >= int(pol["max_entries"]):
                oldest = conn.execute(
                    "SELECT id FROM cache_entries WHERE project_id=? AND state='有效' ORDER BY id LIMIT 1",
                    (project_id,),
                ).fetchone()
                if oldest:
                    conn.execute(
                        "UPDATE cache_entries SET state='驱逐' WHERE id=?", (oldest["id"],)
                    )
            conn.execute(
                "INSERT INTO cache_entries(project_id, key_digest, artifact_fp, size_kb, hits, state, at) "
                "VALUES (?,?,?,?,0,'有效',?)",
                (project_id, key_digest, fp, size, t),
            )
            if mode == HISTORY_REPLACE and old:
                # 改挂：本工程同键旧指纹产物行必须从产物纹消失，只留可核的新行
                conn.execute(
                    "DELETE FROM artifacts WHERE project_id=? AND fingerprint=?",
                    (project_id, old_fp),
                )
            # 追加：旧指纹产物行原样保留，与新行并存，历史外发仍可按旧字符串取物
            conn.execute(
                "INSERT INTO artifacts(project_id, job_id, name, fingerprint, size_kb, at) "
                "VALUES (?,?,?,?,?,?)",
                (project_id, jid, f"out-{jid}.o", fp, size, t),
            )
            if old:
                detail = f"同键重编({mode}) {key_digest}: {old_fp} -> {fp}"
            else:
                detail = f"未命中落缓存 {key_digest} -> {fp}"
        conn.execute(
            "INSERT INTO events(project_id, kind, detail, at) VALUES (?,?,?,?)",
            (project_id, "命中判", detail, now()),
        )
        result = {"结果": "完成", "命中": "是" if hit else "否", "任务ID": jid, "说明": detail}
        if not hit:
            result.update(
                {
                    "史册听法": mode,
                    "新指纹": fp,
                    "旧指纹": old_fp,
                    "同键重编": "是" if old else "否",
                }
            )
        return result


def invalidate(project_id: int, entry_id: int | None = None, key_digest: str | None = None) -> dict:
    with db() as conn:
        if entry_id:
            conn.execute(
                "UPDATE cache_entries SET state='作废' WHERE id=? AND project_id=?",
                (entry_id, project_id),
            )
            target = f"id={entry_id}"
        elif key_digest:
            conn.execute(
                "UPDATE cache_entries SET state='作废' WHERE key_digest=? AND project_id=? AND state='有效'",
                (key_digest, project_id),
            )
            target = key_digest
        else:
            return {"结果": "失败", "说明": "缺目标"}
        conn.execute(
            "INSERT INTO events(project_id, kind, detail, at) VALUES (?,?,?,?)",
            (project_id, "作废", target, now()),
        )
        return {"结果": "完成", "目标": target}


def start_half(project_id: int, target: str) -> dict:
    with db() as conn:
        pol = row(conn.execute("SELECT * FROM policy WHERE id=1").fetchone())
        snap = f"max={pol['max_entries']};ttl={pol['ttl_min']}"
        cur = conn.execute(
            "INSERT INTO inflight(project_id, kind, target, state, policy_snap, at) VALUES (?,?,?,?,?,?)",
            (project_id, "半编", target, "进行中", snap, now()),
        )
        return {"结果": "已起", "半编ID": cur.lastrowid, "策钉快照": snap}


def finish_half(half_id: int, success: bool = True) -> dict:
    with db() as conn:
        h = row(conn.execute("SELECT * FROM inflight WHERE id=?", (half_id,)).fetchone())
        if not h or h["state"] != "进行中":
            return {"结果": "失败", "说明": "无进行中半编"}
        state = "成功" if success else "失败"
        conn.execute("UPDATE inflight SET state=? WHERE id=?", (state, half_id))
        if not success:
            # 半编途失败：产物史与缓存格一律不动，半纹史停在“重编未确认”
            conn.execute(
                "INSERT INTO events(project_id, kind, detail, at) VALUES (?,?,?,?)",
                (
                    h["project_id"],
                    "半编失败",
                    f"{h['target']} 重编未确认：产物史与缓存格原样退回",
                    now(),
                ),
            )
            return {"结果": "完成", "半编态": state, "重编确认": "未确认"}
        project_id = h["project_id"]
        target = h["target"]
    decide = decide_hit(project_id, target, force_miss=True)
    return {"结果": "完成", "半编态": state, "收口": decide}


def list_inflight(project_id: int) -> list[dict]:
    with db() as conn:
        return rows(
            conn.execute(
                "SELECT * FROM inflight WHERE project_id=? ORDER BY id DESC LIMIT 20",
                (project_id,),
            ).fetchall()
        )


def list_events(project_id: int) -> list[dict]:
    with db() as conn:
        return rows(
            conn.execute(
                "SELECT * FROM events WHERE project_id=? ORDER BY id DESC LIMIT 50",
                (project_id,),
            ).fetchall()
        )


def get_verify(project_id: int) -> dict:
    with db() as conn:
        proj = row(
            conn.execute(
                "SELECT * FROM verify_proj WHERE project_id=? ORDER BY id DESC LIMIT 1",
                (project_id,),
            ).fetchone()
        )
        depth = conn.execute(
            "SELECT COUNT(*) AS c FROM cache_entries WHERE project_id=? AND state='有效'",
            (project_id,),
        ).fetchone()["c"]
        pol = row(conn.execute("SELECT * FROM policy WHERE id=1").fetchone())
        measured = f"有效{depth}条/上限{pol['max_entries']}"
        return {"投影": proj, "实测": measured, "深度": depth, "上限": pol["max_entries"]}


def set_verify(project_id: int, projection: str) -> dict:
    with db() as conn:
        conn.execute(
            "INSERT INTO verify_proj(project_id, kind, projection, at) VALUES (?,?,?,?)",
            (project_id, "缓存深度", projection, now()),
        )
        return get_verify(project_id)


def fingerprint_check(project_id: int, fingerprint: str) -> dict:
    with db() as conn:
        art = row(
            conn.execute(
                "SELECT * FROM artifacts WHERE project_id=? AND fingerprint=?",
                (project_id, fingerprint),
            ).fetchone()
        )
        cache = row(
            conn.execute(
                "SELECT * FROM cache_entries WHERE project_id=? AND artifact_fp=?",
                (project_id, fingerprint),
            ).fetchone()
        )
        ok = bool(art) and bool(cache) and cache.get("state") == "有效"
        return {
            "结果": "一致" if ok else "不一致",
            "产物行可查": "是" if art else "否",
            "有效格配对": "是" if ok else "否",
            "产物": art,
            "缓存格": cache,
        }


def artifact_by_fp(project_id: int, fingerprint: str) -> dict:
    """产物纹按指纹的普通查询框：只回答本工程该指纹的可核产物行还在不在。"""
    with db() as conn:
        art = row(
            conn.execute(
                "SELECT * FROM artifacts WHERE project_id=? AND fingerprint=? ORDER BY id DESC LIMIT 1",
                (project_id, fingerprint),
            ).fetchone()
        )
        return {
            "指纹": fingerprint,
            "可查": "是" if art else "否",
            "产物行": art,
        }


def dispatch_fetch(project_id: int, fingerprint: str) -> dict:
    """外发柜：仍按字符串指纹取产物字节。改挂下旧指纹无行可取，必须空/失败；
    追加下旧指纹行仍在，可取出历史字节，但不会与当前有效缓存格同指纹。"""
    with db() as conn:
        art = row(
            conn.execute(
                "SELECT * FROM artifacts WHERE project_id=? AND fingerprint=? ORDER BY id DESC LIMIT 1",
                (project_id, fingerprint),
            ).fetchone()
        )
        if not art:
            conn.execute(
                "INSERT INTO events(project_id, kind, detail, at) VALUES (?,?,?,?)",
                (project_id, "外发取", f"{fingerprint} 取物空：产物史无此行", now()),
            )
            return {"指纹": fingerprint, "取到": "否", "说明": "产物史中查不到该指纹行", "字节": ""}
        valid_cache = row(
            conn.execute(
                "SELECT * FROM cache_entries WHERE project_id=? AND artifact_fp=? AND state='有效' "
                "ORDER BY id DESC LIMIT 1",
                (project_id, fingerprint),
            ).fetchone()
        )
        payload = _artifact_bytes(
            art["fingerprint"], art["name"], art["size_kb"], art["at"]
        )
        conn.execute(
            "INSERT INTO events(project_id, kind, detail, at) VALUES (?,?,?,?)",
            (
                project_id,
                "外发取",
                f"{fingerprint} 取物成功 {len(payload)}B 配对有效格={'是' if valid_cache else '否(历史引用)'}",
                now(),
            ),
        )
        return {
            "指纹": fingerprint,
            "取到": "是",
            "产物名": art["name"],
            "字节数": len(payload),
            "与有效格一致": "是" if valid_cache else "否",
            "字节": base64.b64encode(payload).decode("ascii"),
        }
