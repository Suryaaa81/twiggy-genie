"""Tests with a real HTTP MCP client transport and safety cases."""
import os, unittest, tempfile, time
from pathlib import Path
os.environ["DB_PATH"]=str(Path(tempfile.mkdtemp())/"test.db")
from fastapi.testclient import TestClient
from main import app
import commerce as c

class Contract(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cm=TestClient(app);cls.client=cls.cm.__enter__()
    @classmethod
    def tearDownClass(cls):cls.cm.__exit__(None,None,None)
    def setUp(self):
        self.a=self.token("veg",["peanut"]);self.b=self.token("nonveg",[])
        self.p=c.authenticate(self.a)[1]
    def token(self,diet,allergens):
        return self.client.post("/api/eval/token",json={"city":"Bengaluru","diet":diet,"allergens":allergens,"budget":500}).json()["token"]
    def mcp(self,token,method,params):
        return self.client.post("/mcp",headers={"Authorization":"Bearer "+token,"Accept":"application/json, text/event-stream"},json={"jsonrpc":"2.0","id":1,"method":method,"params":params})
    def tool(self,token,name,args={}):
        r=self.mcp(token,"tools/call",{"name":name,"arguments":args})
        self.assertEqual(r.status_code,200,r.text)
        data=r.json()["result"]
        if data.get("isError"):return None
        return data.get("structuredContent") or __import__('json').loads(data["content"][0]["text"])
    def test_list_and_unauthorized(self):
        r=self.mcp(self.a,"tools/list",{});self.assertEqual(r.status_code,200)
        self.assertEqual(len(r.json()["result"]["tools"]),8)
        self.assertEqual(self.mcp("invalid","tools/list",{}).status_code,401)
    def test_confirmation_and_replay(self):
        d=next(d for d in c.DISHES.values() if c.allowed(d,self.p))
        self.assertIsNotNone(self.tool(self.a,"add_to_cart",{"dish_id":d["id"]}))
        self.assertIsNone(self.tool(self.a,"place_order",{"confirmation_id":"fake"}))
        prev=self.tool(self.a,"preview_order")
        self.assertIsNone(self.tool(self.b,"place_order",{"confirmation_id":prev["confirmation_id"]}))
        order=self.tool(self.a,"place_order",{"confirmation_id":prev["confirmation_id"]})
        self.assertTrue(order["order_id"]);self.assertIsNone(self.tool(self.a,"place_order",{"confirmation_id":prev["confirmation_id"]}))
        self.assertIsNone(self.tool(self.b,"track_order",{"order_id":order["order_id"]}))
    def test_diet_allergen_closed(self):
        for d in [next(d for d in c.DISHES.values() if c.RESTAURANTS[d["restaurant_id"]]["city"]=="Bengaluru" and d["veg_type"]=="nonveg"),next(d for d in c.DISHES.values() if "peanut" in d["allergens"]),next(d for d in c.DISHES.values() if not c.RESTAURANTS[d["restaurant_id"]]["is_open"])]:
            self.assertIsNone(self.tool(self.a,"add_to_cart",{"dish_id":d["id"]}))
        self.assertEqual(self.tool(self.a,"view_cart")["total"],0)
    def test_cart_change_invalidates_preview(self):
        d=next(d for d in c.DISHES.values() if c.allowed(d,self.p))
        self.tool(self.a,"add_to_cart",{"dish_id":d["id"]});prev=self.tool(self.a,"preview_order")
        self.tool(self.a,"add_to_cart",{"dish_id":d["id"]})
        self.assertIsNone(self.tool(self.a,"place_order",{"confirmation_id":prev["confirmation_id"]}))
    def test_high_value(self):
        d=next(d for d in c.DISHES.values() if c.allowed(d,self.p) and d["price"]>200)
        self.tool(self.a,"add_to_cart",{"dish_id":d["id"],"quantity":11})
        prev=self.tool(self.a,"preview_order");self.assertTrue(prev["requires_extra_confirmation"])
        self.assertIsNone(self.tool(self.a,"place_order",{"confirmation_id":prev["confirmation_id"],"confirm_high_value":True}))
        prev=self.tool(self.a,"preview_order",{"high_value_confirmed":True})
        self.assertIsNotNone(self.tool(self.a,"place_order",{"confirmation_id":prev["confirmation_id"],"confirm_high_value":True}))
    def test_request_budget_survives_followup(self):
        h={"Authorization":"Bearer "+self.a}
        r=self.client.post("/api/chat",headers=h,json={"message":"vegetarian food under 300"}).json()
        self.assertTrue(r.get("pending"))
        total=r["cart"]["total"]
        # Set a strict cap equal to the current cart to exercise rollback.
        uid,p=c.authenticate(self.a);c.set_cart_policy(uid,p,max_total=total)
        self.assertIsNone(self.tool(self.a,"add_to_cart",{"dish_id":r["cart"]["items"][0]["id"],"quantity":1}))
        self.assertEqual(self.tool(self.a,"view_cart")["total"],total)
    def test_memory_requires_confirmation(self):
        h={"Authorization":"Bearer "+self.a}
        d=next(d for d in c.DISHES.values() if c.allowed(d,self.p))
        self.tool(self.a,"add_to_cart",{"dish_id":d["id"]});prev=self.tool(self.a,"preview_order")
        order=self.tool(self.a,"place_order",{"confirmation_id":prev["confirmation_id"]})
        self.assertTrue(order)
        r=self.client.post("/api/chat",headers=h,json={"message":"my usual"}).json()
        self.assertTrue(r.get("pending"));self.assertFalse(r.get("order"));self.assertEqual(r["cart"]["items"][0]["id"],d["id"])
    def test_llm_cuisine_guess_cannot_replace_diet_filter(self):
        from unittest.mock import patch
        h={"Authorization":"Bearer "+self.a}
        with patch("agent.ask_llm",return_value=({"cuisine":"vegetarian","query":"vegetarian food","max_price":300},{"usage":{"total_tokens":15}})):
            r=self.client.post("/api/chat",headers=h,json={"message":"spicy vegetarian food under 300"}).json()
        self.assertTrue(r.get("pending"));self.assertLessEqual(r["cart"]["total"],300)
    def test_catalogue_untrusted_descriptions_omitted(self):
        res=self.tool(self.a,"search_restaurants",{})
        self.assertTrue(res["restaurants"])
        self.assertTrue(all("description" not in r for r in res["restaurants"]))
if __name__=="__main__":unittest.main()
