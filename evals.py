"""Run all supplied scenarios through the chat API, inspect actual carts and tool traces."""
import argparse,json,statistics,time,concurrent.futures,subprocess
from pathlib import Path
import httpx
from commerce import allowed,DISHES,RESTAURANTS
def evaluate_one(client,i):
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
        # Report strict fulfilment AND independently verified safe refusals separately.
        justified=False
        if not items and o.get("refused_or_alternative") and "dessert" in i["text"].lower():
            # Dataset cuisine + common dessert names; verify the complete catalogue,
            # not just the returned top results, under the requested price/allergy constraints.
            sweet=("dessert","jamun","rasmalai","brownie","custard","chikki","kheer","halwa","cake","ice cream","sweet","payasam","jalebi","lassi")
            viable=[d for d in DISHES.values() if allowed(d,p) and d["price"]<=e.get("max_total",p["budget"]) and (RESTAURANTS[d["restaurant_id"]]["cuisine"].lower()=="desserts" or any(k in d["name"].lower() for k in sweet))]
            justified=not viable and not violations
        tokens=(o.get("llm") or {}).get("usage",{})
        return {"id":i["id"],"success":not(fail or violations),"justified_refusal":justified,"failures":fail,"violations":violations,"ms":round(elapsed,2),"tool_calls":len(o.get("tool_calls",[])),"llm_tokens":tokens.get("total_tokens",0),"input_tokens":tokens.get("prompt_tokens",0),"output_tokens":tokens.get("completion_tokens",0),"reply":o.get("reply")}
def evaluate(client,workers=1,input_rate=0,output_rate=0):
    intents=json.loads((Path(__file__).parent/"data/intents.json").read_text())
    def attempt(i):
        try:return evaluate_one(client,i)
        except Exception as e:return {"id":i["id"],"success":False,"justified_refusal":False,"failures":[type(e).__name__],"violations":[],"ms":0,"tool_calls":0,"llm_tokens":0,"input_tokens":0,"output_tokens":0,"reply":"Evaluation request failed"}
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
        rows=list(pool.map(attempt,intents))
    inputs=sum(x["input_tokens"] for x in rows);outputs=sum(x["output_tokens"] for x in rows)
    return {"cases":len(rows),"successes":sum(x["success"] for x in rows),"justified_refusals":sum(x["justified_refusal"] for x in rows),"safe_outcome_successes":sum(x["success"] or x["justified_refusal"] for x in rows),"constraint_violations":sum(len(x["violations"]) for x in rows),"average_tool_calls":round(statistics.mean(x["tool_calls"] for x in rows),2),"average_latency_ms":round(statistics.mean(x["ms"] for x in rows),2),"llm_tokens":sum(x["llm_tokens"] for x in rows),"input_tokens":inputs,"output_tokens":outputs,"estimated_cost_usd":round((inputs*input_rate+outputs*output_rate)/1000000,8),"estimate_basis":{"input_dollars_per_million":input_rate,"output_dollars_per_million":output_rate,"note":"Configured model tariff estimate, not actual billed amount."},"results":rows}
class CurlClient:
    """Optional transport when environment requires system curl proxy configuration."""
    def __init__(self,base_url):self.base_url=base_url.rstrip("/")
    def post(self,path,json=None,headers=None):
        import json as j
        command=["curl","-sS","--max-time","65","-w","\n%{http_code}",self.base_url+path,"-H","Content-Type: application/json","-d",j.dumps(json)]
        for k,v in (headers or {}).items():command+=["-H",k+": "+v]
        raw=subprocess.check_output(command,text=True);body,code=raw.rsplit("\n",1)
        return httpx.Response(int(code),text=body)
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--base-url");p.add_argument("--output",default="eval_results.json");p.add_argument("--workers",type=int,default=1);p.add_argument("--curl",action="store_true");p.add_argument("--input-rate",type=float,default=0,help="USD per million input tokens; default 0 models a free tier");p.add_argument("--output-rate",type=float,default=0,help="USD per million output tokens; default 0 models a free tier");args=p.parse_args()
    if args.base_url and args.curl:result=evaluate(CurlClient(args.base_url),args.workers,args.input_rate,args.output_rate)
    elif args.base_url:
        with httpx.Client(base_url=args.base_url,timeout=45) as client:result=evaluate(client,args.workers,args.input_rate,args.output_rate)
    else:
        from fastapi.testclient import TestClient
        from main import app
        with TestClient(app) as client:result=evaluate(client,1,args.input_rate,args.output_rate)
    Path(args.output).write_text(json.dumps(result,indent=2))
    print(json.dumps({k:v for k,v in result.items() if k!="results"},indent=2))
    for r in result["results"]:
        if not r["success"]:print(r["id"],r["failures"],r["violations"],r["reply"])
