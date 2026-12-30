import {useEffect, useRef, useState} from 'react'
import documentText from '../../../shared/line-explorer.html?raw'

export type LineParameters={r:number;x:number;z0:number;length:number}
export type LineTrial=LineParameters&{message_id:string}
export function lineLabel(p:LineParameters) {
  const length=({0:'0',.25:'λ/4',.5:'λ/2',.75:'3λ/4',1:'λ'} as Record<number,string>)[p.length]||p.length+' λ'
  return '线长 '+length+' · 负载 '+p.r+(p.x?(p.x>0?' + j':' − j')+Math.abs(p.x):'')+' Ω'
}

export function LineExplorer({id,initial,change}:{id:string;initial:LineParameters;change:(p:LineTrial)=>void}){
  const frame=useRef<HTMLIFrameElement>(null)
  const onChange=useRef(change)
  onChange.current=change
  const [height,setHeight]=useState(404)
  useEffect(()=>{
    function receive(event:MessageEvent){
      if(!event.source||event.source!==frame.current?.contentWindow)return
      const {type,state,height}=event.data||{}
      if(type==='line-size'&&Number.isFinite(height))setHeight(Math.max(220,Math.min(830,height+2)))
      if(type==='line-change'&&state&&[state.r,state.x,state.z0,state.length].every(Number.isFinite)){
        onChange.current({message_id:id,r:state.r,x:state.x,z0:state.z0,length:state.length})
      }
    }
    window.addEventListener('message',receive)
    return ()=>window.removeEventListener('message',receive)
  },[id])
  return <iframe title="无损传输线交互圆图" className="line-explorer" style={{height}} sandbox="allow-scripts"
    srcDoc={documentText} ref={frame} onLoad={()=>frame.current?.contentWindow?.postMessage({type:'line-init',state:initial},'*')}/>
}
