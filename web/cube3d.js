import {roles,color as neon} from './i18n.js'
const add=(a,b)=>a.map((v,i)=>v+b[i])
const mul=(a,k)=>a.map(v=>v*k)
const mix=(a,b,k)=>add(mul(a,1-k),mul(b,k))
const {sin,cos,PI}=Math
function rotate(p,i,j,a){
  const q=p.slice(),c=cos(a),s=sin(a)
  q[i]=c*p[i]-s*p[j];q[j]=s*p[i]+c*p[j]
  return q
}
const spin=(p,axis,a)=>rotate(p,(axis+1)%3,(axis+2)%3,a)
// Clifford torus in C². The common phase traces a Hopf circle.
// Opposite bundles span orthogonal complex lines, spaced at quarter turns.
const samples=56
const fibers=roles.map((role,i)=>Array.from({length:8},(_,j)=>{
  const delta=i*PI/2+(j-3.5)*.075
  return Array.from({length:samples},(_,n)=>{
    const u=n*2*PI/samples
    return mul([cos(u),sin(u),cos(u+delta),sin(u+delta)],Math.SQRT1_2)
  })
}))
function along(curve,u){
  const n=((u%1+1)%1)*samples,i=Math.floor(n)
  return mix(curve[i],curve[(i+1)%samples],n-i)
}

