import {useState,type ReactNode} from 'react';
import {MathFormula} from './RichContent';
import './InkMath.css';

export type InkStep = {heading?:string; label:string; working?:string; formula?:string; emphasis?:boolean};

const examples={
  高数:[
    ['求导','x^2*sin(x)',"y'=2*x*cos(x)"],
    ['极限','x->0, sin(x)/x','0'],
    ['不定积分','2*x','x^2'],
    ['定积分','0,1,x^2','1/2'],
  ],
  线代:[
    ['行列式','[1,2;3,4]','2'],
    ['矩阵乘法','[1,2;3,4]*[2,0;1,2]','[2,4;6,8]'],
    ['逆矩阵','[1,2;3,4]','[4,-2;-3,1]'],
    ['秩','[1,2;2,4]','2'],
    ['方程组','[2,1,5;1,-1,1]','[1,2]'],
    ['行最简形','[1,2;2,4]','[1,2;0,0]'],
    ['特征值','[2,1;1,2]','[1,3]'],
  ],
};

export function inkTopic(text:string){
  const prefix=text.trimStart().match(/^([^：:\s]+)\s*[：:]/)?.[1];
  return Object.values(examples).some(group=>group.some(([name])=>name===prefix))?prefix:undefined;
}

export function InkExamples({busy,transcript,fill}:{
  busy:boolean;transcript:string;fill:(value:string)=>void;
}){
  const [open,toggle]=useState(false);
  const [subject,choose]=useState<keyof typeof examples>('高数');
  const [index,select]=useState(0);
  const [topic,problem,answer]=examples[subject][index];
  const sample=topic+'：'+problem+'\n'+answer;
  const detected=inkTopic(transcript);
  return <div className="ir-guide">
    <div className="ir-action">
      <small>{detected?'首行题型 · '+detected:'数学题可在首行注明题型。'}</small>
      <button type="button" aria-expanded={open} aria-controls="ir-samples" onClick={()=>toggle(!open)}>大学数学示例</button>
    </div>
    <div id="ir-samples" hidden={!open}>
      <div className="ir-subject" role="group" aria-label="学科">
        {(['高数','线代'] as const).map(name=><button key={name} aria-pressed={subject===name}
          onClick={()=>{choose(name);select(0)}}>{name}</button>)}
      </div>
      <div className="ir-topics" role="group" aria-label="题型">
        {examples[subject].map(([name],i)=><button key={name} aria-pressed={index===i} onClick={()=>select(i)}>{name}</button>)}
      </div>
      <small>{subject==='高数'?'用 * 表示乘法，^ 表示乘方。定积分按下限、上限、表达式填写。':
        '矩阵用逗号分列、分号换行。方程组填写增广矩阵。'}</small>
      <pre>{sample}</pre>
      <div className="ir-action">
        <small>{transcript?'已有转录，清空后可填入。':'示例含待核对的作答，填入后可修改。'}</small>
        <button type="button" disabled={busy||!!transcript} onClick={()=>{fill(sample);toggle(false)}}>填入示例</button>
      </div>
    </div>
  </div>;
}

export function InkEquation({text,tex}:{text:string;tex?:string}){
  if(tex?.trim())return <MathFormula tex={tex} display/>;
  // Treat the transcription as plain text. Only typeset the notation we can check.
  const equation=text.trim().replace(/^(?:解方程[：:]?|解[：:]|原[式题][：:]|∴|⇒)\s*/,'')
    .replace(/^\$(.*)\$$/,'$1').replace(/[－−]/g,'-').replace(/＋/g,'+').replace(/＝/g,'=')
    .replace(/[（）]/g,c=>c==='（'?'(':')').replace(/\+\/-|\\pm/g,'±').replace(/\\times/g,'×').replace(/\\cdot/g,'·');
  if(!/^[\dA-Za-z \t.()+±=·×*/÷-]+$/.test(equation)||/\d\s+\d/.test(equation))return <span>{text}</span>;
  const fallback=equation.replace(/±/g,'\\pm ').replace(/[×*]/g,'\\times ').replace(/·/g,'\\cdot ')
    .replace(/(\d+)\s*[/÷]\s*(\d+)/g,'\\frac{$1}{$2}').replace(/÷/g,'\\div ');
  return <MathFormula tex={fallback} display/>;
}

export function InkSteps({steps,references}:{steps:InkStep[];references?:(index:number)=>ReactNode}){
  return <ol className="ink-steps" aria-label="解题步骤">
    {steps.map(({heading,label,working,formula,emphasis},index)=>
      <li className={emphasis?'ink-key':undefined} key={index}>
        <strong>{heading||label}</strong>
        {heading&&<span className="ink-reason">{label}</span>}
        {working&&<MathFormula tex={working} display/>}
        {formula&&<MathFormula tex={emphasis?'\\boldsymbol{'+formula+'}':formula} display/>}
        {references?.(index)}
      </li>
    )}
  </ol>;
}

type Explanation={title:string;hint:string;explanation:string;steps?:InkStep[]};

export function InkExplanation({issue,original,tex,number,label='原稿'}:{
  issue:Explanation;original:string;tex?:string;number:number;label?:string;
}){
  return <section className="ink-explain">
    <h3><span className="ir-number">{number}</span>{issue.title}</h3>
    <div className="ink-written"><span>{label}</span><InkEquation text={original} tex={tex}/></div>
    <p>{issue.hint}</p>
    <details onToggle={e=>{
      // When revealed, keep the heading and the derivation together on small screens.
      if(e.currentTarget.open)e.currentTarget.parentElement?.scrollIntoView({block:'nearest'});
    }}>
      <summary>详细讲解</summary>
      {issue.steps?.length?<InkSteps steps={issue.steps}/>:<p>{issue.explanation}</p>}
    </details>
  </section>;
}
