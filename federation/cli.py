import argparse,json
from pathlib import Path
from . import __version__
from .audit import inventory,plan
from .demo import report
def main(argv=None):
    p=argparse.ArgumentParser(description="Cloud-only CI audit; no pipeline execution.",prog="federation")
    p.add_argument("--version",action="version",version=__version__)
    sub=p.add_subparsers(dest="command",required=True)
    a=sub.add_parser("audit");a.add_argument("--demo",action="store_true");a.add_argument("--days",type=int,default=30);a.add_argument("--max-repos",type=int,default=100);a.add_argument("--max-runs",type=int,default=100);a.add_argument("--sample",type=int,default=10);a.add_argument("--output",type=Path)
    c=sub.add_parser("plan")
    for name,default in [("linux",3600),("windows",1700),("github-credit",18),("azure-minutes",1800),("heroku-hours",1000),("used-heroku-hours",0),("portable-small",0),("reserve",.1)]:c.add_argument("--"+name,type=float,default=default)
    args=p.parse_args(argv)
    if args.command=="audit":
        if not (1<=args.days<=90 and 1<=args.max_repos<=500 and 1<=args.max_runs<=1000 and 0<=args.sample<=100):p.error("Audit bounds exceeded")
        data=report() if args.demo else inventory(args.days,args.max_repos,args.max_runs,args.sample)
        serialized=json.dumps(data,indent=2)
        if args.output:
            # Use private permissions on newly created snapshot.
            import os
            fd=os.open(args.output,os.O_WRONLY|os.O_CREAT|os.O_TRUNC,0o600)
            with os.fdopen(fd,"w") as f:f.write(serialized+"\n")
        else:print(serialized)
    else:
        d=vars(args);d.pop("command");print(json.dumps(plan(**d),indent=2))
if __name__=="__main__":main()
