import argparse
import json
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))   
_ROOT = os.path.dirname(_HERE)                  
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

try:
    from common.schemas import Slots
    from agent.slot_config import REQUIRED, compute_missing
except ModuleNotFoundError as e:
    sys.exit(f"[경로 오류] common/ · agent/ 를 못 찾음 ({e}). "
             f"evals 폴더가 레포 루트(agent/·common/ 옆)에 있는지 확인. 루트 추정: {_ROOT}")

try:
    from evals.cases import CASES, by_split
except ModuleNotFoundError:
    from cases import CASES, by_split 

SLOT_FIELDS = ["data_origin", "counterparty", "counterparty_use",
               "purpose", "data_items", "storage"]


# 평가셋 자체 정합성 검증
def check_cases() -> bool:
    ok = True
    for c in CASES:
        cid = c["id"]
        try:
            slots = Slots(issue_type=c["gold_issues"], **c["gold_slots"])
        except Exception as e:
            print(f"  [FAIL] {cid}: 스키마 오류 — {e}"); ok = False; continue

        expected_ask = set(compute_missing(slots))
        declared_ask = set(c["should_ask"])
        if expected_ask != declared_ask:
            print(f"  [FAIL] {cid}: should_ask 불일치 "
                  f"(선언={sorted(declared_ask)} / 규칙상={sorted(expected_ask)})"); ok = False

        overlap = set(c["gold_slots"]) & declared_ask
        if overlap:
            print(f"  [FAIL] {cid}: gold_slots 와 should_ask 중복 {sorted(overlap)}"); ok = False

        for k in ("query", "source", "conclusion", "split"):
            if not c.get(k):
                print(f"  [FAIL] {cid}: '{k}' 누락"); ok = False

    for sp in ("dev", "test"):
        ids = [c["id"] for c in by_split(sp)]
        iss = sorted({i for c in by_split(sp) for i in c["gold_issues"]})
        print(f"  {sp:4} {len(ids)}개 {ids} · 쟁점 {iss}")
    missing_issue = set(REQUIRED) - {i for c in CASES for i in c["gold_issues"]}
    if missing_issue:
        print(f"  [주의] 평가셋에 없는 쟁점: {sorted(missing_issue)} "
              f"(공식 모음집에 해당 문항 없음 → 별도 출처로 보강 예정)")
    print("  [OK] 평가셋 정합성 통과" if ok else "  [FAIL] 평가셋 정합성 실패")
    return ok


# 지표 계산
def _f1(tp, fp, fn):
    p = tp / (tp + fp) if (tp + fp) else 0.0
    r = tp / (tp + fn) if (tp + fn) else 0.0
    f = 2 * p * r / (p + r) if (p + r) else 0.0
    return p, r, f


def eval_split(cases, label, extract):
    issue_exact = 0
    i_tp = i_fp = i_fn = 0
    slot_correct = slot_total = 0
    halluc = []        
    extra = []        
    ask_exact = 0
    a_tp = a_fp = a_fn = 0
    rows = []

    for c in cases:
        state = extract({"query": c["query"], "answers": {}, "ask_count": 0})
        pred = state["slots"]
        pred_issues = set(pred.issue_type)
        gold_issues = set(c["gold_issues"])
        pred_ask = set(state["missing"])
        gold_ask = set(c["should_ask"])

        if pred_issues == gold_issues:
            issue_exact += 1
        i_tp += len(pred_issues & gold_issues)
        i_fp += len(pred_issues - gold_issues)
        i_fn += len(gold_issues - pred_issues)

        case_slot_ok = 0
        for s, gold_v in c["gold_slots"].items():
            slot_total += 1
            if getattr(pred, s) == gold_v:
                slot_correct += 1; case_slot_ok += 1

        for s in gold_ask:
            if getattr(pred, s) is not None:
                halluc.append((c["id"], s, getattr(pred, s)))
        for s in SLOT_FIELDS:
            if s not in c["gold_slots"] and s not in gold_ask and getattr(pred, s) is not None:
                extra.append((c["id"], s, getattr(pred, s)))

        if pred_ask == gold_ask:
            ask_exact += 1
        a_tp += len(pred_ask & gold_ask)
        a_fp += len(pred_ask - gold_ask)
        a_fn += len(gold_ask - pred_ask)

        rows.append({
            "id": c["id"], "issue_ok": pred_issues == gold_issues,
            "pred_issues": sorted(pred_issues), "slot": f"{case_slot_ok}/{len(c['gold_slots'])}",
            "ask_ok": pred_ask == gold_ask, "pred_ask": sorted(pred_ask), "gold_ask": sorted(gold_ask),
        })

    n = len(cases)
    ip, ir, i_f1 = _f1(i_tp, i_fp, i_fn)
    ap, ar, a_f1 = _f1(a_tp, a_fp, a_fn)
    slot_acc = slot_correct / slot_total if slot_total else 0.0

    print(f"\n================  [{label}]  {n}개  ================")
    print(f"{'ID':5} {'쟁점':4} {'슬롯':6} {'되묻기':6}  예측쟁점 / 되물은슬롯")
    print("-" * 78)
    for r in rows:
        print(f"{r['id']:5} {'O' if r['issue_ok'] else 'X':<4} "
              f"{r['slot']:6} {'O' if r['ask_ok'] else 'X':<6}  "
              f"{r['pred_issues']} / {r['pred_ask']}"
              + ("" if r['ask_ok'] else f"  (정답 {r['gold_ask']})"))
    print("── 요약 ──")
    print(f"1) 쟁점 분류 정확도   : {issue_exact}/{n} = {issue_exact/n:.1%}"
          f"   (라벨 micro F1 {i_f1:.2f} · P {ip:.2f} / R {ir:.2f})")
    print(f"2) 슬롯 추출 정확도   : {slot_correct}/{slot_total} = {slot_acc:.1%}")
    print(f"3) 슬롯 환각(되묻기 깨짐): {len(halluc)}건"
          + (f"  {halluc}" if halluc else "  (없음 — 좋음)"))
    print(f"   참고·비필수 추가추출 : {len(extra)}건" + (f"  {extra}" if extra else ""))
    print(f"4) 되묻기 정확도     : {ask_exact}/{n} = {ask_exact/n:.1%}"
          f"   (슬롯 micro F1 {a_f1:.2f} · P {ap:.2f} / R {ar:.2f})")

    return {
        "label": label, "n": n,
        "issue_exact": issue_exact, "issue_f1": round(i_f1, 3),
        "slot_correct": slot_correct, "slot_total": slot_total, "slot_accuracy": round(slot_acc, 3),
        "hallucinations": halluc, "extra_extracted": extra,
        "ask_exact": ask_exact, "ask_f1": round(a_f1, 3), "rows": rows,
    }


