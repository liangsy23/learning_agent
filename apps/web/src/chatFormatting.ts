export function chatClock(milliseconds:number){
  const total = Math.max(0,Math.floor(milliseconds/1000));
  const pad = (value:number) => String(value).padStart(2,'0');
  const hours = Math.floor(total/3600);
  return (hours ? hours+':' : '') + pad(Math.floor(total/60)%60)+':'+pad(total%60);
}

// Plain text only. Keep the match in view even when it falls far into a reply.
export function searchExcerpt(raw:string,query:string){
  const plain = raw.replace(/\$\$[\s\S]*?\$\$|\\\[[\s\S]*?\\\]|\$[^$\n]+\$/g,math=>
      math.toLowerCase().includes(query.toLowerCase())?math:'〔公式〕')
    .replace(/!?\[([^\]]+)\]\([^)]*\)/g,'$1')
    .replace(/\*\*|__|`+|~~/g,'').replace(/^\s*(?:#{1,6}|[-*>])\s+/gm,'')
    .replace(/\s+/g,' ').trim();
  const match = plain.toLowerCase().indexOf(query.toLowerCase());
  const start = Math.max(0, match-24);
  const end = Math.min(plain.length, start+Math.max(96,query.length+48));
  return (start?'…':'')+plain.slice(start,end)+(end<plain.length?'…':'');
}
