import {lang,t,roles,name,label,color,model} from './i18n.js'
import {createCube} from './cube3d.js'

const $=s=>document.querySelector(s),page=document.body.dataset.page,home=page==='index'
const safe=v=>String(v??'').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;')
const title=t('四核协同工作台','4-Core Multi-Agent Studio')
document.documentElement.lang=lang
document.title='Cube · '+title
document.body.classList.toggle('light',localStorage.theme==='light')
const paths={
 hub:'M12 2 22 12 12 22 2 12ZM12 8 16 12 12 16 8 12Z',
 executor:'m7 6-6 6 6 6m10-12 6 6-6 6M14 3l-4 18',
 advisor:'M12 2 3 6v6q1 6 9 10 8-4 9-10V6ZM8 12l3 3 5-6',
 scout:'M2 10 22 2 14 22l-3-9ZM11 13 22 2',
 cube:'M12 2 22 7v10l-10 5-10-5V7ZM2 7l10 5 10-5M12 12v10',
 tasks:'M9 5h12M9 12h12M9 19h12M2 5l2 2 3-4M2 12l2 2 3-4M2 19l2 2 3-4',
 pulse:'M1 12h6l3-9 4 18 3-9h6',pipeline:'M2 4h7v7H2zM15 13h7v7h-7zM9 7h9v4m-3 5H6v-3',
 lang:'M1 5h13M7 2v3M4 8q2 6 8 8M12 5Q10 14 2 17M12 22l5-13 5 13m-8-4h6',
 lan:'M4 3h16v13H4zM8 21h8m-4-5v5',theme:'M12 2a10 10 0 1 0 .01 0M12 2v20M16 5v14m3-11v8',
 refresh:'M21 11a9 9 0 1 0-2 7M21 4v7h-7',bolt:'M14 2 4 14h7l-1 8 10-13h-7Z',
 usage:'M4 20V10m8 10V4m8 16V7',setup:'M2 6h9m4 0h7M2 17h4m4 0h12M11 3h4v6h-4zM6 14h4v6H6z',
 index:'M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z',
 search:'M10 3a7 7 0 1 0 .01 0M15 15l6 6',link:'M10 8l3-3a5 5 0 0 1 7 7l-3 3M14 16l-3 3a5 5 0 0 1-7-7l3-3m-2 9 10-10'
}
const icon=k=>`<svg class="icon" viewBox="0 0 24 24"><path d="${paths[k]}"/></svg>`
const btn=(key,html,cls='',tip='')=>`<button type="button" data-act="${key}" class="${cls}" title="${safe(tip)}">${html}</button>`
const roleTag=r=>`<b style="--c:${color[r]}" class="role">${name(r)}</b>`
const route=l=>roleTag(l.from_core)+' → '+roleTag(l.to_core)
const stamp=v=>new Date(v).toTimeString().slice(0,8)
const pct=v=>v==null?'—':(v>=10?Math.round(v):v.toFixed(1))+'%'
function cleanTitle(text=''){
  for(let line of text.split(/\r?\n/)){
    line=line.replace(/^[#>*\s-]+/,'').replace(/\*\*/g,'').trim()
    if(/^(Single-Axis Task Brief|1[.)]?\s*Request and scope|1\. Scope \/ 范围)[:：]?$/i.test(line))continue
    line=line.replace(/^(?:(?:Goal|User requested)\s*[:：]\s*)+/i,'')
    if(line)return line.replace(/C:[\\/]Users[\\/][^\\/\s]+/gi,'~')
  }
  return ''
}
function taskTitle(x){
  const title=cleanTitle(x.title||'')
  const full=cleanTitle(x.brief||x.contract||'')
  // Stored titles may be truncated at 90 code points.
  return (full.startsWith(title)?full:title)||t('任务','Task')
}
const wave=[
  ['scout','hub','情报汇入','Scout intel'],
  ['hub','advisor','关口审查','Gate review'],
  ['advisor','executor','合约派单','Task dispatch'],
  ['executor','hub','验收回执','Verification receipt']
].map(([from_core,to_core,label_zh,label_en])=>({from_core,to_core,label_zh,label_en}))
const tabs={index:t('工作台','Studio'),setup:t('规则与接入','Blueprint')}
const newTask=t('发起','Dispatch'),cal=t('额度校准','Calibrate'),local=t('局域网','LAN')
let demo=localStorage.demo==='1',tab='index',state,cube,focus=null,status='all',query='',intel=false,notice,version=0
const modal=$('dialog')
function toast(msg){
  const output=$('output'),host=modal.open?modal:document.body
  host.append(output)
  output.textContent=msg;clearTimeout(notice)
  notice=setTimeout(()=>$('output').textContent='',3500)
}
async function request(path,data){
  const res=await fetch('/api/'+path,data?{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)}:{})
  const obj=await res.json()
  if(!res.ok)throw Error(obj.error)
  return obj
}
function preview(s){
  const time=n=>new Date(Date.now()+n*60000).toISOString()
  roles.forEach((r,i)=>{
    const c=s.cores[r]
    c.weekly_reset_at=time(3640)
    if(r!=='scout')Object.assign(c,{active_sessions:[3,2,1][i],weekly_pct:[74,88,36][i],'5h_reset_at':time([138,216,48][i])})
  })
  Object.assign(s.cores.scout,{'5h_pct':null,'5h_reset_at':null,weekly_pct:81,weekly_calls:19,weekly_limit:100,
    desktop_bot:{weekly_pct:62,weekly_reset_at:time(1970),bridge:{status:'online',online:true,used_1h:4,hourly_limit:60,used_24h:21,daily_limit:400}},
    cache:{rt:8,fc:3,gate:2}})
  s.tasks=[
    ['scout','verified',t('核对外部来源与采集时间','Validate sources and timestamps')],
    ['executor','verified',t('同步本地会话记录','Sync local sessions')],
    ['executor','verified',t('整理四核协同验收清单','Prepare collaboration checklist')],
    ['advisor','completed',t('审核发布前的视觉与语气规范','Review visual and tone guidelines')],
    ['scout','awaiting_confirm',t('拟稿本周开发工具动态','Draft weekly tooling updates')],
    ['executor','dispatched',t('优化工作台的实时配额刷新','Optimize live quota refresh')]
  ].map(([role,status,brief],i)=>({role,status,brief,contract:brief,id:'D0'+i,at:time(i*4-26)}))
  Object.assign(s.tasks[4],{exec:'grok-bot',tier:'t2'})
  s.gates=s.gate_types.slice(0,3).map((gate,i)=>({gate,reason:label[gate],at:time(-60+i*14)}))
  Object.assign(s.gate_budget,{used:3,remaining:1})
  s.decisions=[{title:t('确认新版工作台发布范围','Confirm release scope'),status:'pending',id:'preview'}]
  s.links.forEach((l,i)=>l.at=time(i-3))
  s.intel=[{kind:'rt',observed_at:time(-7),summary:t('本周开发工具动态已汇总','Weekly tooling digest ready'),sources:[]}]
}
async function refresh(force=false){
  if(demo&&state?.demo&&!force)return
  const token=++version
  try{
    const next=await request('state?demo='+Number(demo)+'&lang='+lang)
    if(token!==version)return
    if(demo)preview(next)
    const prev=state?.links.at(-1)?.id
    const fresh=next.links.slice(prev?next.links.findIndex(l=>l.id===prev)+1:0)
    state=next
    if(!$('header').children.length)layout()
    update()
    if(cube&&fresh.length&&(prev||demo||Date.now()-Date.parse(fresh.at(-1).at)<15000))cube.play(fresh.slice(-4))
  }catch(e){toast(e.message);if($('#sync'))$('#sync').className='off'}
}
function layout(){
  cube?.stop();cube=null
  const views=Object.keys(tabs).map(k=>btn('tab-'+k,tabs[k],tab===k?'on':'')).join('')
  $('header').innerHTML=`<div class="brand"><a href="/">${icon('cube')}Cube</a><button data-act="demo" title="${t('切换数据模式','Switch data mode')}"><i id="sync"></i><span id="bridge"></span></button></div>
    ${home?'<nav>'+views+'</nav>':''}
    <div class="tools">${btn('lang',lang==='zh'?'中 / EN':'EN / 中')+btn('theme',icon('theme')+t('主题','Theme'))}
    ${home?`<a href="/cube" target="_blank">${t('全屏','Fullscreen')} ↗</a>`:''}
    ${btn('help',t('? 说明','? Guide'))}${btn('command','⌘ K','key','Ctrl K')}${home?btn('new','+ '+newTask,'primary'):''}</div>`
  const stage=`<section class="stage">
    <div class="row"><h2>CubeAgent</h2>
    ${btn('wave',icon('bolt')+t('演练','Simulate'),'end')}</div>
    <div class="scene"><canvas></canvas>${roles.map(r=>btn('role-'+r,`<i style="--c:${color[r]}"></i>${name(r)}`,'anchor')).join('')}</div>
    <div class="row controls"><span id="signal"></span>${btn('reset',icon('refresh')+t('复位','Reset'))+btn('pause',t('暂停','Pause'))}</div></section>`
  $('main').className=home?tab:page
  $('main').innerHTML=page==='widget'?'<section id="widget"></section>':page==='cube'?stage:tab==='index'?`
  <div class="left">${stage}<div id="cards"></div></div>
  <div class="right">
   <section id="pending" hidden></section>
   <section class="tasks"><div class="row"><h2>${t('合约任务','Contracts')} <small id="count"></small></h2>
    <button data-act="gate"></button><span id="filter" hidden></span><nav id="statuses"></nav>
    <label class="search">${icon('search')}<input type="search" placeholder="${t('搜索','Search')}  /"></label></div><div id="rows"></div></section>
   <section class="feed"><div class="row"><h2>${t('实时动态','Activity')}</h2><nav id="feedTabs"></nav></div><div id="events"></div></section>
  </div>`:''
  if($('canvas')){cube=createCube($('canvas'),signal);cube.focus=focus}
  if($('.search input')){
    $('.search input').value=query
    $('.search input').oninput=e=>{query=e.target.value;tasks()}
  }
}
function select(r){focus=focus===r?null:r;if(cube)cube.focus=focus;update()}
function remaining(v){
  const m=Math.ceil((Date.parse(v)-Date.now())/60000)
  return !Number.isFinite(m)?'—':m<=0?'0m':m>=1440?Math.floor(m/1440)+'d '+Math.floor(m%1440/60)+'h':Math.floor(m/60)+'h '+m%60+'m'
}
const botOf=c=>c.desktop_bot||{}
const bridgeOf=c=>botOf(c).bridge||c.bridge||{}
function resetTime(c,window,personal=false){
  const primary=window===(c['5h_pct']==null?'weekly':'5h')
  const status=c[window+'_window_state']??(primary?c.window_state:null)
  if(status==='ready')return `<span class="countdown ready">${label.ready}</span>`
  const at=c[window+'_reset_at']||(primary?c.reset_at:null)
  if(!Number.isFinite(Date.parse(at)))return personal?'—':''
  const date=new Date(at)
  const text=personal?`${date.getMonth()+1}/${date.getDate()} ${stamp(at).slice(0,5)}`:remaining(at)
  return `<span class="countdown">${icon('refresh')}${text}</span>`
}
function bridgeUsage(bridge){
  const usage=(unit,used,limit)=>`<span>${unit} ${used??'—'}/${limit??'—'}</span>`
  return `<span class="meta">Bridge ${usage('1h',bridge.used_1h,bridge.hourly_limit)} ${usage('24h',bridge.used_24h,bridge.daily_limit)}</span>`
}
function freshness(c){
  const age=Math.max(0,Date.now()-Date.parse(c.updated_at))
  const stale=age>900000
  const source=c.source||'fallback'
  const names={live:t('实时','Live'),calibrated:t('已校准','Calibrated'),estimated:t('估算','Estimated'),fallback:t('回退','Fallback')}
  const elapsed=Number.isFinite(age)?Math.floor(age/60000)+t(' 分钟',' min'):t('未知','unknown')
  const tip=[label[c.status],names[source],t('缓存时间 ','Cache age ')+elapsed]
  if(stale)tip.push(t('已过期','Stale'))
  return {tip:tip.join(' · '),warn:stale||source==='estimated'||source==='fallback'}
}
function card(r){
  const c=state.cores[r],scout=r==='scout',bot=botOf(c),budget=state.gate_budget
  const window=scout?'weekly':'5h',primary=c[window+'_pct']
  const activity=r==='advisor'&&c.active_sessions==null?
    t('关口余 ','Gates ')+budget.remaining+'/'+(budget.limit??4):
    (c.active_sessions??'—')+' '+t('会话',c.active_sessions===1?'session':'sessions')
  const detail=scout?
    `${t('调用','Calls')} ${c.weekly_calls??'—'}/${c.weekly_limit??'—'}`:
    `${t('周','Week')} ${pct(c.weekly_pct)}${resetTime(c,'weekly')}`
  const cache=Object.values(c.cache||{}).reduce((a,b)=>a+b,0)
  const {tip,warn}=freshness(c)
  const botTip=t('个人周额度与本地重置时间','Personal weekly quota and local reset time')
  const target=scout?'Scout API':name(r)
  return `<section class="card" style="--c:${color[r]}">
    <button data-act="role-${r}" aria-pressed="${focus===r}" title="${safe(tip)}"${warn?' data-warning':''}>
      <span class="row"><i></i><strong>${target}</strong>${scout?'':`<small>${model[r]}</small>`}
      <span class="end quota"><span class="unit">${scout?t('周','Week'):'5h'}</span><b>${pct(primary)}</b>${resetTime(c,window)}</span></span>
      <span class="track"><span style="width:${primary??0}%"></span></span>
      <span class="row weekly">${detail}<small class="end">${c.status==='ok'?'':label[c.status]}</small></span>
      ${scout?`<span class="row bot" title="${botTip}">Grok Bot <strong>${pct(bot.weekly_pct)}</strong>${resetTime(bot,'weekly',true)}</span>
      ${bridgeUsage(bridgeOf(c))}`:''}
    </button>
    <div class="card-actions" role="group" aria-label="${target}"><span class="meta">${scout?t('缓存 ','Cache ')+cache:activity}</span>
      ${btn('ready-'+r,t('已重置','Reset'),'end',target+t(' · 标记额度已重置',' · Mark quota as reset'))}
      ${btn('cal-'+r,t('校准','Calibrate'),'',target+' · '+cal)}</div></section>`
}
function decisions(){
  const pending=state.decisions.filter(d=>['pending','defer'].includes(d.status))
  $('#pending').hidden=!pending.length
  $('#pending').innerHTML=pending.map(d=>`<div class="row">${icon('advisor')}<strong>${label[d.status]}</strong><span class="clip">${safe(d.title)}</span>${['approve','defer','reject'].map(k=>btn(k+'-'+d.id,label[k],k==='approve'?'accent':'')).join('')}</div>`).join('')
  $('[data-act=gate]').innerHTML=icon('advisor')+t('关口','Gate')+' '+state.gate_budget.used+'/'+state.gate_budget.limit
}
const empty=t('暂无记录','No records')
function taskBadge(x){
  return x.status==='awaiting_confirm'?`<span class="badge">${label.awaiting_confirm}</span>`:''
}
function tasks(){
  const list=state.tasks.filter(x=>(!focus||focus==='hub'||focus===x.role)&&(status==='all'||status===x.status||status==='active'&&['dispatched','rework','awaiting_confirm'].includes(x.status))&&(taskTitle(x)+' '+(x.brief||x.contract)).toLowerCase().includes(query.toLowerCase())).reverse()
  $('#count').textContent=list.length
  $('#statuses').innerHTML=['all','active','completed','verified'].map(k=>btn('status-'+k,label[k],status===k?'on':'')).join('')
  $('#filter').hidden=!focus
  $('#filter').innerHTML=focus?btn('role-all',name(focus)+' ×'):''
  $('#rows').innerHTML=list.map(x=>{
    const title=taskTitle(x)
    return btn('detail-'+x.id,`<i class="${x.status}"></i><span class="task-title"><span class="clip">${safe(title)}</span>${taskBadge(x)}</span><span>${route({from_core:'hub',to_core:x.role})}</span><time>${stamp(x.at).slice(0,5)}</time> ›`,'task',title+' · '+label[x.status])
  }).join('')||`<div class="empty">${empty}</div>`
}
function events(){
  $('#feedTabs').innerHTML=btn('pulse',t('协同流','Stream'),!intel?'on':'')+btn('intel',t('情报卡','Intel'),intel?'on':'')
  const opened=[...document.querySelectorAll('#events details[open]')].map(d=>d.dataset.at)
  $('#events').innerHTML=(intel?state.intel:state.links).slice().reverse().map(l=>intel?
    `<details data-at="${safe(l.observed_at)}" ${opened.includes(l.observed_at)?'open':''}><summary>${stamp(l.observed_at)} · ${l.kind} · ${safe(l.summary||l.title||l.sources[0]?.url)}</summary><pre>${safe(JSON.stringify(l,null,2))}</pre></details>`:
    `<div class="event"><time>${stamp(l.at)}</time><i style="--c:${color[l.from_core]}"></i><span>${route(l)}</span><span>${safe(l['label_'+lang])}</span><small>${l.status==='demo'?'':label[l.status]||safe(l.status)}</small></div>`).join('')||empty
}
const setupPrompt=t('使用 Cube。Hub 拆解意图并锁定边界，派发简报不超过 6144 字节的四段合约。Executor 执行并提交测试与视觉证据。Advisor 只在六类关口审查，5 小时最多 4 次。Scout 校验来源与时效后汇入情报。由 Hub 验收。','Use Cube. Hub scopes and dispatches four-part contracts with briefs up to 6144 bytes. Executor returns tests and visual evidence. Advisor reviews six gate types, up to four times per five hours. Scout validates dated sources. Hub verifies receipts.')
const template=t('B+ 四点审查（简报 ≤ 3 KB）\n1. 裁决\n2. 风险\n3. 修正\n4. 验收证据','B+ review (brief ≤ 3 KB)\n1. Verdict\n2. Risks\n3. Fix\n4. Acceptance evidence')
const copyBtn=key=>btn('copy-'+key,t('复制','Copy'),'accent')
const help=t('界面使用说明','Web Studio User Guide')
const hints={
  tasks:t('默认仅登记。勾选运行后，Codex 无沙箱执行，Scout API 向 xAI 发送简报，Grok Bot 经桌面桥接收任务。','Record only by default. Run launches Codex without a sandbox, sends the brief to xAI via Scout API, or hands it to Grok Bot via the desktop bridge.'),
  scout:t('手动填写 ≤ 2 KB 情报卡，附来源链接和日期。intel_ingest 校验格式并筛查提示词注入后归档。','Enter a card (≤ 2 KB) with dated source URLs. intel_ingest checks format and screens for prompt injection before archiving.'),
  gates:t('预约 Advisor (Claude Opus) 审查，滚动 5 小时最多 4 次，额度未知时 3 次。复制生成的 B+ 四点简报到空白对话。','Reserve an Advisor (Claude Opus) review, up to four per rolling five hours (three if quota is unknown). Copy the four-point B+ brief into a new chat.'),
  decisions:t('登记需要人工拍板的事项。在工作台置顶栏批准、暂缓或拒绝。','Pin a decision to the Studio for human approval, deferral or rejection.')
}
const kinds={tasks:t('派单','Dispatch'),scout:t('侦察','Intel'),gates:t('关口','Gate'),decisions:t('决策','Decision')}
const summary=t('点配额卡筛选任务，拖动流形旋转，滚轮缩放。演练仅在本页播放。用 + 发起登记工作，打开任务提交回执并验收。','Click a quota card to filter tasks. Drag to rotate and scroll to zoom. Simulate plays locally. Use + Dispatch to log work, then open a task to submit and verify a receipt.')
function guide(){
  const sections=[
    [t('四核与配额','Roles and quotas'),t('Hub 规划与验收，Executor 执行，Advisor 把关，Scout 侦察。卡片显示剩余额度与重置倒计时，点击卡片或流形标签筛选，再点清除。Hub 显示全部。已重置会清除该核校准和熔断，Scout 仅重置 API。','Hub plans and verifies, Executor builds, Advisor reviews and Scout researches. Cards show remaining quota and resets. Click a card or core label to filter, again to clear. Hub shows all. Reset clears local overrides and the fuse. Scout resets only the API.')],
    ['CubeAgent',summary+' Scout → Hub → Advisor → Executor → Hub'],
    ['+ '+newTask,Object.keys(kinds).map(k=>btn('create-'+k,kinds[k],'accent')+' '+hints[k]).join('<br>')],
    [t('任务与动态','Contracts and activity'),t('按状态或关键词查找任务。打开合约，提交回执后验收或写明原因返工，再次完成后复核。实时动态可切换协同流和情报卡。','Filter by status or keyword. Open the contract and choose Complete with a receipt. Verify the evidence or request Rework with notes and review again after completion. Switch Activity between Stream and Intel.')],
    [t('快捷工具','Shortcuts'),t('⌘K / Ctrl K 打开命令面板，可校准、刷新、切换轮询或打开小窗。/ 搜索，N 发起，? 说明，Esc 关闭。','⌘K / Ctrl K opens commands for calibration, refresh, polling and the widget. / searches, N dispatches, ? opens this guide and Esc closes it.')]
  ]
  show(help,'<div class="guide">'+sections.map(([heading,body])=>'<h3>'+heading+'</h3><p>'+body+'</p>').join('')+'</div>')
}
function secondary(){
    const rules=t(['拆解意图 · 锁定边界 · 验收回执','四段合约 · 执行与视觉自检','六类关口 · B+ 审查','实时侦察 · 来源校验与桌面同步'],['Scope and verify','Execute contracts and inspect visuals','Review six gate types','Validate sources and sync'])
    $('main').innerHTML=`<section><div class="row"><h2>${t('一键接入指令','Quick start')}</h2>${copyBtn('setup')}</div><p>${setupPrompt}</p><pre>python -m cube serve</pre>${btn('lan','iPad / '+local,'accent')}<hr><h2>${help}</h2><p>${summary}</p>${btn('help','? '+help,'accent')}</section>
     <section><h2>${t('四核路由表','Routing')}</h2><table>${roles.map((r,i)=>`<tr><td>${roleTag(r)}</td><td>${rules[i]}</td></tr>`).join('')}</table></section>
     <section><div class="row"><h2>${t('B+ 四点关口模板','B+ gate template')}</h2>${copyBtn('template')}</div><pre>${template}</pre></section>`

}
function update(){
  const bridge=bridgeOf(state.cores.scout)
  $('#sync').className=demo||state.polling?'':'off'
  $('#bridge').textContent=demo?t('演示模式','Demo'):t('实盘','Live')+' · Bridge '+(label[bridge.status]||'—')
  if(page==='widget'){
    $('#widget').innerHTML=roles.map(r=>{
      const c=state.cores[r],week=t('周','Week')
      const bot=botOf(c)
      const quota=r==='scout'?
        `API ${c.weekly_calls??'—'}/${c.weekly_limit??'—'} · <span class="unit">${week}</span> ${pct(c.weekly_pct)} ${resetTime(c,'weekly')}<br>Grok Bot ${pct(bot.weekly_pct)} ${resetTime(bot,'weekly',true)}`:
        `<span class="unit">5h</span> ${pct(c['5h_pct'])} ${resetTime(c,'5h')} · ${week} ${pct(c.weekly_pct)} ${resetTime(c,'weekly')}`
      return `<div class="row">${roleTag(r)}<span class="end">${quota}</span></div>`
    }).join('')+
      state.tasks.slice(-3).reverse().map(x=>btn('detail-'+x.id,safe(taskTitle(x)),'clip')).join('')
    return
  }
  if(cube)signal()
  if(!home)return
  if(tab==='setup'){if(!$('.setup section'))secondary();return}
  $('#cards').innerHTML=roles.map(card).join('')
  decisions();tasks();events()
}
function show(heading,body,submit,action=''){
  if(modal.contains($('output')))document.body.append($('output'))
  modal.innerHTML=`<div class="row"><h2>${heading}</h2>${btn('close','×')}</div><form>${body}${submit?'<button class="primary">'+submit+'</button>':''}</form>`
  modal.querySelector('form').dataset.action=action
  modal.showModal()
  modal.scrollTop=0
}
const options=items=>items.map(k=>`<option value="${k}">${k==='scout'?'Scout API':label[k]||name(k)}</option>`).join('')
const field=(key,text,type='text')=>`<label>${text}<input name="${key}" type="${type}" required></label>`
const send=t('提交','Submit')
let promptText,address
function create(kind='tasks'){
  const body={
    tasks:`<label>${t('执行目标','Target')}<select name="role">
      <option value="executor">Executor · Codex</option><option value="scout">Scout · Grok API</option><option value="grok-bot">Scout · Grok Bot</option>
    </select></label>
    <label hidden>${t('执行级别','Tier')}<select name="tier" disabled>
      <option value="t1">${t('T1 只读直跑','T1 Read-only run')}</option>
      <option value="t2">${t('T2 拟稿待确认','T2 Draft for confirmation')}</option>
    </select></label>
    <label>${t('工作目录（可选，仅 Codex 运行时使用）','Workspace (optional, for Codex runs)')}<input name="workspace" placeholder="${t('默认使用服务工作目录','Defaults to the server working directory')}"></label>
    <label><span class="row">${t('任务简报','Brief')}<span class="end" id="bytes" aria-live="polite"></span></span>
    <textarea required name="brief" aria-describedby="bytes" placeholder="${t('任务范围与验收条件','Scope and acceptance criteria')}"></textarea></label>
    <label class="run"><input type="checkbox" name="run">${t("立即在后台调用执行器运行","Run in background now")}</label>`,
    scout:`<label>${t('情报卡','Intel card')} JSON<textarea required name="card">${JSON.stringify({kind:'rt',summary:'',observed_at:new Date().toISOString(),expires_at:new Date(Date.now()+43200000).toISOString(),sources:[{url:'https://',date:new Date().toISOString().slice(0,10)}]},null,2)}</textarea></label>`,
    gates:`<select name="gate">${options(state.gate_types)}</select>${field('event_id',t('事件编号','Event ID'))}<textarea required name="reason" placeholder="${t('审查原因','Reason')}"></textarea>`,
    decisions:field('title',t('待决策事项','Decision title'))
  }
  show(newTask,'<nav>'+Object.keys(kinds).map(k=>btn('create-'+k,kinds[k],kind===k?'on':'')).join('')+'</nav><p class="hint">'+hints[kind]+'</p>'+body[kind],send,kind)
  if(kind!=='tasks')return
  const form=modal.querySelector('form')
  const {role,tier,workspace,brief}=form.elements
  if(['executor','scout'].includes(focus))role.value=focus
  role.onchange=()=>{
    tier.parentElement.hidden=tier.disabled=role.value!=='grok-bot'
    workspace.parentElement.hidden=workspace.disabled=role.value!=='executor'
  }
  role.onchange()
  brief.oninput=()=>{
    const bytes=new TextEncoder().encode(brief.value).length
    const over=bytes>6144
    $('#bytes').textContent=`${bytes} / 6144 B`
    $('#bytes').classList.toggle('over',over)
    brief.setCustomValidity(over?t('简报超过 6144 字节','Brief exceeds 6144 bytes'):'')
    form.querySelector('.primary').disabled=over
  }
  brief.oninput()
}
function detail(id){
  const x=state.tasks.find(x=>x.id===id)
  const actions={awaiting_confirm:['complete','rework','cancel'],dispatched:['complete','rework','cancel'],rework:['complete','cancel'],completed:['verify','rework','cancel']}[x.status]||[]
  show(t('任务与回执','Task & receipt'),`${roleTag(x.role)}${x.exec==='grok-bot'?' · Grok Bot '+safe(x.tier?.toUpperCase()):''} · ${taskBadge(x)||label[x.status]}<pre>${safe(x.contract)}</pre>
  ${state.links.filter(l=>l.task_id===id).map(l=>`<p>${stamp(l.at)}　${route(l)}　${safe(l['label_'+lang])}</p>`).join('')}
  <pre>${safe(x.receipt)}</pre>${actions.length?`<textarea name="receipt" placeholder="${t('回执或返工说明','Receipt or notes')}"></textarea><input name="log_file" placeholder="${t('验收需要本地证据文件路径，留空沿用已有路径','Local evidence file required to verify. Blank keeps existing path.')}">${actions.map(k=>`<button name="action" value="${k}">${label[k]}</button>`).join('')}`:''}`,null,'tasks/'+id+'/action')
}
function calibrate(role){
  show(cal,`<select name="core">${options(roles)}</select><p>${t('留空保留原值','Blank preserves current values')}</p>
    ${['5h_pct','weekly_pct','reset_hours'].map((k,i)=>`<label>${['5h %',t('周 %','Week %'),t('重置小时','Reset hours')][i]}<input name="${k}" type="number" min="0" max="${i===2?8760:100}" step="any"></label>`).join('')}
    <select name="fused"><option value="">${t('保留熔断状态','Keep fuse')}</option><option value="1">${label.fused}</option><option value="0">${t('解除','Clear fuse')}</option></select>
    ${btn('clear',t('恢复自动探测','Restore automatic readings'))}`,send,'calibrate')
  const core=modal.querySelector('select')
  const short=modal.querySelector('[name="5h_pct"]').parentElement
  const weekly=modal.querySelector('[name="weekly_pct"]').parentElement
  core.onchange=()=>{
    if(core.value==='scout')short.remove()
    else weekly.before(short)
  }
  core.value=role||focus||'hub';core.onchange()
}
async function post(path,data){
  if(demo)throw Error(t('演示只读，请切换实盘','Demo is read-only. Switch to live.'))
  const result=await request(path,data)
  modal.close()
  await refresh()
  if(result.cache_hit)toast(t('已命中缓存，请查看情报卡','Cache hit. See Intel.'))
  if(result.prompt){
    promptText=result.prompt
    show('B+',`<pre>${safe(promptText)}</pre>`+copyBtn('prompt'))
  }
}
modal.onsubmit=async e=>{
  e.preventDefault()
  const form=e.target,path=form.dataset.action
  if(!path||form.dataset.busy)return
  form.dataset.busy='1'
  try{
    const data=Object.fromEntries(new FormData(form,e.submitter))
    if(path==='calibrate'){
      for(const k of Object.keys(data)){
        if(data[k]==='')delete data[k]
        else if(k!=='core')data[k]=k==='fused'?data[k]==='1':Number(data[k])
      }
      if(Object.keys(data).length===1)return
    }
    if(path.endsWith('/action')){
      if(!data.receipt)delete data.receipt
      if(!data.log_file.trim())delete data.log_file
    }
    if(path==='tasks'){
      data.run=data.run==='on'
      if(!data.run||!data.workspace?.trim())delete data.workspace
    }
    if(path==='scout')data.card=JSON.parse(data.card)
    await post(path,data)
  }catch(err){toast(err.message)}
  finally{delete form.dataset.busy}
}
async function act(key){
  const [k,v]=key.split('-')
  if(k==='tab'){tab=v;layout();update()}
  if(k==='role'){select(v==='all'?null:v);if(v!=='all')cube?.trigger(v)}
  if(k==='status'){status=v;tasks()}
  if(k==='detail')detail(v)
  if(k==='create')create(v)
  if(k==='new')create()
  if(k==='gate')create('gates')
  if(['approve','defer','reject'].includes(k))await post('decisions',{id:v,action:k})
  if(k==='poll')await post('polling',{enabled:!state.polling})
  if(k==='clear')await post('calibrate',{core:modal.querySelector('select').value,'5h_pct':null,weekly_pct:null,reset_hours:null,fused:null})
  if(k==='ready')await post('calibrate',{core:v,reset_now:true})
  if(k==='cal')calibrate(v)
  if(k==='close')modal.close()
  if(k==='lang'){localStorage.lang=lang==='en'?'zh':'en';location.reload()}
  if(k==='demo'){localStorage.demo=demo?'0':'1';location.reload()}
  if(k==='refresh'){await refresh(true)}
  if(k==='theme')localStorage.theme=document.body.classList.toggle('light')?'light':'dark'
  if(k==='pulse'||k==='intel'){intel=k==='intel';events()}
  if(k==='lan'){
    const urls=await request('addresses')
    address=urls.map(x=>x+'/cube').join('\n')
    show('iPad / '+local,`<pre>${safe(address)}</pre>`+copyBtn('address')+`<p>${t('默认仅本机。仅在可信局域网内以以下命令重启，服务无身份验证，允许写入。','Loopback by default. Restart only on a trusted LAN. Writes are unauthenticated.')}</p><pre>python -m cube serve --host 0.0.0.0</pre>`)
  }
  if(k==='copy'){
    await navigator.clipboard.writeText({setup:setupPrompt,template,address,prompt:promptText}[v])
    toast(t('已复制','Copied'))
  }
  if(k==='help')guide()
  if(k==='widget')window.open('/widget','_blank','width=420,height=420')
  if(k==='command'){
    const commands={cal,lan:local+' iPad',widget:t('悬浮小窗','Widget'),poll:t('自动轮询','Polling')+' · '+(state.polling?'ON':'OFF'),refresh:t('刷新','Refresh'),help}
    show(t('命令面板','Commands'),'<input id="find" autofocus placeholder="⌕">'+Object.entries(commands).map(([key,val])=>btn(key,val,'cmd')).join(''))
  }
  if(!cube)return
  if(k==='wave')cube.play(wave)
  if(k==='reset'){cube.reset();select(null)}
  if(k==='pause')$('[data-act=pause]').textContent=(cube.paused=!cube.paused)?t('继续','Resume'):t('暂停','Pause')
}
document.onclick=e=>{
  const b=e.target.closest('[data-act]')
  if(!b)return
  if(b.classList.contains('cmd'))modal.close()
  act(b.dataset.act).catch(err=>toast(err.message))
}
document.oninput=e=>{
  if(e.target.id==='find')document.querySelectorAll('.cmd').forEach(b=>b.hidden=!b.textContent.toLowerCase().includes(e.target.value.toLowerCase()))

}
document.onkeydown=e=>{
  if(!state||modal.open||e.target.matches('input,textarea,select'))return
  if((e.metaKey||e.ctrlKey)&&e.key.toLowerCase()==='k'){e.preventDefault();act('command')}
  else if(e.key==='?')act('help')
  else if(e.key==='n')act('new')
  else if(e.key==='/'&&home){e.preventDefault();if(tab!=='index')act('tab-index');$('.search input').focus()}
}
function signal(){
  const el=$('#signal'),l=cube.link||state.links.at(-1)
  const text=l&&(l['label_'+lang]||l.label||l.kind)
  el.innerHTML=l?route(l)+(text?' · '+safe(text):''):t('等待协同','Awaiting links')
  el.title=el.textContent
}
refresh()
setInterval(()=>{if(!document.hidden)refresh()},2500)
