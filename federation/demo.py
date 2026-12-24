"""Entirely fictional data; never includes a connected account or private audit."""
from .analyze import analyze_workflow
from .audit import plan
def report():
    specs=[
      ("example-org/document-suite","private",188,{"linux":350,"self_hosted":0},"""on: [push, pull_request]
jobs:
  test:
    runs-on: ubuntu-latest
    steps:
      - run: pip install -e .
      - run: pytest
"""),
      ("example-user/application-tracker","private",95,{"windows":215,"linux":30}, """on: [push, pull_request]
concurrency: ci
jobs:
  test:
    runs-on: windows-latest
    steps:
      - uses: actions/setup-python@v5
        with:
          cache: pip
      - run: python -m playwright install chromium
  web:
    runs-on: ubuntu-latest
    steps:
      - run: npm ci
"""),
      ("example-org/web-platform","private",72,{"linux":90}, """on:
  push:
    paths: ['web/**']
jobs:
  build:
    runs-on: ubuntu-latest
    steps:
      - uses: docker/build-push-action@v6
"""),
      ("example-user/research-benchmark","public",23,{"linux":30},"""on: [push]
jobs:
  checks:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/setup-python@v5
        with:
          cache: pip
""")]
    rows=[]
    for name,vis,count,m,y in specs:
        rows.append({"name":name,"visibility":vis,"archived":False,"runs_observed":count,"sampled_runs":10,"minutes":m,"cancelled":count//8,"failed":count//20,"same_sha_workflow_groups":count//15,"push_pr_overlap_groups":count//30,"workflows":[analyze_workflow(".github/workflows/ci.yml",y)],"warnings":[]})
    return {"schema_version":1,"mode":"demo","generated_at":"2026-12-24T00:00:00Z","days":30,"providers":{"github":{"status":"demo","repositories":rows,"notes":["Fictional examples; sampled minutes are not actual billing."]},"azure":{"status":"demo","projects":[{"name":"Example CI","builds_observed":47,"elapsed_build_minutes":420,"failed":4,"cancelled":2,"warnings":[]}],"notes":["Elapsed build minutes, not hosted usage."]},"heroku":{"status":"demo","apps":[{"name":"example-toolkit","region":"us","dynos":[{"type":"web","size":"eco","state":"up"}],"warnings":[]}],"notes":["Credit balance and Eco usage are not retrieved."]}}}
