#!/bin/bash
# Browser validation of the offline static recorded-demo build served on loopback (headless gstack browser; only http://127.0.0.1:4173 is visited).
# Usage: browser_validate_static.sh OUT_DIR     (start the server first: validate_isolated.py -- python3 -m http.server 4173 --bind 127.0.0.1 -d dashboard/dist-offline)
B=$HOME/.claude/skills/gstack/browse/dist/browse
OUT=${1:?out dir}; BASE=http://127.0.0.1:4173; mkdir -p "$OUT"
check() { # label
  $B js "JSON.stringify({label:'$1',url:location.hash,title:[...document.querySelectorAll('h1,h2')].map(e=>e.textContent.trim()).slice(0,2),overflowPx:document.documentElement.scrollWidth-document.documentElement.clientWidth,external:performance.getEntriesByType('resource').map(r=>r.name).filter(n=>!n.startsWith(location.origin)),resources:performance.getEntriesByType('resource').length,leak:/\/Users\/|\/private\/|api[_-]?key|Bearer /i.test(document.body.innerText)})"
}
for vp in 1440x900 1280x800 390x844; do
  $B viewport $vp >/dev/null
  echo "## viewport $vp"
  $B goto "$BASE/#/research/finalist" >/dev/null; $B js "new Promise(r=>setTimeout(r,1500))" >/dev/null
  check "finalist-$vp"; $B console --errors | head -5; $B screenshot "$OUT/finalist-$vp.png" >/dev/null
  for s in 1 2 3 4 5 6 7; do
    $B goto "$BASE/#/present/$s" >/dev/null; $B js "new Promise(r=>setTimeout(r,500))" >/dev/null
    check "present-$s-$vp"; [ "$s" = 1 ] || [ "$s" = 3 ] || [ "$s" = 5 ] && $B screenshot "$OUT/present-$s-$vp.png" >/dev/null
  done
  $B console --errors | head -5
done
$B viewport 1440x900 >/dev/null
echo "## keyboard navigation"
$B goto "$BASE/#/present/1" >/dev/null; $B js "new Promise(r=>setTimeout(r,500))" >/dev/null
$B press ArrowRight >/dev/null; $B js "JSON.stringify({after_right:location.hash,progress:document.querySelector('[role=progressbar]').getAttribute('aria-label')})"
$B press End >/dev/null; $B js "JSON.stringify({after_end:location.hash})"
$B press ArrowRight >/dev/null; $B js "JSON.stringify({after_right_at_end:location.hash})"
$B press Home >/dev/null; $B js "JSON.stringify({after_home:location.hash})"
$B press ArrowLeft >/dev/null; $B js "JSON.stringify({after_left_at_start:location.hash})"
$B press Escape >/dev/null; $B js "new Promise(r=>setTimeout(r,500))" >/dev/null; $B js "JSON.stringify({after_escape:location.hash,tab:[...document.querySelectorAll('h2')].map(e=>e.textContent).slice(0,1)})"
echo "## existing Research Lab tabs + new tab"
for vp in 1440x900 1280x800 390x844; do
  $B viewport $vp >/dev/null; $B goto "$BASE/#/research" >/dev/null; $B js "new Promise(r=>setTimeout(r,1200))" >/dev/null
  $B js "(async()=>{const out=[];const btns=[...document.querySelectorAll('nav[aria-label=\"Research pages\"] button')];for(const b of btns){b.click();await new Promise(r=>setTimeout(r,500));out.push({tab:b.textContent.trim(),h2:(document.querySelector('main h2, h2')||{}).textContent,overflow:document.documentElement.scrollWidth-document.documentElement.clientWidth,empty:document.body.innerText.length<200,err:document.querySelector('.text-rose-300,[role=alert]')!==null,loading:[...document.querySelectorAll('[role=status]')].some(e=>/Loading/.test(e.textContent))})}return JSON.stringify({vp:'$vp',count:btns.length,tabs:out})})()"
  $B console --errors | head -3
done
echo "## recorded demo home and network summary"
$B goto "$BASE/#/recorded" >/dev/null; $B js "new Promise(r=>setTimeout(r,800))" >/dev/null; check recorded; $B screenshot "$OUT/recorded-home.png" >/dev/null
$B js "JSON.stringify({requests:performance.getEntriesByType('resource').map(r=>new URL(r.name).pathname)})"
echo "## content assertions (recorded replay, expired approval, no action controls, denominators)"
$B viewport 1440x900 >/dev/null
$B goto "$BASE/#/present/3" >/dev/null; $B js "new Promise(r=>setTimeout(r,800))" >/dev/null
$B js "JSON.stringify({scene3:{recordedReplay:/RECORDED REPLAY/.test(document.body.innerText),expired:/EXPIRED/.test(document.body.innerText),noNewExport:/no new export|Shown as history only/i.test(document.body.innerText),actionButtons:[...document.querySelectorAll('button')].map(b=>b.textContent.trim()).filter(t=>/approve|export|download|run repair|start|import repository|renew/i.test(t))}})"
$B goto "$BASE/#/research/finalist" >/dev/null; $B js "new Promise(r=>setTimeout(r,1200))" >/dev/null
$B js "JSON.stringify({finalist:{denominators:['227 / 227','28,994 complete documentation examples','24 paired queries','1,269 chunks','12 fixture-conditions','0 / 12','0 / 4'].map(s=>[s,document.body.innerText.includes(s)]),incident:/UNAUTHORIZED INCIDENT/.test(document.body.innerText),notEstimable:/NOT ESTIMABLE/.test(document.body.innerText),allThreeConditions:['B0','B1','B2'].every(k=>document.body.innerText.includes(k)),notVerifiedCharges:/not verified (financial )?(charges|billing)/i.test(document.body.innerText),liveControls:[...document.querySelectorAll('button,input,textarea,select')].map(e=>e.textContent.trim()||e.type).filter(t=>/approve|export|download|run|start|import/i.test(t))}})"
$B goto "$BASE/#/safety" >/dev/null; $B js "new Promise(r=>setTimeout(r,500))" >/dev/null; $B js "JSON.stringify({safetyRecorded:/recorded/i.test(document.body.innerText)})"
$B goto "$BASE/#/workspace" >/dev/null; $B js "new Promise(r=>setTimeout(r,500))" >/dev/null; $B js "JSON.stringify({workspaceDisabled:/Not available in the public recorded demo/i.test(document.body.innerText),apiRequests:performance.getEntriesByType('resource').map(r=>new URL(r.name).pathname).filter(p=>p.startsWith('/api'))})"
