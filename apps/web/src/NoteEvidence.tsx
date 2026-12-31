import type {EvidenceLink} from './ChatMarkdown'
import type {StudySource} from './StudyWorkspace'
import './NoteEvidence.css'

type Group={name:string;items:{link:EvidenceLink;label:string}[]}

function groupsFor(links:EvidenceLink[],body:string){
 const groups=new Map<string,Group>()
 // Quoted questions can share the same date and page. Use the note's own
 // citation text to distinguish them without loading the conversations.
 const questions=new Map<string,string>()
 for(const match of body.matchAll(/“([^”\n]+)”[^”\n]*?\]\(#alan-([^)]+)\)/g)){
   const text=match[1].trim()
   questions.set(match[2],text.length>36?text.slice(0,36)+'…':text)
 }
 for(const link of links){
   const {source:s,label}=link
   let key='other',name='其他依据',short=label
   if(s.message_id){
     key='questions';name='我的提问'
     const excerpt=questions.get(link.id||'')
     short=label.replace(/\s*·\s*我的提问$/,'')+(excerpt?' · '+excerpt:'')
   }else if(s.recording_id){
     key='recording:'+s.recording_id
     const time=label.match(/^(.*?)\s+(\d{1,2}:\d{2}(?::\d{2})?)$/)
     name='课堂原声'+(time?' · '+time[1]:'')
     short=time?.[2]||label
   }else if(s.note_id){
     key='notes';name='个人笔记'
   }else if(s.book_id){
     key='books';name='作业'
   }else if(s.asset_id){
     key='asset:'+s.asset_id
     name=s.name||label.replace(/\s*·\s*第\s*\d+\s*页$/,'')||'课程资料'
     if(s.page)short='第 '+s.page+' 页'
   }
   if(!groups.has(key))groups.set(key,{name,items:[]})
   groups.get(key)!.items.push({link,label:short})
 }
 return [...groups.values()]
}

function distinct(labels:string[],index:number){
 const label=labels[index]
 if(labels.indexOf(label)===labels.lastIndexOf(label))return label
 return label+'（'+labels.slice(0,index+1).filter(x=>x===label).length+'）'
}

export function NoteEvidence({links,body,open}:{links:EvidenceLink[];body:string;open:(s:StudySource)=>void}){
 const groups=groupsFor(links,body)
 const names=groups.map(g=>g.name)
 return <details className="note-evidence">
   <summary><span className="show-evidence">查看依据</span><span className="hide-evidence">收起依据</span> · {links.length}</summary>
   <div className="evidence-groups">
     {groups.map(({items},i)=>{
       const labels=items.map(x=>x.label)
       return <details key={i} open={groups.length===1||undefined}>
         <summary><span>{distinct(names,i)}</span><small>{items.length} 条</small></summary>
         <div className="evidence-options">
           {items.map(({link},j)=><button key={link.id||j} type="button" title={link.label}
             onClick={()=>open({...link.source,preview:true})}>{distinct(labels,j)}</button>)}
         </div>
       </details>
     })}
   </div>
 </details>
}
