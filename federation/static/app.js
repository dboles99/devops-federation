"use strict";
const $=id=>document.getElementById(id);
const elt=(tag,text,cls)=>{const e=document.createElement(tag);if(text!==undefined)e.textContent=text;if(cls)e.className=cls;return e};
let report=null, repos=[];
function node(id,children){$(id).replaceChildren(...children)}
function bars(id,entries,runner=false){const max=Math.max(1,...entries.map(x=>x[1]));node(id,entries.map(([name,v])=>{const row=elt('div',undefined,'barrow'),label=elt('div',undefined,'barlabel'),track=elt('div',undefined,'bartrack'),fill=elt('div',undefined,runner?'barfill runnerfill':'barfill');label.append(elt('span',name),elt('b',String(v)));fill.style.width=(100*v/max)+'%';track.append(fill);row.append(label,track);return row}))}
function findings(r){return (r.workflows||[]).flatMap(w=>w.findings||[])}
function render(data){
 report=data.report;const p=report.providers||{};repos=p.github?.repositories||[];
 $('mode').textContent=report.mode==='demo'?'Fictional demo':'Live snapshot';
 $('period').textContent=(report.days||30)+'-day audit · '+new Date(report.generated_at).toLocaleString();
 $('notice').textContent=data.error||(data.refreshing?'Audit in progress. Results will update when complete.':report.mode==='demo'?'Demo data is fictional. Configure read-only credentials and sign in for a live audit.':'Read-only audit. Review truncation warnings and billing reports.');
 $('refresh').disabled=!!data.refreshing;
 const sum=(fn)=>repos.reduce((a,r)=>a+fn(r),0);
 node('kpis',[['Repositories',repos.length],['Runs observed',sum(r=>r.runs_observed||0)],['Sampled runs',sum(r=>r.sampled_runs||0)],['Workflow findings',sum(r=>findings(r).length)],['Private repositories',repos.filter(r=>r.visibility==='private').length],['Repeat candidates',sum(r=>r.duplicate_candidate_runs||0)]].map(([n,v])=>{const e=elt('article',undefined,'kpi');e.append(elt('span',n,'muted'),elt('strong',v.toLocaleString()));return e}));
 bars('bars',[...repos].sort((a,b)=>b.runs_observed-a.runs_observed).slice(0,7).map(r=>[r.name,r.runs_observed||0]));
 const mins=['linux','windows','macos','self_hosted','unknown'].map(k=>[k,sum(r=>r.minutes?.[k]||0)]);bars('runnerbars',mins,true);
 const cost=sum(r=>r.visibility==='public'?0:(r.minutes?.linux||0)*.006+(r.minutes?.windows||0)*.01+(r.minutes?.macos||0)*.062);
 $('gross').textContent='Sampled standard private hosted gross estimate: $'+cost.toFixed(2)+' (not extrapolated; excludes unknown runners).';
 renderRepos();
 renderBilling(report);
 if(p.github?.inaccessible_repositories?.length) $('notice').textContent+=' Some selected repositories could not be accessed.';
 node('cards',['github','azure','heroku'].map(key=>{const d=p[key]||{},e=elt('article',undefined,'provider');e.append(elt('h3',{github:'GitHub Actions',azure:'Azure DevOps',heroku:'Heroku'}[key]),elt('strong',d.status||'not configured'));const items=d.repositories||d.projects||d.apps||[];e.append(elt('p',items.length+' inventory entries'));if(d.inventory_truncated)e.append(elt('p','Inventory capped by audit limits.','warning'));for(const r of items.slice(0,key==='github'?0:10)){e.append(elt('p',r.name+('builds_observed'in r?' · '+r.builds_observed+' builds':r.dynos?' · '+r.dynos.length+' dynos':''),'muted'));for(const w of r.warnings||[])e.append(elt('p',w,'warning'))}for(const n of d.notes||[])e.append(elt('p',n,'muted'));if(d.error)e.append(elt('p',d.error,'warning'));return e}));
}
function renderRepos(){const filter=$('search').value.toLowerCase();node('repos',repos.filter(r=>r.name.toLowerCase().includes(filter)).sort((a,b)=>b.runs_observed-a.runs_observed).map(r=>{const tr=elt('tr'),td=elt('td'),b=elt('button',r.name);b.onclick=()=>show(r);td.append(b);tr.append(td,...[r.visibility,(r.runs_observed??0)+(r.runs_truncated?' +':''),r.sampled_runs??0,findings(r).length].map(x=>elt('td',String(x))));return tr}))}
function show(r){const out=[elt('h3',r.name),elt('p','Cancelled: '+(r.cancelled||0)+' · Failed: '+(r.failed||0)+' · Same-commit repeat groups: '+(r.same_sha_workflow_groups||0)+' · Push/PR overlaps: '+(r.push_pr_overlap_groups||0),'muted')];if(r.cache_usage?.status==='connected')out.push(elt('p','Active cache: '+r.cache_usage.count+' entries · '+(Number(r.cache_usage.bytes)/1048576).toFixed(1)+' MiB (not a hit-rate measurement).','muted'));for(const w of r.workflows||[]){out.push(elt('h3',w.path));for(const j of w.jobs||[])out.push(elt('p',j.name+' — '+j.runner+(j.matrix?' · matrix':''),'muted'));const ul=elt('ul');for(const f of w.findings||[])ul.append(elt('li',f.detail));out.push(ul)}for(const w of r.warnings||[])out.push(elt('p',w,'warning'));node('detail',out)}
async function load(){try{const resp=await fetch('/api/audit');if(!resp.ok)throw Error();const d=await resp.json();render(d);if(d.refreshing)setTimeout(load,4000)}catch{$('notice').textContent='Could not load audit. Check authentication.'}}
$('search').addEventListener('input',renderRepos);
$('refresh').onclick=async()=>{try{const r=await fetch('/api/refresh',{method:'POST',headers:{'X-Federation-Refresh':'1'}});if(!r.ok)throw Error();load()}catch{$('notice').textContent='Live refresh unavailable. Sign in and configure read-only provider credentials.'}};
$('planning').onsubmit=async e=>{e.preventDefault();try{const params=new URLSearchParams(new FormData(e.target)),r=await fetch('/api/plan?'+params);if(!r.ok)throw Error();const x=await r.json(),wrap=elt('div',undefined,'plancards');for(const [k,n]of [['azure_windows','Azure Windows'],['azure_linux','Azure Linux'],['github_windows','GitHub Windows'],['github_linux','GitHub Linux'],['heroku_candidate_minutes','Heroku candidates'],['queued_windows','Queued Windows'],['queued_linux','Queued Linux']]){const c=elt('div',undefined,'result');c.append(elt('span',n,'muted'),elt('b',String(x[k])+' min'));wrap.append(c)}node('plan',[wrap,elt('p',x.notes.join(' '),'muted')])}catch{node('plan',[elt('p','Invalid plan inputs.','warning')])}};
load();$('planning').requestSubmit();

