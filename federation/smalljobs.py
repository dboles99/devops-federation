"""Fixed, tiny Heroku tasks; no repository cloning, shell inputs or provider writes."""
import argparse
from .demo import report

def main():
    p=argparse.ArgumentParser()
    p.add_argument("task",choices=("self-check","demo-audit"))
    args=p.parse_args()
    if args.task=="self-check":print("Federation packaged task is available.")
    else:print("Synthetic audit repositories:",len(report()["providers"]["github"]["repositories"]))
if __name__=="__main__":main()
