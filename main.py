"""One deployable FastAPI application with an official streamable HTTP MCP server."""
from contextlib import asynccontextmanager
from contextvars import ContextVar
from pathlib import Path
from typing import Any
from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings
import commerce as c
import agent
import json, asyncio

identity=ContextVar("identity")
mcp=FastMCP("Twiggy Genie",stateless_http=True,json_response=True,streamable_http_path="/mcp",transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False))
def user():return identity.get()

@mcp.tool()
def search_restaurants(query:str="", cuisine:str="", veg:bool|None=None, diet:str|None=None,max_price:float|None=None,min_rating:float=0,max_eta:int|None=None,spice_level:int|None=None,allergens:list[str]|None=None,restaurant_id:str|None=None,limit:int=12)->dict[str,Any]:
    """Search open local restaurants and safe dishes using optional filters."""
    _,p=user();return c.search_restaurants(p,query,cuisine,veg,diet,max_price,min_rating,max_eta,spice_level,allergens,restaurant_id,limit)
@mcp.tool()
def get_menu(restaurant_id:str)->dict[str,Any]:
    """Get a restaurant's menu, filtered for the authenticated user's constraints."""
    _,p=user();return c.get_menu(p,restaurant_id)
@mcp.tool()
def add_to_cart(dish_id:str,quantity:int=1,replace:bool=False,remove:bool=False)->dict[str,Any]:
    """Add, change, or remove a dish. Reject dietary and allergen violations."""
    uid,p=user();return c.add_to_cart(uid,p,dish_id,quantity,replace,remove)
@mcp.tool()
def view_cart()->dict[str,Any]:
    """Return the current user's cart and total."""
    uid,p=user();return c.view_cart(uid,p)
@mcp.tool()
def preview_order(high_value_confirmed:bool=False)->dict[str,Any]:
    """Show total and obtain a short-lived confirmation token. High-value orders require extra consent."""
    uid,p=user();return c.preview_order(uid,p,high_value_confirmed)
@mcp.tool()
def place_order(confirmation_id:str,confirm_high_value:bool=False)->dict[str,Any]:
    """Place an order only after user confirmation and a valid preview token."""
    uid,p=user();return c.place_order(uid,p,confirmation_id,confirm_high_value)
@mcp.tool()
def track_order(order_id:str)->dict[str,Any]:
    """Track an authenticated user's order through simulated delivery stages."""
    uid,_=user();return c.track_order(uid,order_id)
@mcp.tool()
def cancel_order(order_id:str)->dict[str,Any]:
    """Cancel an order before it has gone out for delivery."""
    uid,_=user();return c.cancel_order(uid,order_id)

mcp_app=mcp.streamable_http_app()
@asynccontextmanager
async def lifespan(app):
    c.init()
    async with mcp.session_manager.run():yield
app=FastAPI(title="Twiggy Genie",lifespan=lifespan)

def auth(request):
    token=request.headers.get("authorization","")
    if not token.lower().startswith("bearer "):raise HTTPException(401,"Bearer token required")
    try:return c.authenticate(token[7:])
    except ValueError:raise HTTPException(401,"Invalid or expired token")

@app.middleware("http")
async def authenticate_mcp(request,call_next):
    if request.url.path.rstrip("/")=="/mcp":
        try:ident=auth(request)
        except HTTPException as e:return JSONResponse({"error":e.detail},status_code=401,headers={"WWW-Authenticate":"Bearer"})
        reset=identity.set(ident)
        try:return await call_next(request)
        finally:identity.reset(reset)
    return await call_next(request)

