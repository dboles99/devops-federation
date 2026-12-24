"""Read-only dashboard; authenticated production sessions never dispatch provider jobs."""
import os,json,threading
from pathlib import Path
from fastapi import FastAPI,HTTPException,Depends,Request
from fastapi.responses import FileResponse,JSONResponse,RedirectResponse,HTMLResponse
from fastapi.staticfiles import StaticFiles
from .audit import inventory,plan
from .demo import report
from .billing import configured_quotas
from .routing import route_jobs
from .auth import GitHubSignIn,LoginError,FLOW_COOKIE,SESSION_COOKIE,FLOW_TTL,SESSION_TTL

app=FastAPI(title="DevOps Federation",version="0.2.0",docs_url=None,redoc_url=None,openapi_url=None)
static=Path(__file__).parent/"static"
app.mount("/static",StaticFiles(directory=static),name="static")
lock=threading.Lock()
state={"report":report(),"refreshing":False,"error":None}
identity=GitHubSignIn()
# Hosted deployments and any configured provider credentials fail closed.
demo_mode=not any(os.environ.get(k) for k in ("DYNO","FEDERATION_AUTH_MODE","FEDERATION_OAUTH_CLIENT_ID","FEDERATION_SNAPSHOT","GITHUB_TOKEN","AZURE_DEVOPS_PAT","HEROKU_API_KEY","GITHUB_BILLING_TOKEN","FEDERATION_QUOTA_JSON","FEDERATION_ROUTING_PROFILES_JSON"))
if identity.configured and os.environ.get("FEDERATION_SNAPSHOT"):
    try: state["report"]=json.loads(Path(os.environ["FEDERATION_SNAPSHOT"]).read_text())
    except (OSError,ValueError):state["error"]="Snapshot unavailable."

@app.middleware("http")
async def security_headers(request,call_next):
    response=await call_next(request)
    response.headers["Cache-Control"]="no-store"
    response.headers["Referrer-Policy"]="no-referrer"
    response.headers["X-Content-Type-Options"]="nosniff"
    response.headers["X-Frame-Options"]="DENY"
    return response

def access(request:Request):
    if demo_mode:
        return None
    if not identity.configured:
        raise HTTPException(503,"Account authentication is not configured.")
    user=identity.user(request.cookies.get(SESSION_COOKIE))
    if not user:
        raise HTTPException(401,"Sign in with GitHub.")
    return user

@app.get("/")
def index(request:Request):
    if not demo_mode and not identity.configured:
        return HTMLResponse("<h1>Dashboard setup required</h1><p>Configure GitHub account authentication.</p>",status_code=503)
    if not demo_mode and not identity.user(request.cookies.get(SESSION_COOKIE)):
        return RedirectResponse("/auth/login",status_code=303)
    return FileResponse(static/"index.html")

@app.get("/auth/login")
def login():
    if not identity.configured:
        raise HTTPException(503,"Account authentication is not configured.")
    try: flow,url=identity.begin()
    except ValueError: raise HTTPException(503,"Sign-in unavailable.")
    response=RedirectResponse(url,status_code=303)
    response.set_cookie(FLOW_COOKIE,flow,max_age=FLOW_TTL,secure=True,httponly=True,samesite="lax",path="/")
    return response

@app.get("/auth/callback")
def callback(request:Request,code:str="",state:str=""):
    try: token=identity.complete(request.cookies.get(FLOW_COOKIE),state,code)
    except LoginError as exc:
        response=HTMLResponse("<h1>Sign-in failed</h1><p>Diagnostic: "+exc.code+"</p><p><a href='/auth/login'>Try again</a>.</p>",status_code=403)
    except ValueError:
        response=HTMLResponse("<h1>Sign-in failed</h1><p>Sign-in unavailable. <a href='/auth/login'>Try again</a>.</p>",status_code=403)
    else:
        identity.logout(request.cookies.get(SESSION_COOKIE))
        response=RedirectResponse("/",status_code=303)
        response.set_cookie(SESSION_COOKIE,token,max_age=SESSION_TTL,secure=True,httponly=True,samesite="lax",path="/")
    response.delete_cookie(FLOW_COOKIE,secure=True,httponly=True,samesite="lax",path="/")
    return response

@app.get("/signed-out")
def signed_out():
    return HTMLResponse("<h1>Signed out</h1><p><a href='/auth/login'>Sign in with GitHub</a></p>")

@app.get("/api/session")
def session(user=Depends(access)):
    return {"authenticated":bool(user),"login":user.get("login") if user else None}

@app.post("/auth/logout")
def logout(request:Request,_=Depends(access)):
    if request.headers.get("x-federation-refresh")!="1":
        raise HTTPException(403,"Explicit dashboard request required.")
    identity.logout(request.cookies.get(SESSION_COOKIE))
    response=JSONResponse({"status":"signed_out"})
    response.delete_cookie(SESSION_COOKIE,secure=True,httponly=True,samesite="lax",path="/")
    return response

@app.get("/api/audit")
def snapshot(_=Depends(access)):
    with lock: data=dict(state)
    if data["report"].get("mode")=="live":
        data["report"]={**data["report"],"quota":configured_quotas(os.environ)}
    return JSONResponse(data)

@app.post("/api/refresh")
def refresh(request:Request,user=Depends(access)):
    if not user:raise HTTPException(403,"Account sign-in is required for live data.")
    if request.headers.get("x-federation-refresh")!="1":raise HTTPException(403,"Explicit dashboard refresh required.")
    with lock:
        if state["refreshing"]:return {"status":"already_running"}
        state["refreshing"]=True;state["error"]=None
    def task():
        try:
            result=inventory()
            with lock:state["report"]=result
        except Exception:
            with lock:state["error"]="Audit could not complete."
        finally:
            with lock:state["refreshing"]=False
    threading.Thread(target=task,daemon=True).start()
    return {"status":"started"}

@app.get("/api/plan")
def planning(linux:int=3600,windows:int=1700,github_credit:float=18,azure_minutes:int=1800,heroku_hours:int=1000,used_heroku_hours:float=0,portable_small:int=0,reserve:float=.1,_=Depends(access)):
    try:return plan(linux,windows,github_credit,azure_minutes,heroku_hours,used_heroku_hours,portable_small,reserve)
    except (ValueError,OverflowError):raise HTTPException(400,"Invalid planning inputs")

def routing_profiles():
    try:
        profiles=json.loads(os.environ.get("FEDERATION_ROUTING_PROFILES_JSON") or "{}")
        return profiles if isinstance(profiles,dict) else {}
    except ValueError:return {}

@app.get("/api/routing/profiles")
def profiles(user=Depends(access)):
    return {"profiles":sorted(routing_profiles()) if user else [],"mode":"planning_only"}

@app.post("/api/routing/plan")
def routing_plan(request:Request,jobs:list[dict],user=Depends(access)):
    if not user or request.headers.get("x-federation-refresh")!="1":
        raise HTTPException(403,"Explicit authenticated simulation required.")
    try:return route_jobs(routing_profiles(),jobs,configured_quotas(os.environ))
    except (ValueError,TypeError,KeyError,AttributeError,OverflowError):
        raise HTTPException(400,"Invalid job or profile configuration.")
