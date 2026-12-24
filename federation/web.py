"""Read-only dashboard. Live audit refreshes provider data, never provider state."""
import os,json,secrets,threading
from pathlib import Path
from fastapi import FastAPI,HTTPException,Depends,Request
from fastapi.security import HTTPBasic,HTTPBasicCredentials
from fastapi.responses import FileResponse,JSONResponse
from fastapi.staticfiles import StaticFiles
from .audit import inventory,plan
from .demo import report
app=FastAPI(title="DevOps Federation",version="0.1.0",docs_url=None,redoc_url=None,openapi_url=None)
static=Path(__file__).parent/"static"
app.mount("/static",StaticFiles(directory=static),name="static")
auth=HTTPBasic(auto_error=False)
lock=threading.Lock()
state={"report":report(),"refreshing":False,"error":None}
password=os.environ.get("FEDERATION_DASHBOARD_PASSWORD","")
if password and os.environ.get("FEDERATION_SNAPSHOT"):
    try: state["report"]=json.loads(Path(os.environ["FEDERATION_SNAPSHOT"]).read_text())
    except (OSError,ValueError):state["error"]="Snapshot unavailable."

def access(creds:HTTPBasicCredentials|None=Depends(auth)):
    if password:
        if not creds or not secrets.compare_digest(creds.password.encode(),password.encode()):
            raise HTTPException(401,"Authentication required",headers={"WWW-Authenticate":"Basic"})
    elif state["report"].get("mode")!="demo":
        raise HTTPException(503,"Live reports require dashboard authentication.")

@app.get("/")
def index(_=Depends(access)):
    return FileResponse(static/"index.html",headers={"Cache-Control":"no-store"})
@app.get("/api/audit")
def snapshot(_=Depends(access)):
    with lock: data=dict(state)
    return JSONResponse(data,headers={"Cache-Control":"no-store"})
@app.post("/api/refresh")
def refresh(request:Request,_=Depends(access)):
    if not password:raise HTTPException(403,"Configure dashboard password to use live data.")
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
