import type {StudySource} from './StudyWorkspace'
import type {Assistance} from './evidence'

type State = 'pending'|'offered'|'later'|'predict'|'lab'|'transfer'|'done'|'dismissed'
export type Trial = {r:number; x:number; speed:number; delay_us:number; scenario?:string}
export type Value = {real:number;imag:number;swr:number|null;matched:boolean;r:number;residual:number}
export type Impedance = Trial & {xs:number;before:Value;after:Value}
export type Trace = {speed:number;min_us:number;max_us:number;position:number;samples:number[];
  emit?:number; echo?:number; estimate?:number; on_peaks?:boolean}
export type Check = {skill_id:string;label:string;question:string;answer:string;correct:boolean;feedback:string}
export type Offer = {
  opportunity_id:string; message_id:string; conversation_id:string; revision:number; expires:number; state:State;
  title:string; template:'impedance'|'echo'; version:number; fixed:string; focus:string; minutes:number;
  why:string; basis:string; kept:boolean; source?:StudySource
}
export type Experiment = Offer & {
  parameters?:Trial; trial?:Trial; hint?:string; observation?:Impedance|Trace; changes?:number;
  basis_formula?:string; counterexample?:string; prediction?:{results:Check[];assistance:Assistance};
  evaluation?:Check[]; revisits?:number
}
export type Action = 'dismiss'|'later'|'keep'|'forget'|'start'|'predict'|'hint'|'simulate'|'transfer'|'grade'|'revisit'
export type Values = Record<string,boolean|number|string|null>
type Command = {revision:number;kind:Action;values?:Values;assistance?:Assistance;reason?:string}
export type Request = Command & {request_id:string}
export type Send = (action:Action, values?:Values, help?:Assistance, reason?:string)=>Promise<void>

export function requestFor(command:Command, previous?:Request):Request {
  if(previous) {
    const {request_id, ...old} = previous
    if(JSON.stringify(old)===JSON.stringify(command)) return previous
  }
  return {...command, request_id:crypto.randomUUID()}
}
export const display = (n:number|null)=>n===null?'∞':String(Number(n.toFixed(3)))
export const signed = (r:number,x:number)=>display(r)+(x<0?' − j':' + j')+display(Math.abs(x))
export const chartPoint = ({real,imag}:Value)=>[100+80*real,100-80*imag]
export const pickTime = (fraction:number,t:Trace) =>
  Number((t.min_us+Math.min(1,Math.max(0,fraction))*(t.max_us-t.min_us)).toFixed(2))
export const pickPulse = (before:number[],time:number)=>
  before.length===1 && time>before[0] ? [before[0],time] : [time]
export const labPath = 'agent/opportunities'
