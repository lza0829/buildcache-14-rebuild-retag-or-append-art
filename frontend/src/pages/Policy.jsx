import React, { useEffect, useState } from "react";
import { api } from "../api";

export default function Policy() {
  const [p, setP] = useState(null);
  const [msg, setMsg] = useState("");
  const load = async () => setP(await api.policy());
  useEffect(() => { load().catch(console.error); }, []);
  const save = async () => {
    const r = await api.setPolicy({
      上限条数: +p.max_entries,
      TTL分钟: +p.ttl_min,
      自动作废: p.auto_invalidate,
      冻结: p.freeze,
    });
    setP(r);
    setMsg(JSON.stringify(r, null, 2));
  };
  if (!p) return <div>加载中…</div>;
  return (
    <div>
      <h1>策钉页</h1>
      <p className="lead">缓存上限、TTL、自动作废与冻结。</p>
      <div className="row">
        <label>上限条数<input type="number" value={p.max_entries} onChange={(e) => setP({ ...p, max_entries: e.target.value })} /></label>
        <label>TTL分钟<input type="number" value={p.ttl_min} onChange={(e) => setP({ ...p, ttl_min: e.target.value })} /></label>
        <label>自动作废
          <select value={p.auto_invalidate} onChange={(e) => setP({ ...p, auto_invalidate: e.target.value })}>
            <option>是</option><option>否</option>
          </select>
        </label>
        <label>冻结
          <select value={p.freeze} onChange={(e) => setP({ ...p, freeze: e.target.value })}>
            <option>否</option><option>是</option>
          </select>
        </label>
        <label>重编史册听法
          <select value={p.recompile_history} onChange={(e) => setP({ ...p, recompile_history: e.target.value })}>
            <option value="改挂">改挂（旧指纹产物行消失，旧外发取空）</option>
            <option value="追加">追加（旧行留存可历史引用，另出新行）</option>
          </select>
        </label>
        <button onClick={save}>保存</button>
      </div>
      <p className="lead">
        重编史册听法是同键重编产物史的唯一权威：改挂下旧指纹必须从产物纹消失、外发柜取空；
        追加下旧指纹行仍可按字符串查到、外发可取历史字节。产物纹的普通查询框不裁决此语义。
      </p>
      {msg && <div className="msg">{msg}</div>}
    </div>
  );
}