@app.exception_handler(ValueError)
async def bad_request(request,e):return JSONResponse({"detail":str(e)},status_code=400)
@app.get("/health")
def health():return {"status":"ok","restaurants":len(c.RESTAURANTS),"dishes":len(c.DISHES)}
@app.post("/api/eval/token")
def eval_token(profile:dict):return c.create_user(profile)
@app.post("/api/signup")
def signup(body:dict):return c.create_user(body.get("profile",{}),body.get("email"),body.get("password"))
@app.post("/api/login")
def login(body:dict):return c.login(body.get("email",""),body.get("password",""))
@app.get("/api/profile")
def get_profile(request:Request):return auth(request)[1]
@app.put("/api/profile")
def set_profile(body:dict,request:Request):
    uid,_=auth(request);return c.update_profile(uid,body)
@app.get("/api/restaurants")
def restaurants(request:Request,query:str="",cuisine:str="",max_price:float|None=None,max_eta:int|None=None):
    _,p=auth(request);return c.search_restaurants(p,query=query,cuisine=cuisine,max_price=max_price,max_eta=max_eta)
@app.get("/api/restaurants/{restaurant_id}/menu")
def menu(restaurant_id:str,request:Request):
    _,p=auth(request);return c.get_menu(p,restaurant_id)
@app.get("/api/cart")
def get_cart(request:Request):
    uid,p=auth(request);return c.view_cart(uid,p)
@app.post("/api/cart")
def add_cart(body:dict,request:Request):
    uid,p=auth(request);return c.add_to_cart(uid,p,body["dish_id"],body.get("quantity",1),body.get("replace",False),body.get("remove",False))
@app.post("/api/orders/preview")
def preview(request:Request,body:dict):
    uid,p=auth(request);return c.preview_order(uid,p,body.get("high_value_confirmed",False))
@app.post("/api/orders")
def place(request:Request,body:dict):
    uid,p=auth(request);return c.place_order(uid,p,body["confirmation_id"],body.get("confirm_high_value",False))
@app.get("/api/orders/{order_id}")
def track(order_id:str,request:Request):return c.track_order(auth(request)[0],order_id)
@app.get("/api/orders/{order_id}/stream")
async def order_stream(order_id:str,request:Request):
    uid,_=auth(request)
    c.track_order(uid,order_id)
    async def statuses():
        previous=None
        while not await request.is_disconnected():
            status=c.track_order(uid,order_id)
            if status["status"]!=previous:
                previous=status["status"]
                yield "data: "+json.dumps({"order_id":order_id,"status":previous})+"\n\n"
            if previous in ("DELIVERED","CANCELLED"):break
            await asyncio.sleep(3)
    return StreamingResponse(statuses(),media_type="text/event-stream",headers={"Cache-Control":"no-cache","X-Accel-Buffering":"no"})
@app.post("/api/orders/{order_id}/cancel")
def cancel(order_id:str,request:Request):return c.cancel_order(auth(request)[0],order_id)
@app.post("/api/chat")
def chat(request:Request,body:dict):
    uid,p=auth(request);return agent.chat(uid,p,str(body.get("message",""))[:2000],body.get("history",[]),body.get("pending"))
@app.post("/api/chat/stream")
async def chat_stream(request:Request,body:dict):
    uid,p=auth(request)
    async def events():
        yield "data: "+json.dumps({"type":"thinking"})+"\n\n"
        out=await asyncio.to_thread(agent.chat,uid,p,str(body.get("message",""))[:2000],body.get("history",[]),body.get("pending"))
        for tool in out["tool_calls"]:yield "data: "+json.dumps({"type":"tool","tool":tool})+"\n\n"
        for word in out["reply"].split():yield "data: "+json.dumps({"type":"delta","text":word+" "})+"\n\n"
        yield "data: "+json.dumps({"type":"done","result":out})+"\n\n"
    return StreamingResponse(events(),media_type="text/event-stream")

@app.get("/")
def home():return FileResponse(Path(__file__).parent/"static/index.html")
app.mount("/static",StaticFiles(directory=Path(__file__).parent/"static"),name="static")
# Mount the SDK app last; it serves precisely /mcp.
app.mount("/",mcp_app)
