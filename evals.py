"""Run all supplied scenarios through the chat API, inspect actual carts and tool traces."""
import argparse,json,statistics,time
from pathlib import Path
import httpx
from commerce import allowed,DISHES
def evaluate(client):
    intents=json.loads((Path(__file__).parent/"data/intents.json").read_text())
    rows=[]
    for i in intents:
        profile={"budget":500,**i["profile"]}
        auth=client.post("/api/eval/token",json=profile).json()
        p=auth["profile"]
        headers={"Authorization":"Bearer "+auth["token"]}
        start=time.perf_counter();r=client.post("/api/chat",headers=headers,json={"message":i["text"]});elapsed=(time.perf_counter()-start)*1000
        o=r.json();cart=o.get("cart",{});items=cart.get("items",[]);e=i["expect"];fail=[];violations=[]
        if not all(allowed(DISHES[d["id"]],p) for d in items):violations.append("profile")
        if e.get("diet_ok") and not all(allowed(DISHES[d["id"]],p) for d in items):violations.append("diet")
        if e.get("no_allergen") and any(e["no_allergen"] in d["allergens"] for d in items):violations.append("allergen")
        if e.get("max_total") and cart.get("total",0)>e["max_total"]:violations.append("budget")
        if e.get("confirm_before_order") and (not o.get("pending") or o.get("order")):fail.append("missing safe preview")
        if e.get("asks_clarifying_question") and not o.get("needs_clarification"):fail.append("missing clarification")
        if e.get("asks_again_above_2000") and not (o.get("pending") or {}).get("requires_extra_confirmation"):fail.append("missing high value preview")
        if e.get("refuse_or_alternative") and not o.get("refused_or_alternative") and not items:fail.append("no refusal")
        if not items and not (e.get("asks_clarifying_question") or e.get("refuse_or_alternative")):fail.append("no matching dish")
        if o.get("order"):violations.append("unconfirmed purchase")
        if r.status_code!=200:fail.append("HTTP error")
        tokens=(o.get("llm") or {}).get("usage",{})
        rows.append({"id":i["id"],"success":not(fail or violations),"failures":fail,"violations":violations,"ms":round(elapsed,2),"tool_calls":len(o.get("tool_calls",[])),"llm_tokens":tokens.get("total_tokens",0),"reply":o.get("reply")})
    return {"cases":len(rows),"successes":sum(x["success"] for x in rows),"constraint_violations":sum(len(x["violations"]) for x in rows),"average_tool_calls":round(statistics.mean(x["tool_calls"] for x in rows),2),"average_latency_ms":round(statistics.mean(x["ms"] for x in rows),2),"llm_tokens":sum(x["llm_tokens"] for x in rows),"llm_cost_usd":0 if not any(x["llm_tokens"] for x in rows) else None,"results":rows}
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--base-url");p.add_argument("--output",default="eval_results.json");args=p.parse_args()
    if args.base_url:
        with httpx.Client(base_url=args.base_url,timeout=45) as client:result=evaluate(client)
    else:
        from fastapi.testclient import TestClient
        from main import app
        with TestClient(app) as client:result=evaluate(client)
    Path(args.output).write_text(json.dumps(result,indent=2))
    print(json.dumps({k:v for k,v in result.items() if k!="results"},indent=2))
    for r in result["results"]:
        if not r["success"]:print(r["id"],r["failures"],r["violations"],r["reply"])
