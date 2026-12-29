import type {ReaderSelection} from './CoursePdf';
import type {StudySource} from './StudyWorkspace';
import {workspaceApi,WorkspaceError} from './StudyControls';

export type MaterialTarget={kind:'material';id:string;page:number;revision:string};
export type WorkspaceRef={
  workspace_ref:string;view_id:string;focus_epoch:number;target:MaterialTarget;
  selection?:ReaderSelection;title:string;
};
export type WorkspaceAction={
  run_id:string;action_id:string;view_id:string;expected_focus_epoch:number;workspace_ref?:string;explicit?:boolean;
  target:MaterialTarget|{kind:'note'|'recording'|'html';id:string;name?:string;size?:number;revision?:never;page?:never;segment?:number;start_ms?:number};op:string;
};
export type Revision={revision:string}|{legacy:true}|{error:string};
export type ReaderContext={
  view_id:string;focus_epoch:number;selection?:ReaderSelection;revision:Promise<Revision>;
};

// Pin the version at read time. A permission failure must never be interpreted
// as an old server, and an interrupted lookup must not silently rebase a quote.
export async function readRevision(id:string):Promise<Revision>{
  try{
    const data=await workspaceApi('materials/'+encodeURIComponent(id)+'/revision');
    if(data?.revision)return {revision:data.revision};
  }catch(err){
    if(err instanceof WorkspaceError&&err.status===404&&err.message==='Not Found')return {legacy:true};
    if(err instanceof WorkspaceError)return {error:err.message};
  }
  return {error:'未能确认资料版本，请联网重新打开资料后再提问。草稿已保留。'};
}
export async function freezeReader(source:StudySource,input:ReaderContext){
  const version=await input.revision;
  if('error' in version)throw Error(version.error);
  if('legacy' in version){
    if(input.selection?.kind==='region')throw Error('当前服务还不能读取原页区域，请在圈选伴读中发送预览图。');
    return null;
  }
  const {view_id,focus_epoch,selection}=input;
  const target={kind:'material',id:source.asset_id,page:source.page||1,revision:version.revision};
  const snapshot:WorkspaceRef=await workspaceApi('context-snapshots',{view_id,focus_epoch,target,selection});
  if(!snapshot.workspace_ref||snapshot.target?.id!==target.id||snapshot.target.page!==target.page||
    snapshot.target.revision!==target.revision)throw Error('引用与原页不一致。请重新选择。');
  return snapshot.workspace_ref;
}
export async function resolveReader(ref:string,source:StudySource):Promise<WorkspaceRef>{
  const value:WorkspaceRef=await workspaceApi('context-snapshots/'+encodeURIComponent(ref));
  if(value.workspace_ref!==ref||value.target?.kind!=='material'||value.target.id!==source.asset_id||
    value.target.page!==(source.page||1))throw Error('原页与这条引用不匹配，请重新打开资料。');
  return value;
}
