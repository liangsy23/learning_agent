import {MathFormula} from './RichContent';
import './InkMath.css';

export type InkStep = {heading?:string; label:string; working?:string; formula:string; emphasis?:boolean};

export function InkEquation({text}:{text:string}){
  // Treat the transcription as plain text. Only typeset the notation we can check.
  const equation=text.trim().replace(/^(?:解方程[：:]?|解[：:]|原[式题][：:]|∴|⇒)\s*/,'')
    .replace(/^\$(.*)\$$/,'$1').replace(/[－−]/g,'-').replace(/＋/g,'+').replace(/＝/g,'=')
    .replace(/[（）]/g,c=>c==='（'?'(':')').replace(/\+\/-|\\pm/g,'±').replace(/\\times/g,'×').replace(/\\cdot/g,'·');
  if(!/^[\dA-Za-z \t.()+±=·×*/÷-]+$/.test(equation)||/\d\s+\d/.test(equation))return <span>{text}</span>;
  const tex=equation.replace(/±/g,'\\pm ').replace(/[×*]/g,'\\times ').replace(/·/g,'\\cdot ')
    .replace(/(\d+)\s*[/÷]\s*(\d+)/g,'\\frac{$1}{$2}').replace(/÷/g,'\\div ');
  return <MathFormula tex={tex} display/>;
}

export function InkSteps({steps}:{steps:InkStep[]}){
  return <ol className="ink-steps" aria-label="解题步骤">
    {steps.map(({heading,label,working,formula,emphasis},index)=>
      <li className={emphasis?'ink-key':undefined} key={index}>
        <strong>{heading||label}</strong>
        {heading&&<span className="ink-reason">{label}</span>}
        {working&&<MathFormula tex={working} display/>}
        <MathFormula tex={emphasis?'\\boldsymbol{'+formula+'}':formula} display/>
      </li>
    )}
  </ol>;
}

type Explanation={title:string;hint:string;explanation:string;steps?:InkStep[]};

export function InkExplanation({issue,original,number}:{
  issue:Explanation;original:string;number:number;
}){
  return <section className="ink-explain">
    <h3><span className="ir-number">{number}</span>{issue.title}</h3>
    <div className="ink-written"><span>原稿</span><InkEquation text={original}/></div>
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
