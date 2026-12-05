import React, { useEffect, useState } from "react";
import { api } from "../api";

export default function Arts() {
  const [pid, setPid] = useState(1);
  const [list, setList] = useState([]);
  const [fp, setFp] = useState("fp-a11");
  const [qmsg, setQmsg] = useState("");
  const [dmsg, setDmsg] = useState("");
  const load = async (id = pid) => setList((await api.arts(id)).列表 || []);
  useEffect(() => { load(1).catch(console.error); }, []);
  const queryFp = async () => {
    const r = await api.artByFp(pid, fp);
    setQmsg(JSON.stringify(r, null, 2));
  };
  const dispatchFp = async () => {
    const r = await api.dispatch({ 工程ID: pid, 指纹: fp });
    setDmsg(JSON.stringify({ ...r, 字节: r.取到 === "是" ? `${r.字节数}B(base64已折叠)` : "" }, null, 2));
  };
  return (
    <div>
      <h1>产物纹</h1>
      <p className="lead">编译产物名称与指纹。普通查询框只回答“该指纹行还在不在”，不裁决重编史册听法；听法在策钉页拨。</p>
      <div className="row">
        <label>工程ID<input type="number" value={pid} onChange={(e) => setPid(+e.target.value || 1)} /></label>
        <button className="secondary" onClick={() => load()}>刷新列表</button>
      </div>
      <div className="panel">
        <table>
          <thead><tr><th>ID</th><th>名称</th><th>指纹</th><th>KB</th><th>任务</th></tr></thead>
          <tbody>{list.map((x) => (<tr key={x.id}><td>{x.id}</td><td>{x.name}</td><td>{x.fingerprint}</td><td>{x.size_kb}</td><td>{x.job_id || "-"}</td></tr>))}</tbody>
        </table>
      </div>
      <div className="row">
        <label>指纹<input value={fp} onChange={(e) => setFp(e.target.value)} /></label>
        <button onClick={queryFp}>产物纹按指纹查询</button>
        <button onClick={dispatchFp}>外发柜按指纹取物</button>
      </div>
      {qmsg && <div className="panel"><strong>普通查询框结果</strong><pre className="msg">{qmsg}</pre></div>}
      {dmsg && <div className="panel"><strong>外发柜取物结果</strong><pre className="msg">{dmsg}</pre></div>}
    </div>
  );
}
