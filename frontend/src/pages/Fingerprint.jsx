import React, { useState } from "react";
import { api } from "../api";

export default function Fingerprint() {
  const [pid, setPid] = useState(1);
  const [fp, setFp] = useState("fp-a11");
  const [msg, setMsg] = useState("");
  const go = async () => {
    const r = await api.fp({ 工程ID: pid, 指纹: fp });
    setMsg(JSON.stringify(r, null, 2));
  };
  return (
    <div>
      <h1>指纹核</h1>
      <p className="lead">对照袋：产物指纹行是否可查、缓存格是否有效配对。有效格只能配对当前最新指纹。</p>
      <div className="row">
        <label>工程ID<input type="number" value={pid} onChange={(e) => setPid(+e.target.value || 1)} /></label>
        <label>指纹<input value={fp} onChange={(e) => setFp(e.target.value)} /></label>
        <button onClick={go}>核对</button>
      </div>
      {msg && <div className="msg">{msg}</div>}
    </div>
  );
}
