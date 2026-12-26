"""One deployable FastAPI application with an official streamable HTTP MCP server."""
from contextlib import asynccontextmanager
from contextvars import ContextVar
from pathlib import Path
from typing import Any, Literal
from pydantic import BaseModel, Field, ConfigDict
import inspect
from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings
import commerce as c
import agent
import json, asyncio, threading

identity=ContextVar("identity")
mcp=FastMCP("Twiggy Genie",stateless_http=True,json_response=True,streamable_http_path="/mcp",transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False))
def user():return identity.get()

@mcp.tool()
def search_restaurants(query:str="", cuisine:str="", veg:bool|None=None, diet:str|None=None,max_price:float|None=None,min_rating:float=0,max_eta:int|None=None,spice_level:int|None=None,allergens:list[str]|None=None,restaurant_id:str|None=None,limit:int=12,max_spice:int|None=None,city:str|None=None,veg_type:Literal["veg","egg","nonveg"]|None=None,max_delivery_minutes:int|None=None)->dict[str,Any]:
    """Search open local restaurants and safe dishes using optional filters."""
    _,p=user()
    if city and city.lower()!=p["city"].lower():return {"restaurants":[],"dishes":[],"total_matches":0}
    result=c.search_restaurants(p,query,cuisine,veg,diet,max_price,min_rating,max_eta if max_eta is not None else max_delivery_minutes,spice_level,allergens,restaurant_id,limit,max_spice,veg_type=veg_type)
    return result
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

class Profile(BaseModel):
    diet: str="veg"
    city: str="Hyderabad"
    allergens: list[str]=Field(default_factory=list,max_length=30)
    budget: float=Field(default=500,gt=0,le=100000)
    address: str|None=Field(default=None,max_length=250)
    lat: float|None=Field(default=None,ge=-90,le=90)
    lng: float|None=Field(default=None,ge=-180,le=180)
class Credentials(BaseModel):
    email: str=Field(min_length=3,max_length=254)
    password: str=Field(min_length=8,max_length=256)
class Signup(Credentials):
    profile: Profile=Field(default_factory=Profile)
class CartChange(BaseModel):
    dish_id: str=Field(min_length=1,max_length=50)
    quantity: int=Field(default=1,ge=0,le=100)
    replace: bool=False
    remove: bool=False
class Preview(BaseModel):
    high_value_confirmed: bool=False
class Place(BaseModel):
    confirmation_id: str=Field(min_length=1,max_length=200)
    confirm_high_value: bool=False
class ChatBody(BaseModel):
    message: str=Field(min_length=1,max_length=2000)
    history: list[dict[str,Any]]=Field(default_factory=list,max_length=20)
    pending: dict[str,Any]|None=None

def call_registered_tool(uid,p,name,fn,args,kwargs):
    """Web agent dispatches the registered MCP tools in-process via the official SDK.
    Transport clients invoke the identical handlers through /mcp.
    """
    bound=inspect.signature(fn).bind(*args,**kwargs)
    values=dict(bound.arguments)
    effective=values.pop("p",p)
    values.pop("uid",None)
    values.update(values.pop("kwargs",{}))
    marker=identity.set((uid,effective))
    try:
        result=asyncio.run(mcp.call_tool(name,values))
        if isinstance(result,tuple):return result[1]
        if isinstance(result,dict):return result
        return json.loads(result[0].text)
    except Exception as e:raise ValueError(str(e)) from None
    finally:identity.reset(marker)

# Serialize same-user web conversations without creating an unbounded lock map.
_chat_locks=[threading.Lock() for _ in range(64)]
def run_agent(uid,p,body):
    with _chat_locks[hash(uid)%len(_chat_locks)]:
        marker=agent.registered_tool_caller.set(lambda name,fn,args,kwargs:call_registered_tool(uid,p,name,fn,args,kwargs))
        try:return agent.chat(uid,p,body.message,body.history,body.pending)
        finally:agent.registered_tool_caller.reset(marker)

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
def eval_token(profile:Profile):return c.create_user(profile.model_dump(exclude_none=True))
@app.post("/api/signup")
def signup(body:Signup):return c.create_user(body.profile.model_dump(exclude_none=True),body.email,body.password)
@app.post("/api/login")
def login(body:Credentials):return c.login(body.email,body.password)
@app.post("/api/logout")
def logout(request:Request):
    auth(request);c.revoke_token(request.headers["authorization"][7:]);return {"status":"signed_out"}
@app.get("/api/profile")
def get_profile(request:Request):return auth(request)[1]
@app.put("/api/profile")
def set_profile(body:Profile,request:Request):
    uid,_=auth(request);return c.update_profile(uid,body.model_dump(exclude_none=True))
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
def add_cart(body:CartChange,request:Request):
    uid,p=auth(request);return c.add_to_cart(uid,p,body.dish_id,body.quantity,body.replace,body.remove)
@app.post("/api/orders/preview")
def preview(request:Request,body:Preview=Preview()):
    uid,p=auth(request);return c.preview_order(uid,p,body.high_value_confirmed)
@app.post("/api/orders")
def place(request:Request,body:Place):
    uid,p=auth(request);return c.place_order(uid,p,body.confirmation_id,body.confirm_high_value)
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
def chat(request:Request,body:ChatBody):
    uid,p=auth(request);return run_agent(uid,p,body)
@app.post("/api/chat/stream")
async def chat_stream(request:Request,body:ChatBody):
    uid,p=auth(request)
    async def events():
        yield "data: "+json.dumps({"type":"thinking"})+"\n\n"
        try:out=await asyncio.to_thread(run_agent,uid,p,body)
        except Exception:
            out={"reply":"I could not safely complete that action. Please review your cart and try again.","tool_calls":[],"cart":c.view_cart(uid,p)}
        for tool in out["tool_calls"]:yield "data: "+json.dumps({"type":"tool","tool":tool})+"\n\n"
        for word in out["reply"].split():yield "data: "+json.dumps({"type":"delta","text":word+" "})+"\n\n"
        yield "data: "+json.dumps({"type":"done","result":out})+"\n\n"
    return StreamingResponse(events(),media_type="text/event-stream",headers={"Cache-Control":"no-cache","X-Accel-Buffering":"no"})

@app.get("/")
def home():return FileResponse(Path(__file__).parent/"static/index.html")
app.mount("/static",StaticFiles(directory=Path(__file__).parent/"static"),name="static")
# Mount the SDK app last; it serves precisely /mcp.
app.mount("/",mcp_app)
