"""Catalogue, authentication and safe cart/order operations. No AI decisions here."""
import hashlib, hmac, json, math, os, secrets, sqlite3, time
from pathlib import Path
from contextlib import contextmanager
import re

ROOT = Path(__file__).parent
RESTAURANTS = {r["id"]:r for r in json.loads((ROOT/"data/restaurants.json").read_text())}
DISHES = {d["id"]:d for d in json.loads((ROOT/"data/dishes.json").read_text())}
CITY = {"Bengaluru":(12.9716,77.5946),"Mumbai":(19.076,72.8777),"Delhi":(28.6139,77.209),"Hyderabad":(17.385,78.4867),"Chennai":(13.0827,80.2707),"Pune":(18.5204,73.8567)}
DB = os.getenv("DB_PATH", str(ROOT/"twiggy.db"))
class ClosingConnection(sqlite3.Connection):
    def __exit__(self,exc_type,exc,traceback):
        try:return super().__exit__(exc_type,exc,traceback)
        finally:self.close()
def connection():
    c=sqlite3.connect(DB, timeout=15,factory=ClosingConnection); c.row_factory=sqlite3.Row
    return c
@contextmanager
def transaction():
    c=connection()
    try:
        c.execute("BEGIN IMMEDIATE"); yield c; c.commit()
    except Exception:
        c.rollback(); raise
    finally: c.close()
