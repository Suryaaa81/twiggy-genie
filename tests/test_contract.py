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
    def token(self,diet,allergens,city="Bengaluru"):
        return self.client.post("/api/eval/token",json={"city":city,"diet":diet,"allergens":allergens,"budget":500}).json()["token"]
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
    def test_signup_login_logout_and_invalid_payloads(self):
        email=f"test-{__import__('secrets').token_hex(5)}@example.test"
        credentials={"email":email,"password":"test-password-123"}
        self.assertEqual(self.client.post("/api/signup",json={}).status_code,422)
        a=self.client.post("/api/signup",json={**credentials,"profile":{"city":"Hyderabad","diet":"veg"}})
        self.assertEqual(a.status_code,200)
        self.assertEqual(self.client.post("/api/signup",json=credentials).status_code,400)
        self.assertEqual(self.client.post("/api/login",json={**credentials,"password":"wrong-password"}).status_code,400)
        token=self.client.post("/api/login",json=credentials).json()["token"]
        h={"Authorization":"Bearer "+token}
        self.assertEqual(self.client.get("/api/profile",headers=h).json()["city"],"Hyderabad")
        self.assertEqual(self.client.post("/api/logout",headers=h).status_code,200)
        self.assertEqual(self.client.get("/api/profile",headers=h).status_code,401)
    def test_invalid_payloads_and_profile(self):
        h={"Authorization":"Bearer "+self.a}
        for path,body in [("/api/cart",{}),("/api/cart",{"dish_id":"D0001","quantity":-2}),("/api/orders",{}),("/api/chat",{"message":""})]:
            with self.subTest(path=path,body=body):self.assertEqual(self.client.post(path,headers=h,json=body).status_code,422)
        self.assertEqual(self.client.post("/api/eval/token",json={"allergens":"peanut"}).status_code,422)
        self.assertEqual(self.client.post("/api/eval/token",json={"budget":-5}).status_code,422)
        self.assertEqual(self.client.post("/api/eval/token",json={"city":"invalid"}).status_code,400)
    def test_catalogue_counts_and_original_ids(self):
        health=self.client.get("/health").json()
        self.assertEqual(health["restaurants"],120);self.assertEqual(health["dishes"],3000)
        self.assertIn("R001",c.RESTAURANTS);self.assertIn("D0001",c.DISHES)
    def test_filters_and_delivery_eta(self):
        import math
        result=self.tool(self.a,"search_restaurants",{"veg":True,"max_price":300,"min_rating":3,"max_eta":35,"limit":50})
        self.assertTrue(result["dishes"])
        for d in result["dishes"]:
            r=c.RESTAURANTS[d["restaurant_id"]]
            a,b=map(math.radians,(self.p["lat"],r["lat"]));dl=math.radians(r["lng"]-self.p["lng"])
            km=2*6371*math.asin(math.sqrt(math.sin((b-a)/2)**2+math.cos(a)*math.cos(b)*math.sin(dl/2)**2))
            self.assertEqual(d["eta_minutes"],d["prep_minutes"]+math.ceil(km*3))
            self.assertTrue(r["is_open"]);self.assertEqual(r["city"],"Bengaluru");self.assertEqual(d["veg_type"],"veg")
            self.assertLessEqual(d["price"],300);self.assertLessEqual(d["eta_minutes"],35)
            self.assertGreaterEqual(d["rating"],3);self.assertGreaterEqual(r["rating"],3);self.assertNotIn("peanut",d["allergens"])
    def test_menu_and_filter_city(self):
        m=self.tool(self.a,"get_menu",{"restaurant_id":"R001"})
        self.assertEqual(m["restaurant"]["id"],"R001")
        self.assertTrue(all(x["restaurant_id"]=="R001" and x["veg_type"]=="veg" and "peanut" not in x["allergens"] for x in m["dishes"]))
        self.assertEqual(self.tool(self.a,"search_restaurants",{"city":"Mumbai"})["total_matches"],0)
    def test_jain_eggetarian_and_each_allergen(self):
        for diet in ("jain","eggetarian"):
            t=self.token(diet,[]);r=self.tool(t,"search_restaurants",{"limit":50})
            self.assertTrue(r["dishes"])
            self.assertTrue(all(d["veg_type"]!="nonveg" for d in r["dishes"]))
            if diet=="jain":self.assertTrue(all(d["jain_friendly"] and d["veg_type"]=="veg" for d in r["dishes"]))
        for allergen in ("peanut","tree_nut","dairy","egg","gluten","soy","shellfish"):
            with self.subTest(allergen=allergen):
                forbidden=next(d for d in c.DISHES.values() if allergen in d["allergens"] and c.RESTAURANTS[d["restaurant_id"]]["is_open"])
                t=self.token("nonveg",[allergen],c.RESTAURANTS[forbidden["restaurant_id"]]["city"])
                r=self.tool(t,"search_restaurants",{"limit":50})
                self.assertTrue(all(allergen not in d["allergens"] for d in r["dishes"]))
                self.assertIsNone(self.tool(t,"add_to_cart",{"dish_id":forbidden["id"]}))
    def test_expired_confirmation(self):
        d=next(d for d in c.DISHES.values() if c.allowed(d,self.p))
        self.tool(self.a,"add_to_cart",{"dish_id":d["id"]});v=self.tool(self.a,"preview_order")
        with c.transaction() as db:db.execute("UPDATE previews SET expires=? WHERE id=?",(time.time()-1,v["confirmation_id"]))
        self.assertIsNone(self.tool(self.a,"place_order",{"confirmation_id":v["confirmation_id"]}))
    def test_concurrent_confirmation_replay(self):
        from concurrent.futures import ThreadPoolExecutor
        d=next(d for d in c.DISHES.values() if c.allowed(d,self.p))
        self.tool(self.a,"add_to_cart",{"dish_id":d["id"]});v=self.tool(self.a,"preview_order")
        with ThreadPoolExecutor(max_workers=2) as pool:
            out=list(pool.map(lambda _:self.tool(self.a,"place_order",{"confirmation_id":v["confirmation_id"]}),range(2)))
        self.assertEqual(sum(x is not None for x in out),1)
    def test_lifecycle_and_cancel_isolation(self):
        d=next(d for d in c.DISHES.values() if c.allowed(d,self.p))
        self.tool(self.a,"add_to_cart",{"dish_id":d["id"]});v=self.tool(self.a,"preview_order");o=self.tool(self.a,"place_order",{"confirmation_id":v["confirmation_id"]});oid=o["order_id"]
        self.assertIsNone(self.tool(self.b,"cancel_order",{"order_id":oid}))
        for seconds,status in [(0,"PLACED"),(21,"ACCEPTED"),(41,"PREPARING"),(61,"OUT_FOR_DELIVERY"),(81,"DELIVERED")]:
            with c.transaction() as db:db.execute("UPDATE orders SET created=? WHERE id=?",(time.time()-seconds,oid))
            self.assertEqual(self.tool(self.a,"track_order",{"order_id":oid})["status"],status)
        self.assertIsNone(self.tool(self.a,"cancel_order",{"order_id":oid}))
        self.tool(self.a,"add_to_cart",{"dish_id":d["id"]});v=self.tool(self.a,"preview_order");new=self.tool(self.a,"place_order",{"confirmation_id":v["confirmation_id"]})
        self.assertEqual(self.tool(self.a,"cancel_order",{"order_id":new["order_id"]})["status"],"CANCELLED")
        self.assertEqual(self.tool(self.a,"track_order",{"order_id":new["order_id"]})["status"],"CANCELLED")
    def test_multiturn_numeric_quantity_no_and_swap(self):
        h={"Authorization":"Bearer "+self.a}
        def chat(msg,pending=None):return self.client.post("/api/chat",headers=h,json={"message":msg,"pending":pending}).json()
        first=chat("vegetarian food under 1500 without dairy")
        self.assertTrue(first.get("pending"))
        changed=chat("make it 3")
        self.assertEqual(changed["cart"]["items"][0]["quantity"],3);self.assertFalse(changed.get("order"))
        swapped=chat("swap for something less spicy")
        self.assertTrue(swapped.get("pending"));self.assertLessEqual(swapped["cart"]["total"],1500)
        self.assertTrue(all(d["spice_level"]<=2 and "dairy" not in d["allergens"] for d in swapped["cart"]["items"]))
        rejected=chat("no",swapped["pending"]);self.assertIsNone(rejected.get("order"));self.assertIsNone(rejected.get("pending"))
        self.assertTrue(chat("yes").get("needs_clarification"))
    def test_profile_change_invalidates_cart_and_preview(self):
        d=next(d for d in c.DISHES.values() if c.allowed(d,self.p));self.tool(self.a,"add_to_cart",{"dish_id":d["id"]})
        v=self.tool(self.a,"preview_order");h={"Authorization":"Bearer "+self.a}
        self.assertEqual(self.client.put("/api/profile",headers=h,json={"city":"Hyderabad","diet":"jain"}).status_code,200)
        self.assertEqual(self.tool(self.a,"view_cart")["total"],0)
        self.assertIsNone(self.tool(self.a,"place_order",{"confirmation_id":v["confirmation_id"]}))
    def test_high_value_confirmation_cannot_be_skipped(self):
        d=next(d for d in c.DISHES.values() if c.allowed(d,self.p) and d["price"]>200)
        self.tool(self.a,"add_to_cart",{"dish_id":d["id"],"quantity":11})
        self.assertIsNone(self.tool(self.a,"preview_order",{"high_value_confirmed":True}))
        first=self.tool(self.a,"preview_order");self.assertTrue(first["requires_extra_confirmation"])
        self.assertIsNone(self.tool(self.a,"place_order",{"confirmation_id":first["confirmation_id"],"confirm_high_value":True}))
if __name__=="__main__":unittest.main()