$('signout').onclick=async()=>{const r=await fetch('/auth/logout',{method:'POST',headers:{'X-Federation-Refresh':'1'}});if(r.ok)location.assign('/signed-out')};
fetch('/api/session').then(r=>r.ok?r.json():null).then(d=>{if(d?.authenticated){$('identity').textContent=d.login;$('signout').hidden=false}}).catch(()=>{});

function renderBilling(r){
 const b=r.billing||{},q=r.quota||{}, money=v=>v==null?'Unavailable':'$'+Number(v).toFixed(2);
 const cells=b.status==='connected'?[['Gross Actions',money(b.actions_gross)],['Discounts',money(b.actions_discount)],['Net Actions',money(b.actions_net)]]:[['Actual Actions billing',b.status||'Not configured']];
 node('billingcards',cells.map(([k,v])=>{const c=elt('div',undefined,'result');c.append(elt('span',k,'muted'),elt('b',v));return c}));
 node('quotacards',['github','azure','heroku'].map(k=>{const x=q[k]||{},c=elt('article',undefined,'provider');c.append(elt('h3',k),elt('strong',x.status||'Unknown'),elt('p',x.remaining==null?'Remaining quota unavailable':Number(x.remaining).toLocaleString()+' '+x.unit+' remaining'));if(x.observed_at)c.append(elt('p','Observed '+new Date(x.observed_at).toLocaleString(),'muted'));if(x.net_cost_usd!=null)c.append(elt('p','Reported net cost '+money(x.net_cost_usd)));return c}));
 node('billrows',[elt('p',b.note||'No verified billing report.','muted'),...(b.entries||[]).slice(0,100).map(x=>elt('p',x.repository+' · '+x.sku+' · '+x.quantity+' '+x.unit+' · '+money(x.net),'muted'))]);
}
fetch('/api/routing/profiles').then(r=>r.ok?r.json():null).then(d=>{
 const ids=d?.profiles||[]; node('profile',ids.map(x=>{const o=elt('option',x);o.value=x;return o}));
 $('routebutton').disabled=!ids.length;
 if(!ids.length)node('routeout',[elt('p','No private opt-in profiles configured.','muted')]);
}).catch(()=>{});
$('routingform').onsubmit=async e=>{e.preventDefault();try{
 const r=await fetch('/api/routing/plan',{method:'POST',headers:{'Content-Type':'application/json','X-Federation-Refresh':'1'},body:JSON.stringify([{profile:$('profile').value,revision:$('revision').value}])});
 if(!r.ok)throw Error();const d=await r.json();node('routeout',d.decisions.map(x=>elt('p',x.status+(x.provider?' · '+x.provider+' · '+x.reserved+' '+x.unit:'')+' — '+x.reason)));
}catch{node('routeout',[elt('p','Simulation unavailable. Check profile and quota configuration.','warning')])}};
