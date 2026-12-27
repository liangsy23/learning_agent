// Full-size originals live in this browser. Never put them in the session, URL or practice API.
export type InkOriginal = {image:string; asset?:string; page?:number};
type Stored = InkOriginal & {user:string; key:string; updated:number};
export type InkEntry = Pick<Stored, 'key'|'updated'|'page'>;

function transaction<T>(mode:IDBTransactionMode, run:(store:IDBObjectStore,done:(result:T)=>void)=>void){
  return new Promise<T>((resolve,reject)=>{
    const opening=indexedDB.open('alan-handwriting',1);
    opening.onupgradeneeded=()=>{
      const store=opening.result.createObjectStore('originals',{keyPath:'key'});
      store.createIndex('byOwner',['user','updated']);
    };
    opening.onerror=()=>reject(opening.error);
    opening.onblocked=()=>reject(Error('请关闭其他标签页后重试。'));
    opening.onsuccess=()=>{
      const db=opening.result;
      try{
        const tx=db.transaction('originals',mode);
        let result:T;
        tx.oncomplete=()=>resolve(result);
        tx.onabort=()=>reject(tx.error||Error('本机存储不可用。'));
        run(tx.objectStore('originals'),value=>{result=value});
      }catch(error){reject(error)}
      finally{db.close()}
    };
  });
}

export function keepOriginal(user:string,key:string,{image,page,asset}:InkOriginal){
  return transaction<void>('readwrite',(store,done)=>{
    store.put({key,user,page,asset,image,updated:Date.now()} satisfies Stored);
    done();
  });
}

export function listOriginals(user:string){
  return transaction<InkEntry[]>('readonly',(store,done)=>{
    const rows:InkEntry[]=[];
    const cursor=store.index('byOwner').openCursor(IDBKeyRange.bound([user,0],[user,Number.MAX_SAFE_INTEGER]),'prev');
    cursor.onsuccess=()=>{
      if(!cursor.result){done(rows);return}
      const {key,page,updated}=cursor.result.value as Stored;
      rows.push({key,page,updated});
      cursor.result.continue();
    };
  });
}

export function readOriginal(user:string,key:string,remove=false){
  return transaction<InkOriginal|undefined>(remove?'readwrite':'readonly',(store,done)=>{
    const req=store.get(key);
    req.onsuccess=()=>{
      const value:Stored|undefined=req.result;
      if(!value||value.user!==user){done(undefined);return}
      if(remove)store.delete(key);
      const {image,page,asset}=value;
      done({image,page,asset});
    };
  });
}

// Decode and redraw in the browser so the API only receives a bounded PNG without EXIF metadata.
export async function prepareOriginal(file:File){
  if(!/^image\/(png|jpeg|webp)$/.test(file.type)||file.size>12*1024*1024){
    throw Error('请选择 12 MB 以内的 PNG、JPEG 或 WebP 图片。');
  }
  const picture=new Image();
  const url=URL.createObjectURL(file);
  try{
    picture.src=url;
    try{await picture.decode()}catch{throw Error('图片无法打开，请重新截图。')}
    const w=picture.naturalWidth,h=picture.naturalHeight;
    if(Math.min(w,h)<12||w*h>48000000)throw Error('图片尺寸不适合识读，请截取一道题。');
    const canvas=document.createElement('canvas');
    for(let scale=Math.min(1,1500/Math.max(w,h));scale*Math.min(w,h)>=12;scale*=.8){
      canvas.width=Math.round(w*scale);canvas.height=Math.round(h*scale);
      const ctx=canvas.getContext('2d')!;
      ctx.fillStyle='white';ctx.fillRect(0,0,canvas.width,canvas.height);
      ctx.drawImage(picture,0,0,canvas.width,canvas.height);
      const image=canvas.toDataURL('image/png');
      if(image.startsWith('data:image/png;base64,')&&image.length<=2500000)return {image};
    }
    throw Error('图片细节过多，请缩小截图范围。');
  }finally{URL.revokeObjectURL(url)}
}