def init():
    with connection() as db:db.execute("PRAGMA journal_mode=WAL")
    with transaction() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS users(id TEXT PRIMARY KEY,email TEXT UNIQUE,password TEXT,profile TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS tokens(hash TEXT PRIMARY KEY,user_id TEXT NOT NULL,expires REAL NOT NULL);
        CREATE TABLE IF NOT EXISTS cart_policy(user_id TEXT PRIMARY KEY,policy TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS carts(user_id TEXT NOT NULL,dish_id TEXT NOT NULL,quantity INTEGER NOT NULL,PRIMARY KEY(user_id,dish_id));
        CREATE TABLE IF NOT EXISTS previews(id TEXT PRIMARY KEY,user_id TEXT NOT NULL,snapshot TEXT NOT NULL,expires REAL NOT NULL,used INTEGER DEFAULT 0,extra_confirm INTEGER DEFAULT 0);
        CREATE TABLE IF NOT EXISTS orders(id TEXT PRIMARY KEY,user_id TEXT NOT NULL,snapshot TEXT NOT NULL,created REAL NOT NULL,cancelled INTEGER DEFAULT 0);
        CREATE INDEX IF NOT EXISTS orders_user ON orders(user_id,created);
        CREATE INDEX IF NOT EXISTS previews_user ON previews(user_id,expires);
        """)
        # Intentionally public sandbox-only demo login, separate from real users.
        if not c.execute("SELECT 1 FROM users WHERE email=?",("demo@twiggy.example",)).fetchone():
            demo=profile({"city":"Hyderabad","diet":"veg","allergens":["peanut"],"budget":500})
            c.execute("INSERT INTO users VALUES(?,?,?,?)",("demo-"+secrets.token_hex(8),"demo@twiggy.example",password_hash("TwiggyDemo2026!"),json.dumps(demo)))

def digest(s): return hashlib.sha256(s.encode()).hexdigest()
def password_hash(password,salt=None):
    salt=salt or secrets.token_hex(16)
    return salt+":"+hashlib.pbkdf2_hmac("sha256",password.encode(),bytes.fromhex(salt),180000).hex()
def normalize_allergen(x):
    x=x.lower().strip().replace(" ","_").replace("-","_")
    return {"peanuts":"peanut","tree_nuts":"tree_nut","nuts":"tree_nut","milk":"dairy","eggs":"egg","prawn":"shellfish","prawns":"shellfish","shrimp":"shellfish"}.get(x,x)
def profile(p):
    diet=str(p.get("diet","veg")).lower()
    diet={"vegetarian":"veg","non-veg":"nonveg","non-vegetarian":"nonveg","eggetarian":"eggetarian"}.get(diet,diet)
    if diet=="egg": diet="eggetarian"
    if diet not in {"veg","jain","eggetarian","nonveg"}: raise ValueError("Invalid diet")
    city=str(p.get("city","Hyderabad"))
    city={"bangalore":"Bengaluru","bombay":"Mumbai","new delhi":"Delhi"}.get(city.lower(),city)
    city=next((x for x in CITY if x.lower()==city.lower()),None)
    if not city: raise ValueError("Unsupported city")
    budget=float(p.get("budget",500))
    if not math.isfinite(budget) or not 0<budget<=100000: raise ValueError("Invalid budget")
    lat,lng=CITY[city]
    lat=float(p.get("lat",lat));lng=float(p.get("lng",lng))
    if not (-90<=lat<=90 and -180<=lng<=180): raise ValueError("Invalid location")
    return {"diet":diet,"city":city,"allergens":sorted(set(normalize_allergen(x) for x in p.get("allergens",[]))),"budget":budget,"address":str(p.get("address",city))[:250],"lat":lat,"lng":lng}
def issue(c,uid):
    token=secrets.token_urlsafe(32)
    c.execute("INSERT INTO tokens VALUES(?,?,?)",(digest(token),uid,time.time()+86400*30))
    return token
def create_user(p,email=None,password=None):
    p=profile(p); uid=secrets.token_hex(12)
    if email is not None:
        email=email.strip().lower()
        if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+",email) or not 8<=len(password or "")<=256: raise ValueError("Valid email and password (8–256 characters) required")
    with transaction() as c:
        try: c.execute("INSERT INTO users VALUES(?,?,?,?)",(uid,email,password_hash(password) if password else None,json.dumps(p)))
        except sqlite3.IntegrityError: raise ValueError("Email already registered")
        return {"token":issue(c,uid),"profile":p}
def login(email,password):
    with transaction() as c:
        u=c.execute("SELECT * FROM users WHERE email=?",(email.strip().lower(),)).fetchone()
        if not u or not u["password"] or not hmac.compare_digest(u["password"],password_hash(password,u["password"].split(":")[0])): raise ValueError("Invalid credentials")
        return {"token":issue(c,u["id"]),"profile":json.loads(u["profile"])}
def authenticate(token):
    with connection() as c:
        u=c.execute("SELECT users.* FROM users JOIN tokens ON users.id=tokens.user_id WHERE tokens.hash=? AND tokens.expires>?",(digest(token),time.time())).fetchone()
        if not u: raise ValueError("Invalid or expired token")
        return u["id"],json.loads(u["profile"])
def update_profile(uid,p):
    p=profile(p)
    with transaction() as c:
        c.execute("UPDATE users SET profile=? WHERE id=?",(json.dumps(p),uid))
        c.execute("DELETE FROM previews WHERE user_id=?",(uid,))
        c.execute("DELETE FROM carts WHERE user_id=?",(uid,))
        c.execute("DELETE FROM cart_policy WHERE user_id=?",(uid,))
    return p
def eta(d,p):
    r=RESTAURANTS[d["restaurant_id"]]
    a,b=math.radians(p["lat"]),math.radians(r["lat"])
    h=math.sin((b-a)/2)**2+math.cos(a)*math.cos(b)*math.sin(math.radians(r["lng"]-p["lng"])/2)**2
    distance=6371*2*math.asin(math.sqrt(min(h,1)))
    return d["prep_minutes"]+math.ceil(distance/20*60)
def allowed(d,p,additional_allergens=(),diet=None):
    r=RESTAURANTS[d["restaurant_id"]]
    if not r["is_open"] or r["city"]!=p["city"]: return False
    for restriction in {p["diet"],diet or p["diet"]}:
        if restriction in ("veg","jain") and d["veg_type"]!="veg": return False
        if restriction=="jain" and not d["jain_friendly"]:return False
        if restriction=="eggetarian" and d["veg_type"]=="nonveg":return False
    return not (set(map(normalize_allergen,d["allergens"])) & (set(p["allergens"])|set(map(normalize_allergen,additional_allergens))))
def safe_dish(d,p):
    # Avoid passing any restaurant description into prompts or tool output.
    return {**d,"eta_minutes":eta(d,p),"restaurant_name":RESTAURANTS[d["restaurant_id"]]["name"],"city":p["city"]}
def search_restaurants(p,query="",cuisine="",veg=None,diet=None,max_price=None,min_rating=0,max_eta=None,spice_level=None,allergens=None,restaurant_id=None,limit=12,max_spice=None,**kwargs):
    max_price=kwargs.get("price",max_price); max_eta=kwargs.get("delivery_eta",max_eta)
    if diet is not None and diet not in {"veg","jain","eggetarian","nonveg"}:raise ValueError("Invalid diet filter")
    if max_price is not None and (not math.isfinite(max_price) or max_price<0):raise ValueError("Invalid maximum price")
    if max_eta is not None and max_eta<0:raise ValueError("Invalid maximum ETA")
    if not 0<=min_rating<=5:raise ValueError("Invalid minimum rating")
    query=query.lower().strip()
    found=[]
    for d in DISHES.values():
        r=RESTAURANTS[d["restaurant_id"]]
        if not allowed(d,p,allergens or [],diet): continue
        if restaurant_id and r["id"]!=restaurant_id:continue
        if query and not any(query in x.lower() for x in (d["name"],r["name"],r["cuisine"])): continue
        if cuisine and cuisine.lower() not in r["cuisine"].lower():continue
        if veg is True and d["veg_type"]!="veg":continue
        if kwargs.get("veg_type") and d["veg_type"]!=kwargs["veg_type"]:continue
        if max_price is not None and d["price"]>max_price:continue
        if min(d["rating"],r["rating"])<min_rating:continue
        if max_eta is not None and eta(d,p)>max_eta:continue
        if spice_level is not None and d["spice_level"]<spice_level:continue
        if max_spice is not None and d["spice_level"]>max_spice:continue
        found.append(safe_dish(d,p))
    found.sort(key=lambda d:(-d["rating"],d["eta_minutes"],d["price"]))
    result=found[:max(1,min(limit,50))]
    return {"restaurants":[{k:r[k] for k in ("id","name","city","cuisine","rating","is_open")} for r in (RESTAURANTS[x] for x in dict.fromkeys(d["restaurant_id"] for d in result))],"dishes":result,"total_matches":len(found)}
def get_menu(p,restaurant_id):
    r=RESTAURANTS.get(restaurant_id)
    if not r: raise ValueError("Restaurant not found")
    return {"restaurant":{k:r[k] for k in ("id","name","city","cuisine","rating","is_open")},"dishes":[safe_dish(d,p) for d in DISHES.values() if d["restaurant_id"]==restaurant_id and allowed(d,p)]}
def cart(c,uid,p):
    rows=c.execute("SELECT dish_id,quantity FROM carts WHERE user_id=? ORDER BY dish_id",(uid,)).fetchall()
    items=[{**safe_dish(DISHES[r["dish_id"]],p),"quantity":r["quantity"],"subtotal":DISHES[r["dish_id"]]["price"]*r["quantity"]} for r in rows]
    return {"items":items,"total":sum(x["subtotal"] for x in items),"eta_minutes":max((x["eta_minutes"] for x in items),default=0)}
def view_cart(uid,p):
    with connection() as c:return cart(c,uid,p)
def get_cart_policy(uid):
    with connection() as db:
        row=db.execute("SELECT policy FROM cart_policy WHERE user_id=?",(uid,)).fetchone()
        return json.loads(row["policy"]) if row else {}

def revoke_token(token):
    with transaction() as db:db.execute("DELETE FROM tokens WHERE hash=?",(digest(token),))

def set_cart_policy(uid,effective,max_total=None,max_eta=None,max_spice=None):
    """Only server-side chat orchestration sets temporary per-order constraints."""
    policy={"diet":effective["diet"],"allergens":effective["allergens"],"max_total":max_total,"max_eta":max_eta,"max_spice":max_spice}
    with transaction() as db:
        db.execute("INSERT INTO cart_policy VALUES(?,?) ON CONFLICT(user_id) DO UPDATE SET policy=excluded.policy",(uid,json.dumps(policy)))
        db.execute("DELETE FROM previews WHERE user_id=? AND used=0",(uid,))

def check_cart_policy(db,uid,p,snapshot):
    row=db.execute("SELECT policy FROM cart_policy WHERE user_id=?",(uid,)).fetchone()
    if not row:return
    policy=json.loads(row["policy"])
    if policy["max_total"] is not None and snapshot["total"]>policy["max_total"]:
        raise ValueError("That change would exceed your requested budget. Please choose a higher budget or fewer portions.")
    for item in snapshot["items"]:
        if not allowed(DISHES[item["id"]],p,policy["allergens"],policy["diet"]):
            raise ValueError("That change would violate your requested dietary or allergen constraints.")
        if policy["max_eta"] is not None and item["eta_minutes"]>policy["max_eta"]:
            raise ValueError("That change would exceed your requested delivery time.")
        if policy["max_spice"] is not None and item["spice_level"]>policy["max_spice"]:
            raise ValueError("That dish is spicier than requested.")

def saved_profile(db,uid):
    row=db.execute("SELECT profile FROM users WHERE id=?",(uid,)).fetchone()
    if not row:raise ValueError("User no longer exists")
    return json.loads(row["profile"])

def add_to_cart(uid,p,dish_id,quantity=1,replace=False,remove=False):
    d=DISHES.get(dish_id)
    if not d: raise ValueError("Dish not found")
    if quantity<0 or quantity>100 or int(quantity)!=quantity: raise ValueError("Quantity must be 0–100")
    if not remove and quantity and not allowed(d,p):raise ValueError("Dish violates diet, allergen, city or restaurant availability rules")
    with transaction() as c:
        saved=saved_profile(c,uid)
        if not remove and quantity and not allowed(d,saved):raise ValueError("Dish violates current profile or restaurant availability")
        old=c.execute("SELECT quantity FROM carts WHERE user_id=? AND dish_id=?",(uid,dish_id)).fetchone()
        new=0 if remove or quantity==0 else quantity if replace else quantity+(old["quantity"] if old else 0)
        if new>100:raise ValueError("Quantity limit exceeded")
        if new:c.execute("INSERT INTO carts VALUES(?,?,?) ON CONFLICT(user_id,dish_id) DO UPDATE SET quantity=excluded.quantity",(uid,dish_id,new))
        else:c.execute("DELETE FROM carts WHERE user_id=? AND dish_id=?",(uid,dish_id))
        c.execute("DELETE FROM previews WHERE user_id=? AND used=0",(uid,))
        snapshot=cart(c,uid,saved)
        check_cart_policy(c,uid,saved,snapshot)
        return snapshot
def preview_order(uid,p,high_value_confirmed=False):
    with transaction() as c:
        p=saved_profile(c,uid)
        snapshot=cart(c,uid,p)
        if not snapshot["items"]:raise ValueError("Cart is empty")
        check_cart_policy(c,uid,p,snapshot)
        if not all(allowed(DISHES[x["id"]],p) for x in snapshot["items"]):raise ValueError("Cart violates profile")
        if high_value_confirmed and snapshot["total"]>2000:
            previous=c.execute("SELECT id FROM previews WHERE user_id=? AND snapshot=? AND expires>? AND used=0 AND extra_confirm=0",(uid,json.dumps(snapshot,sort_keys=True),time.time())).fetchone()
            if not previous:raise ValueError("First preview and confirm the high-value amount")
        cid=secrets.token_urlsafe(24)
        c.execute("INSERT INTO previews VALUES(?,?,?,?,0,?)",(cid,uid,json.dumps(snapshot,sort_keys=True),time.time()+600,int(high_value_confirmed)))
        return {**snapshot,"confirmation_id":cid,"expires_in_seconds":600,"requires_extra_confirmation":snapshot["total"]>2000 and not high_value_confirmed,"over_default_budget":snapshot["total"]>p["budget"]}
def place_order(uid,p,confirmation_id,confirm_high_value=False):
    with transaction() as c:
        p=saved_profile(c,uid)
        row=c.execute("SELECT * FROM previews WHERE id=? AND user_id=?",(confirmation_id,uid)).fetchone()
        if not row or row["used"] or row["expires"]<time.time():raise ValueError("Valid, unused confirmation id required")
        current=cart(c,uid,p)
        check_cart_policy(c,uid,p,current)
        if json.dumps(current,sort_keys=True)!=row["snapshot"]:raise ValueError("Cart changed; preview again")
        if not current["items"] or not all(allowed(DISHES[x["id"]],p) for x in current["items"]):raise ValueError("Order violates safety rules")
        if current["total"]>2000 and not (confirm_high_value and row["extra_confirm"]):raise ValueError("High-value order requires separate confirmation and new preview")
        oid="T"+secrets.token_hex(6).upper()
        c.execute("INSERT INTO orders VALUES(?,?,?,?,0)",(oid,uid,json.dumps(current),time.time()))
        c.execute("UPDATE previews SET used=1 WHERE id=?",(confirmation_id,))
        c.execute("DELETE FROM carts WHERE user_id=?",(uid,))
        c.execute("DELETE FROM cart_policy WHERE user_id=?",(uid,))
        return {"order_id":oid,"status":"PLACED",**current}
def track_order(uid,order_id):
    with connection() as c:
        row=c.execute("SELECT * FROM orders WHERE id=? AND user_id=?",(order_id,uid)).fetchone()
        if not row:raise ValueError("Order not found")
        stages=["PLACED","ACCEPTED","PREPARING","OUT_FOR_DELIVERY","DELIVERED"]
        status="CANCELLED" if row["cancelled"] else stages[min(int((time.time()-row["created"])/20),4)]
        return {"order_id":order_id,"status":status,**json.loads(row["snapshot"])}
def cancel_order(uid,order_id):
    with transaction() as c:
        row=c.execute("SELECT * FROM orders WHERE id=? AND user_id=?",(order_id,uid)).fetchone()
        if not row:raise ValueError("Order not found")
        if time.time()-row["created"]>=60:raise ValueError("Order already out for delivery")
        c.execute("UPDATE orders SET cancelled=1 WHERE id=?",(order_id,));return {"order_id":order_id,"status":"CANCELLED"}

def usual_order(uid,p):
    """Look up a past order without exposing another user's history."""
    with connection() as db:
        rows=db.execute("SELECT snapshot FROM orders WHERE user_id=? AND cancelled=0 ORDER BY created DESC LIMIT 10",(uid,)).fetchall()
        for row in rows:
            items=json.loads(row["snapshot"])["items"]
            if items and all(allowed(DISHES[item["id"]],p) for item in items):
                return items
    return []