def run_live(split="all", as_json=None, repeat=1):
    import io, contextlib, statistics
    from agent.nodes import extract
    labels = ["dev", "test"] if split == "all" else [split]
    out = {}
    for lb in labels:
        cases = by_split(lb)
        if repeat <= 1:
            out[lb] = eval_split(cases, lb, extract)
            continue
        # N회 반복: eval_split 출력은 숨기고 결과만 모아 평균±분산
        runs = []
        for _ in range(repeat):
            with contextlib.redirect_stdout(io.StringIO()):
                runs.append(eval_split(cases, lb, extract))
        n = runs[0]["n"]

        def series(f):
            return [f(r) for r in runs]

        def fmt(s, pct=True):
            m = statistics.mean(s)
            sd = statistics.pstdev(s) if len(s) > 1 else 0.0
            if pct:
                return f"{m:.1%} ± {sd:.1%}   [{min(s):.0%}–{max(s):.0%}]"
            return f"{m:.1f} ± {sd:.1f}   [{min(s):.0f}–{max(s):.0f}]"

        issue = series(lambda r: r["issue_exact"] / r["n"])
        slot = series(lambda r: r["slot_accuracy"])
        ask = series(lambda r: r["ask_exact"] / r["n"])
        hall = series(lambda r: len(r["hallucinations"]))
        passes = {}
        for r in runs:
            for row in r["rows"]:
                passes[row["id"]] = passes.get(row["id"], 0) + (1 if row["ask_ok"] else 0)
        unstable = [f"{cid}({p}/{repeat})" for cid, p in passes.items() if 0 < p < repeat]

        print(f"\n================  [{lb}]  {n}개 × {repeat}회  ================")
        print(f"1) 쟁점 분류 정확도   : {fmt(issue)}")
        print(f"2) 슬롯 추출 정확도   : {fmt(slot)}")
        print(f"3) 슬롯 환각(되묻기 깨짐): {fmt(hall, pct=False)}건")
        print(f"4) 되묻기 정확도     : {fmt(ask)}")
        print(f"   되묻기 불안정 케이스(실행마다 뒤집힘): {unstable or '없음'}")
        out[lb] = {"repeat": repeat, "issue": issue, "slot": slot, "ask": ask,
                   "halluc": hall, "unstable": unstable}

    if repeat <= 1 and "dev" in out and "test" in out:
        print("\n※ test = 프롬프트가 못 본 held-out. 대표 수치는 test 를 쓴다.")
    if repeat > 1:
        print("\n※ ± 는 표준편차, [ ] 는 최소–최대. 범위가 넓으면 N이 작아 불안정하다는 뜻. 대표는 test.")
    if as_json:
        with open(as_json, "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False, indent=2)
        print(f"\n→ JSON 저장: {as_json}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="LLM 없이 평가셋 정합성만 검증")
    ap.add_argument("--split", choices=["dev", "test", "all"], default="all")
    ap.add_argument("--repeat", type=int, default=1, help="전체 평가를 N회 반복해 평균±분산 측정")
    ap.add_argument("--json", metavar="PATH", help="live 결과를 JSON으로 저장")
    args = ap.parse_args()

    print("=== 평가셋 정합성 검증 ===")
    ok = check_cases()
    if args.check:
        sys.exit(0 if ok else 1)
    if not ok:
        print("\n정합성 실패 → live 평가 중단."); sys.exit(1)

    print("\n=== live 평가 (모델 호출) ===")
    run_live(args.split, args.json, args.repeat)   


if __name__ == "__main__":
    main()
