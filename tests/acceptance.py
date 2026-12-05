#!/usr/bin/env python3
"""同键重编产物史权威：改挂/追加两档端到端验收。只走 HTTP，不直连库。"""
import base64
import sys
import httpx

import os

BASE = os.environ.get("BC_BASE", "http://127.0.0.1:13400/api")
KEY = "art-hist-key"
P1, P2 = 1, 2
fails = []


def check(name, cond, extra=""):
    tag = "PASS" if cond else "FAIL"
    print(f"[{tag}] {name}" + (f"  :: {extra}" if extra else ""))
    if not cond:
        fails.append(name)


def main():
    c = httpx.Client(base_url=BASE, timeout=30)

    def post(path, **body):
        r = c.post(path, json=body)
        return r.status_code, r.json()

    def get(path):
        r = c.get(path)
        return r.status_code, r.json()

    # ---------- 0. 种子与默认听法 ----------
    _, pol = get("/策钉页")
    check("种子默认听法为追加", pol["recompile_history"] == "追加", pol["recompile_history"])
    _, arts_p2 = get("/产物纹?工程ID=2")
    check("产物纹列表可打开(乙)", len(arts_p2["列表"]) == 1 and arts_p2["列表"][0]["fingerprint"] == "fp-c33")

    # ---------- 1. 拨到改挂 ----------
    _, pol = post("/策钉页", 重编史册="改挂")
    check("策钉页可拨改挂", pol["recompile_history"] == "改挂")
    _, pol2 = get("/策钉页")
    check("整页重进听法还在", pol2["recompile_history"] == "改挂")
    bad = c.post("/策钉页", json={"重编史册": "乱写"})
    check("非法听法被拒(400)", bad.status_code == 400, str(bad.status_code))

    # ---------- 2. 重编前先抄 fp-legacy 的查询与外发 ----------
    _, first = post("/命中判", 工程ID=P1, 键摘要=KEY, 强制未命中=False)
    fp_legacy = None
    for e in get("/缓存格?工程ID=1")[1]["列表"]:
        if e["key_digest"] == KEY and e["state"] == "有效":
            fp_legacy = e["artifact_fp"]
    check("首编落出 fp-legacy-x", fp_legacy is not None, str(fp_legacy))
    _, q_legacy_before = get(f"/产物纹/按指纹?工程ID=1&指纹={fp_legacy}")
    check("重编前旧指纹产物行可查", q_legacy_before["可查"] == "是")
    _, d_legacy_before = post("/外发取", 工程ID=P1, 指纹=fp_legacy)
    check("重编前旧指纹外发取到字节", d_legacy_before["取到"] == "是" and d_legacy_before["字节数"] > 0)
    legacy_bytes_before = d_legacy_before["字节"]

    # ---------- 3. 夹具迫使同键未命中重编（改挂档） ----------
    sc, reb = post("/命中判", 工程ID=P1, 键摘要=KEY, 强制未命中=True)
    check("强制未命中重编返回200", sc == 200)
    check("命中判走未命中", reb["命中"] == "否" and reb["同键重编"] == "是", reb.get("说明"))
    check("回执带改挂听法与新旧指纹",
          reb["史册听法"] == "改挂" and reb["旧指纹"] == fp_legacy and reb["新指纹"] != fp_legacy)
    fp_fresh = reb["新指纹"]

    # ---------- 4. 改挂档产物史/外发/缓存格核对 ----------
    _, q_old = get(f"/产物纹/按指纹?工程ID=1&指纹={fp_legacy}")
    _, q_old2 = get(f"/产物纹/按指纹?工程ID=1&指纹={fp_legacy}")
    check("改挂:旧指纹行消失", q_old["可查"] == "否")
    check("改挂:连查两遍旧行不冒回", q_old["可查"] == "否" and q_old2["可查"] == "否")
    _, q_new = get(f"/产物纹/按指纹?工程ID=1&指纹={fp_fresh}")
    check("改挂:新指纹占据可核产物行", q_new["可查"] == "是")
    _, d_old = post("/外发取", 工程ID=P1, 指纹=fp_legacy)
    check("改挂:外发柜拿旧指纹取物为空", d_old["取到"] == "否" and d_old["字节"] == "")
    _, d_new = post("/外发取", 工程ID=P1, 指纹=fp_fresh)
    check("改挂:外发柜拿新指纹取物成功且配对有效格",
          d_new["取到"] == "是" and d_new["与有效格一致"] == "是")
    _, fp_old_chk = post("/指纹核", 工程ID=P1, 指纹=fp_legacy)
    _, fp_new_chk = post("/指纹核", 工程ID=P1, 指纹=fp_fresh)
    check("改挂:指纹核旧指纹不一致", fp_old_chk["结果"] == "不一致" and fp_old_chk["产物行可查"] == "否")
    check("改挂:指纹核新指纹一致", fp_new_chk["结果"] == "一致" and fp_new_chk["有效格配对"] == "是")

    slots = [e for e in get("/缓存格?工程ID=1")[1]["列表"] if e["key_digest"] == KEY]
    valid_slots = [e for e in slots if e["state"] == "有效"]
    check("改挂:同键有效格只剩一格且配对新指纹",
          len(valid_slots) == 1 and valid_slots[0]["artifact_fp"] == fp_fresh)
    check("改挂:旧格留痕为作废", any(e["state"] == "作废" and e["artifact_fp"] == fp_legacy for e in slots))
    arts1 = get("/产物纹?工程ID=1")[1]["列表"]
    check("改挂:产物纹列表无旧指纹、有新指纹",
          all(a["fingerprint"] != fp_legacy for a in arts1)
          and any(a["fingerprint"] == fp_fresh for a in arts1))

    # ---------- 5. 乙工程隔离 ----------
    _, arts_p2_after = get("/产物纹?工程ID=2")
    check("乙产物史隔离:fp-c33 未被甲重编改动",
          [a["fingerprint"] for a in arts_p2_after["列表"]] == ["fp-c33"])
    _, d_c33 = post("/外发取", 工程ID=P2, 指纹="fp-c33")
    check("乙外发取物不受甲影响", d_c33["取到"] == "是")
    _, q_old_back = get(f"/产物纹/按指纹?工程ID=1&指纹={fp_legacy}")
    check("看过乙再回甲:旧指纹仍查不到", q_old_back["可查"] == "否")

    # ---------- 6. 半编途失败：产物史与缓存格一起退回 ----------
    _, hs = post("/半编途/起", 工程ID=P1, 目标键=KEY)
    hid = hs["半编ID"]
    _, hf = post("/半编途/收", 半编ID=hid, 成功=False)
    check("半编失败回执标重编未确认", hf.get("重编确认") == "未确认")
    slots_mid = [e for e in get("/缓存格?工程ID=1")[1]["列表"] if e["key_digest"] == KEY]
    check("半编失败:有效格仍只配对 fp-fresh-y",
          [e for e in slots_mid if e["state"] == "有效"][0]["artifact_fp"] == fp_fresh)
    check("半编失败:旧指纹行依旧消失(未半改产物史)",
          get(f"/产物纹/按指纹?工程ID=1&指纹={fp_legacy}")[1]["可查"] == "否")
    ledger = get("/台账读?工程ID=1")[1]["列表"]
    check("台账抄清半编未确认去向",
          any(e["kind"] == "半编失败" and "重编未确认" in e["detail"] for e in ledger))

    # ---------- 7. 同键再重编一次：改挂不得改口 ----------
    _, reb2 = post("/命中判", 工程ID=P1, 键摘要=KEY, 强制未命中=True)
    fp_fresh2 = reb2["新指纹"]
    check("二次重编仍是改挂听法", reb2["史册听法"] == "改挂" and reb2["旧指纹"] == fp_fresh)
    check("二次改挂:上一刀新指纹行也消失",
          get(f"/产物纹/按指纹?工程ID=1&指纹={fp_fresh}")[1]["可查"] == "否")
    check("二次改挂:最新指纹行可查",
          get(f"/产物纹/按指纹?工程ID=1&指纹={fp_fresh2}")[1]["可查"] == "是")
    check("连续两次重编未偷换成追加",
          all("同键重编(改挂)" in e["detail"] for e in ledger if e["kind"] == "命中判" and "同键重编" in e["detail"]))

    # ---------- 8. 拨到追加，同构再重编 ----------
    _, pol = post("/策钉页", 重编史册="追加")
    check("策钉页可拨追加", pol["recompile_history"] == "追加")
    # 重编前抄当前有效指纹(追加轮的 legacy)的查询与外发
    _, q_leg2_before = get(f"/产物纹/按指纹?工程ID=1&指纹={fp_fresh2}")
    _, d_leg2_before = post("/外发取", 工程ID=P1, 指纹=fp_fresh2)
    check("追加轮重编前:legacy 行可查且外发成功",
          q_leg2_before["可查"] == "是" and d_leg2_before["取到"] == "是")
    leg2_bytes = d_leg2_before["字节"]

    _, reb3 = post("/命中判", 工程ID=P1, 键摘要=KEY, 强制未命中=True)
    fp_fresh3 = reb3["新指纹"]
    check("追加轮回执听法为追加", reb3["史册听法"] == "追加" and reb3["旧指纹"] == fp_fresh2)

    _, q_leg2 = get(f"/产物纹/按指纹?工程ID=1&指纹={fp_fresh2}")
    _, q_new3 = get(f"/产物纹/按指纹?工程ID=1&指纹={fp_fresh3}")
    check("追加:旧指纹行仍可按字符串查到", q_leg2["可查"] == "是")
    check("追加:新指纹另有新行", q_new3["可查"] == "是")
    _, d_leg2 = post("/外发取", 工程ID=P1, 指纹=fp_fresh2)
    _, d_new3 = post("/外发取", 工程ID=P1, 指纹=fp_fresh3)
    check("追加:旧指纹外发成功且为历史引用(不配对有效格)",
          d_leg2["取到"] == "是" and d_leg2["与有效格一致"] == "否")
    check("追加:历史字节与重编前抄底一致", d_leg2["字节"] == leg2_bytes)
    check("追加:新指纹外发成功且配对有效格",
          d_new3["取到"] == "是" and d_new3["与有效格一致"] == "是")
    slots3 = [e for e in get("/缓存格?工程ID=1")[1]["列表"] if e["key_digest"] == KEY]
    valid3 = [e for e in slots3 if e["state"] == "有效"]
    check("追加:有效格只能配对最新指纹", len(valid3) == 1 and valid3[0]["artifact_fp"] == fp_fresh3)
    arts1b = get("/产物纹?工程ID=1")[1]["列表"]
    key_fps = {fp_fresh2, fp_fresh3}
    present = {a["fingerprint"] for a in arts1b}
    check("追加:产物纹列表长度可解释成旧加新(两行并存)", key_fps.issubset(present))

    # ---------- 9. 再拨回改挂：行为必须反过来 ----------
    post("/策钉页", 重编史册="改挂")
    _, reb4 = post("/命中判", 工程ID=P1, 键摘要=KEY, 强制未命中=True)
    fp_fresh4 = reb4["新指纹"]
    check("拨回改挂后回执为改挂", reb4["史册听法"] == "改挂" and reb4["旧指纹"] == fp_fresh3)
    check("拨回改挂:上一轮旧指纹行消失",
          get(f"/产物纹/按指纹?工程ID=1&指纹={fp_fresh3}")[1]["可查"] == "否")
    check("拨回改挂:新指纹行可查",
          get(f"/产物纹/按指纹?工程ID=1&指纹={fp_fresh4}")[1]["可查"] == "是")
    check("拨回改挂:旧指纹外发为空",
          post("/外发取", 工程ID=P1, 指纹=fp_fresh3)[1]["取到"] == "否")
    check("拨了听法且查询随之反转(非只拨不查)", get("/策钉页")[1]["recompile_history"] == "改挂")

    # ---------- 10. 同拍只有一种权威 & 字节确定性 ----------
    _, da = post("/外发取", 工程ID=P1, 指纹=fp_fresh4)
    _, db_ = post("/外发取", 工程ID=P1, 指纹=fp_fresh4)
    check("同指纹两次外发字节确定一致", da["字节"] == db_["字节"] and len(base64.b64decode(da["字节"])) == da["字节数"])

    # ---------- 11. 编译队/台账/对照屏同窗核对 ----------
    jobs = get("/编译队?工程ID=1")[1]["列表"]
    miss_jobs = [j for j in jobs if j["cache_hit"] == "否"]
    check("编译队记录未命中重编拍", len(miss_jobs) >= 4)
    ledger = get("/台账读?工程ID=1")[1]["列表"]
    check("台账记录策钉拨动", any(e["kind"] == "策钉" and "recompile_history" in e["detail"] for e in ledger))
    check("台账记录改挂与追加两档重编",
          any("同键重编(改挂)" in e["detail"] for e in ledger)
          and any("同键重编(追加)" in e["detail"] for e in ledger))
    check("台账记录外发取物", any(e["kind"] == "外发取" for e in ledger))
    verify = get("/对照屏?工程ID=1")[1]
    valid_count = len([e for e in get("/缓存格?工程ID=1")[1]["列表"] if e["state"] == "有效"])
    check("对照屏深度变化可由重编落格解释", verify["深度"] == valid_count, f"{verify['深度']} vs {valid_count}")

    # ---------- 12. 冻结档不裁重编 ----------
    post("/策钉页", 冻结="是")
    _, frozen = post("/命中判", 工程ID=P1, 键摘要=KEY, 强制未命中=True)
    check("冻结下命中判拒裁", frozen["结果"] == "冻结拒裁")
    post("/策钉页", 冻结="否")

    # ---------- 13. 乙工程自始至终未被甲波及 ----------
    _, arts_p2_final = get("/产物纹?工程ID=2")
    check("最终:乙产物行仍是 fp-c33 单行",
          [a["fingerprint"] for a in arts_p2_final["列表"]] == ["fp-c33"])

    print("\n" + ("全部通过" if not fails else f"{len(fails)} 条失败: {fails}"))
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