const ink={hub:'#0074ba',executor:'#008568',advisor:'#b86700',scout:'#d42660'}
export function createCube(canvas,onSignal=()=>{}){
  const ctx=canvas.getContext('2d')
  let queue=[],started=0,t=0,last,frameId,w,h,scale,color,light,origin
  let tilt=[0,0],aim=[0,0],yaw=0,pitch=0,zoom=1,drag
  const lift={},spots={}
  function next(){
    started=t
    api.link=queue[0]
    onSignal()
  }
  const api={
    paused:false,
    reset(){yaw=pitch=0;zoom=1;tilt=aim=[0,0]},
    trigger(role){
      api.play([{from_core:role,to_core:role==='hub'?'executor':'hub',label_zh:'协同',label_en:'Link'}])
    },
    play(links){queue=links.slice(-10);next()},
    stop(){cancelAnimationFrame(frameId)}
  }
  canvas.onpointerdown=e=>{canvas.setPointerCapture(e.pointerId);drag=[e.clientX,e.clientY]}
  canvas.onpointermove=e=>{
    aim=[e.offsetX/w*2-1,e.offsetY/h*2-1]
    if(!drag)return
    yaw+=(e.clientX-drag[0])*.009;pitch+=(e.clientY-drag[1])*.009
    drag=[e.clientX,e.clientY]
  }
  canvas.onpointerup=canvas.onpointercancel=()=>drag=null
  canvas.onpointerleave=()=>aim=[0,0]
  canvas.onwheel=e=>{e.preventDefault();zoom=Math.min(2,Math.max(.55,zoom*Math.exp(-e.deltaY*.001)))}
  function path(points,stroke,width=1,fill){
    ctx.beginPath()
    points.forEach(([x,y],i)=>i?ctx.lineTo(x,y):ctx.moveTo(x,y))
    if(points.length>2)ctx.closePath()
    if(fill){ctx.fillStyle=fill;ctx.fill()}
    if(stroke){ctx.strokeStyle=stroke;ctx.lineWidth=width;ctx.stroke()}
  }
  function spark([x,y],r,c,ring=false){
    ctx.beginPath();ctx.arc(x,y,r,0,2*PI)
    if(ring){ctx.strokeStyle=c;ctx.lineWidth=1.2;ctx.stroke()}
    else{ctx.fillStyle=c;ctx.fill()}
  }
  function glow([x,y],r,c){
    const g=ctx.createRadialGradient(x,y,0,x,y,r)
    g.addColorStop(0,c+'aa');g.addColorStop(1,c+'00')
    ctx.fillStyle=g;ctx.fillRect(x-r,y-r,2*r,2*r)
  }
  const project=([x,y,z])=>{
    const f=scale*8/(8-z)
    return [origin[0]+x*f,origin[1]+y*f,z]
  }
  let view
  let transferStart,offsets={}
  function manifold(age){
    const a=t*.42
    const curves=fibers.map(bundle=>bundle.map(line=>line.map(p=>{
      const q=rotate(rotate(rotate(p,0,3,a),1,2,-a*.68),2,3,a*.51)
      return project(view(mul(q.slice(0,3),1/(2.35-q[3]))))
    })))
    const layers=[],routes={}
    // Hold the same phase interval throughout a burst, even as the camera turns.
    if(transferStart!==started){offsets={};transferStart=started}
    ctx.lineCap='round'
    const weight=Math.max(1,Math.min(h/435,w/700))
    curves.forEach((bundle,i)=>{
      const role=roles[i],active=lift[role],c=color[role]
      const line=bundle[4],phase=t*.085+i*.25+.12
      spots[role]=along(line,phase)
      // The innermost point of each projected fiber feeds the transfer.
      const distance=([x,y])=>Math.hypot(x-origin[0],y-origin[1])
      if(api.link && offsets[role]==null){
        const inner=line.reduce((best,p,j)=>distance(p)<distance(line[best])?j:best,0)/samples
        offsets[role]=((inner-phase)%1+1)%1
      }
      routes[role]=u=>along(line,phase+offsets[role]*u)
      bundle.forEach((curve,j)=>{
        // Smooth closed quadratic spline, sorted in short sections by camera depth.
        for(let k=0;k<samples;k+=4){
          const stroke=new Path2D()
          const start=mix(curve[(k+samples-1)%samples],curve[k],.5)
          stroke.moveTo(start[0],start[1])
          for(let n=k;n<k+4;n++){
            const p=curve[n],end=mix(p,curve[(n+1)%samples],.5)
            stroke.quadraticCurveTo(p[0],p[1],end[0],end[1])
          }
          const z=curve[k+2][2],wave=cos(2*PI*((k+2)/samples-phase)-j*.12)
          layers.push({stroke,z,c,active,alpha:Math.min(1,.48+z*.58+active*.25+wave*.13+(j===4?.13:0))})
        }
      })
    })
    layers.sort((a,b)=>a.z-b.z)
    for(const halo of [true,false])for(const {stroke,c,active,alpha} of layers){
      ctx.strokeStyle=c
      ctx.globalAlpha=alpha*(halo?.055+active*.05:1)
      ctx.lineWidth=weight*(halo?7:1.12+active*.35)
      ctx.stroke(stroke)
    }
    ctx.globalAlpha=1
    if(api.link){
      const {from_core:from,to_core:to}=api.link
      const pulse=u=>{
        const v=2*Math.min(u,1-u),route=routes[u<.5?from:to]
        if(v<.8)return route(v/.8)
        const k=(v-.8)*5
        const tangent=add(route(1),mul(add(route(1),mul(route(.98),-1)),2))
        return mix(mix(route(1),tangent,k),mix(tangent,origin,k),k)
      }
      for(let j=0;j<3;j++){
        const u=(age-j*.14)/1.15
        if(u<0||u>1)continue
        const c=color[u<.5?from:to]
        for(let n=18;n>=0;n--){
          const v=Math.max(0,u-n*.003)
          ctx.globalAlpha=1-n/19
          path([pulse(v),pulse(Math.min(1,v+.003))],c,weight*(5-n*.22))
        }
        glow(pulse(u),16*weight,c);spark(pulse(u),2.5*weight,'#ffffff')
      }
    }
    for(const r of roles){
      glow(spots[r],13*weight,color[r])
      spark(spots[r],4*weight,color[r]);spark(spots[r],2*weight,'#ffffff')
    }
  }
  function frame(now){
    frameId=requestAnimationFrame(frame)
    const dt=api.paused?0:Math.min(.06,(now-(last??now))/1000)
    last=now;t+=dt
    w=canvas.clientWidth;h=canvas.clientHeight
    if(!w||!h)return
    const dpr=Math.min(devicePixelRatio,2)
    if(canvas.width!==Math.round(w*dpr)||canvas.height!==Math.round(h*dpr)){
      canvas.width=Math.round(w*dpr);canvas.height=Math.round(h*dpr)
    }
    ctx.setTransform(dpr,0,0,dpr,0,0);ctx.clearRect(0,0,w,h)
    light=document.body.classList.contains('light')
    color=light?ink:neon
    ctx.globalCompositeOperation=light?'source-over':'lighter'
    ctx.globalAlpha=1
    if(queue.length&&t-started>=1.45){queue.shift();next()}
    for(const r of roles){
      const active=[api.focus,api.link?.from_core,api.link?.to_core].includes(r)
      lift[r]=(lift[r]||0)+(Number(active)-(lift[r]||0))*(1-Math.exp(-dt*10))
    }
    tilt=mix(tilt,aim,1-Math.exp(-dt*7))
    const a=yaw+t*.19+tilt[0]*.3,b=pitch+.37+tilt[1]*.18
    view=p=>spin(spin(p,1,a),0,b)
    origin=[w/2,h/2,0]
    scale=zoom*Math.min(Math.max(w*.54,w-192),h)*.97
    manifold(t-started)
  }
  frameId=requestAnimationFrame(frame)
  return api
}
