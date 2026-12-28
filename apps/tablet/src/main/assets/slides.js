/* Offline PowerPoint reader. ZIP inflate: bounded subset of fflate 0.8.2, MIT, see slides-LICENSE.txt. */
(function(){
'use strict';
var rawDeflate=(()=>{var Y=Object.defineProperty;var yr=Object.getOwnPropertyDescriptor;var wr=Object.getOwnPropertyNames;var mr=Object.prototype.hasOwnProperty;var xr=(r,n)=>{for(var t in n)Y(r,t,{get:n[t],enumerable:!0})},zr=(r,n,t,a)=>{if(n&&typeof n=="object"||typeof n=="function")for(let e of wr(n))!mr.call(r,e)&&e!==t&&Y(r,e,{get:()=>n[e],enumerable:!(a=yr(n,e))||a.enumerable});return r};var Ar=r=>zr(Y({},"__esModule",{value:!0}),r);var qr={};xr(qr,{inflateSync:()=>ur});var u=Uint8Array,S=Uint16Array,Mr=Int32Array,er=new u([0,0,0,0,0,0,0,0,1,1,1,1,2,2,2,2,3,3,3,3,4,4,4,4,5,5,5,5,0,0,0,0]),ir=new u([0,0,0,0,1,1,2,2,3,3,4,4,5,5,6,6,7,7,8,8,9,9,10,10,11,11,12,12,13,13,0,0]),Sr=new u([16,17,18,0,8,7,9,6,10,5,11,4,12,3,13,2,14,1,15]),ar=function(r,n){for(var t=new S(31),a=0;a<31;++a)t[a]=n+=1<<r[a-1];for(var e=new Mr(t[30]),a=1;a<30;++a)for(var c=t[a];c<t[a+1];++c)e[c]=c-t[a]<<5|a;return{b:t,r:e}},or=ar(er,2),sr=or.b,Ur=or.r;sr[28]=258,Ur[258]=28;var fr=ar(ir,0),Fr=fr.b,Pr=fr.r,K=new S(32768);for(o=0;o<32768;++o)g=(o&43690)>>1|(o&21845)<<1,g=(g&52428)>>2|(g&13107)<<2,g=(g&61680)>>4|(g&3855)<<4,K[o]=((g&65280)>>8|(g&255)<<8)>>1;var g,o,I=(function(r,n,t){for(var a=r.length,e=0,c=new S(n);e<a;++e)r[e]&&++c[r[e]-1];var y=new S(n);for(e=1;e<n;++e)y[e]=y[e-1]+c[e-1]<<1;var p;if(t){p=new S(1<<n);var z=15-n;for(e=0;e<a;++e)if(r[e])for(var U=e<<4|r[e],w=n-r[e],i=y[r[e]-1]++<<w,s=i|(1<<w)-1;i<=s;++i)p[K[i]>>z]=U}else for(p=new S(a),e=0;e<a;++e)r[e]&&(p[e]=K[y[r[e]-1]++]>>15-r[e]);return p}),Z=new u(288);for(o=0;o<144;++o)Z[o]=8;var o;for(o=144;o<256;++o)Z[o]=9;var o;for(o=256;o<280;++o)Z[o]=7;var o;for(o=280;o<288;++o)Z[o]=8;var o,hr=new u(32);for(o=0;o<32;++o)hr[o]=5;var o;var Dr=I(Z,9,1);var Tr=I(hr,5,1),j=function(r){for(var n=r[0],t=1;t<r.length;++t)r[t]>n&&(n=r[t]);return n},l=function(r,n,t){var a=n/8|0;return(r[a]|r[a+1]<<8)>>(n&7)&t},J=function(r,n){var t=n/8|0;return(r[t]|r[t+1]<<8|r[t+2]<<16)>>(n&7)},Cr=function(r){return(r+7)/8|0},Ir=function(r,n,t){return(n==null||n<0)&&(n=0),(t==null||t>r.length)&&(t=r.length),new u(r.subarray(n,t))};var Zr=["unexpected EOF","invalid block type","invalid length/literal","invalid distance","stream finished","no stream handler",,"no callback","invalid UTF-8 data","extra field too long","date not in range 1980-2099","filename too long","stream finishing","invalid zip data"],h=function(r,n,t){var a=new Error(n||Zr[r]);if(a.code=r,Error.captureStackTrace&&Error.captureStackTrace(a,h),!t)throw a;return a},Br=function(r,n,t,a){var e=r.length,c=a?a.length:0;if(!e||n.f&&!n.l)return t||new u(0);var y=!t,p=y||n.i!=2,z=n.i;y&&(t=new u(e*3));var U=function(rr){var nr=t.length;if(rr>nr){var tr=new u(Math.max(nr*2,rr));tr.set(t),t=tr}},w=n.f||0,i=n.p||0,s=n.b||0,x=n.l,B=n.d,F=n.m,D=n.n,G=e*8;do{if(!x){w=l(r,i,1);var O=l(r,i+1,3);if(i+=3,O)if(O==1)x=Dr,B=Tr,F=9,D=5;else if(O==2){var P=l(r,i,31)+257,Q=l(r,i+10,15)+4,V=P+l(r,i+5,31)+1;i+=14;for(var T=new u(V),$=new u(19),f=0;f<Q;++f)$[Sr[f]]=l(r,i+f*3,7);i+=Q*3;for(var X=j($),lr=(1<<X)-1,vr=I($,X,1),f=0;f<V;){var H=vr[l(r,i,lr)];H&15||h(2),i+=H&15;var v=H>>4;if(v<16)T[f++]=v;else{var A=0,E=0;for(v==16?(E=3+l(r,i,3),i+=2,A=T[f-1]):v==17?(E=3+l(r,i,7),i+=3):v==18&&(E=11+l(r,i,127),i+=7);E--;)T[f++]=A}}var d=T.subarray(0,P),m=T.subarray(P);F=j(d),D=j(m),x=I(d,F,1),B=I(m,D,1)}else h(1);else{var v=Cr(i)+4,q=r[v-4]|r[v-3]<<8,L=v+q;if(L>e){z&&h(0);break}p&&U(s+q),t.set(r.subarray(v,L),s),n.b=s+=q,n.p=i=L*8,n.f=w;continue}if(i>G){z&&h(0);break}}p&&U(s+131072);for(var cr=(1<<F)-1,pr=(1<<D)-1,N=i;;N=i){var A=x[J(r,i)&cr],M=A>>4;if(i+=A&15,i>G){z&&h(0);break}if(A||h(2),M<256)s>=t.length&&h(2),t[s++]=M;else if(M==256){N=i,x=null;break}else{var b=M-254;if(M>264){var f=M-257,C=er[f];b=l(r,i,(1<<C)-1)+sr[f],i+=C}var R=B[J(r,i)&pr],k=R>>4;R||h(3),i+=R&15;var m=Fr[k];if(k>3){var C=ir[k];m+=J(r,i)&(1<<C)-1,i+=C}if(i>G){z&&h(0);break}p&&U(s+131072);var W=s+b;if(W>t.length&&h(2),s<m){var _=c-m,gr=Math.min(m,W);for(_+s<0&&h(3);s<gr;++s)t[s]=a[_+s]}for(;s<W;++s)t[s]=t[s-m]}}n.l=x,n.p=N,n.b=s,n.f=w,x&&(w=1,n.m=F,n.d=B,n.n=D)}while(!w);return s!=t.length&&y?Ir(t,0,s):t.subarray(0,s)};var Er=new u(0);function ur(r,n){return Br(r,{i:2},n&&n.out,n&&n.dictionary)}var Gr=typeof TextDecoder<"u"&&new TextDecoder,Or=0;try{Gr.decode(Er,{stream:!0}),Or=1}catch(r){}return Ar(qr);})();
const MB = 1024 * 1024;
const clip = (v, min, max) => Math.max(min, Math.min(max, v));
const utf8 = new TextDecoder("utf-8"), utf16 = new TextDecoder("utf-16le");
function check(test, message = "无法解析此课件，请另存为 PDF 后导入。") {
  if (!test) throw new Error(message);
}
function bytes(input) {
  const limit = 50 * MB;
  if (input instanceof ArrayBuffer) input = new Uint8Array(input);
  if (ArrayBuffer.isView(input)) {
    check(input.byteLength <= limit, "课件过大，单个文件请控制在 50 MB 内。");
    return new Uint8Array(input.buffer, input.byteOffset, input.byteLength);
  }
  check(typeof input === "string" && input.length < 70 * MB);
  const payload = input.startsWith("data:") ? input.slice(input.indexOf(",") + 1) : input;
  check(payload.length <= Math.ceil(limit / 3) * 4);
  const length = Math.floor(payload.length * 3 / 4) - (payload.endsWith("==") ? 2 : payload.endsWith("=") ? 1 : 0);
  check(length > 0 && length <= limit);
  const out = new Uint8Array(length);
  for (let i = 0, j = 0; i < payload.length; i += 65536) {
    const s = atob(payload.slice(i, i + 65536));
    for (let k = 0; k < s.length; k++) out[j++] = s.charCodeAt(k);
  }
  return out;
}
function view(buf) {
  const v = new DataView(buf.buffer, buf.byteOffset, buf.byteLength);
  return { u16: (i) => v.getUint16(i, true), u32: (i) => v.getUint32(i, true), i16: (i) => v.getInt16(i, true) };
}
function zip(buf) {
  const { u16, u32 } = view(buf), files = /* @__PURE__ */ new Map();
  let e = buf.length - 22;
  for (; e >= Math.max(0, buf.length - 65557); --e)
    if (u32(e) === 101010256 && e + 22 + u16(e + 20) === buf.length) break;
  check(e >= 0 && u32(e) === 101010256 && u32(e + 4) === 0);
  const n = u16(e + 10), start = u32(e + 16);
  check(n <= 1e4 && start + u32(e + 12) <= e);
  let total = 0;
  for (let j = 0, c = start; j < n; j++) {
    check(c + 46 <= e && u32(c) === 33639248);
    const packed = u32(c + 20), size = u32(c + 24), offset = u32(c + 42), method = u16(c + 10), len = u16(c + 28);
    total += size;
    check(total <= 240 * MB && len <= 2048, "课件解压后过大，请拆分后导入。");
    check(!(u16(c + 8) & 1), "请先在 PowerPoint 中解除文件加密。");
    check(c + 46 + len <= e && offset + 30 <= start && u32(offset) === 67324752);
    const path = utf8.decode(buf.subarray(c + 46, c + 46 + len));
    const a2 = offset + 30 + u16(offset + 26) + u16(offset + 28);
    check(a2 + packed <= start && (!files.has(path) || path.endsWith("/")));
    files.set(path, { a: a2, packed, size, method });
    c += 46 + len + u16(c + 30) + u16(c + 32);
  }
  function read(path, limit) {
    const f = files.get(path);
    if (!f) return null;
    check(f.size <= limit && f.packed <= limit + 65536, "这一页内容过多，请转换成 PDF 后阅读。");
    const block = buf.subarray(f.a, f.a + f.packed);
    if (f.method === 0) {
      check(f.packed === f.size);
      return block;
    }
    check(f.method === 8 && f.packed > 0);
    const data = rawDeflate.inflateSync(block, { out: new Uint8Array(f.size + 1) });
    check(data.length === f.size);
    return data;
  }
  function xml(path) {
    const block = read(path, 4 * MB);
    if (!block) return null;
    const text = (block[0] === 255 ? utf16 : utf8).decode(block);
    check(!/<!\s*(?:DOCTYPE|ENTITY)/i.test(text));
    let tags = 0;
    for (let i = 0; i < text.length; i++) if (text.charCodeAt(i) === 60) check(++tags < 13e4);
    const doc = new DOMParser().parseFromString(text, "application/xml");
    check(!doc.getElementsByTagName("parsererror").length);
    return doc.documentElement;
  }
  return { read, xml, files };
}
function ole(buf) {
  const { u16, u32 } = view(buf), sector = 2 ** u16(30), EOC = 4294967294;
  check((sector === 512 || sector === 4096) && u16(32) === 6 && u32(56) === 4096);
  function loc(s) {
    check(s >= 0 && (s + 2) * sector <= buf.length);
    return (s + 1) * sector;
  }
  const fatCount = u32(44), fat = [];
  check(fatCount > 0 && fatCount <= Math.ceil(buf.length / (sector * sector / 4)) + 1);
  for (let i = 0; i < 109 && fat.length < fatCount; ++i) fat.push(loc(u32(76 + 4 * i)));
  for (let d = u32(68), i = 0; i < u32(72) && fat.length < fatCount; ++i) {
    const p = loc(d);
    for (let j = 0; j < sector - 4 && fat.length < fatCount; j += 4) fat.push(loc(u32(p + j)));
    d = u32(p + sector - 4);
  }
  check(fat.length === fatCount);
  function next(s) {
    const a2 = fat[Math.floor(4 * s / sector)];
    check(a2 != null);
    return u32(a2 + 4 * s % sector);
  }
  function chain(head, limit, callback) {
    let seen = /* @__PURE__ */ new Set(), i = 0;
    while (head !== EOC) {
      check(!seen.has(head) && i < limit);
      seen.add(head);
      callback(loc(head), i++);
      head = next(head);
    }
    return i;
  }
  function read(head, size) {
    check(size <= buf.length);
    const b = new Uint8Array(size);
    const len = Math.ceil(size / sector);
    check(len === chain(head, len, (p, i) => b.set(buf.subarray(p, p + Math.min(sector, size - i * sector)), i * sector)));
    return b;
  }
  const entries = /* @__PURE__ */ new Map();
  chain(u32(48), Math.ceil(4 * MB / sector), (p) => {
    for (let i = p; i < p + sector; i += 128) {
      const kind = buf[i + 66], l = u16(i + 64);
      if (![2, 5].includes(kind) || l < 2 || l > 64) continue;
      const name = kind === 5 ? "Root Entry" : utf16.decode(buf.subarray(i, i + l - 2));
      if (!entries.has(name)) entries.set(name, { pos: u32(i + 116), size: u32(i + 120) });
    }
  });
  check(!entries.has("EncryptedPackage"), "请解除课件密码保护或改用 PDF。");
  let mini, miniNext;
  function stream(name) {
    const item = entries.get(name);
    check(item);
    if (item.size >= 4096) return read(item.pos, item.size);
    if (!mini) {
      const root = entries.get("Root Entry");
      check(root && root.size <= 12 * MB);
      mini = read(root.pos, root.size);
      miniNext = view(read(u32(60), u32(64) * sector)).u32;
    }
    const b = new Uint8Array(item.size);
    for (let i = 0, s = item.pos; i < item.size; i += 64) {
      check(s * 64 + 64 <= mini.length);
      b.set(mini.subarray(s * 64, s * 64 + Math.min(64, item.size - i)), i);
      s = miniNext(4 * s);
    }
    return b;
  }
  return [stream("PowerPoint Document"), stream("Current User")];
}
function canvasAt(pixelWidth, ratio) {
  const canvas = document.createElement("canvas");
  const w = clip(Math.round(Number(pixelWidth) || 1440), 128, Math.min(3072, Math.sqrt(68e5 * ratio), 3584 * ratio));
  canvas.width = w;
  canvas.height = Math.round(w / ratio);
  const c = canvas.getContext("2d", { alpha: false });
  check(c);
  c.fillStyle = "#fff";
  c.fillRect(0, 0, canvas.width, canvas.height);
  return c;
}
function finish(c) {
  const { canvas } = c;
  const result = { url: canvas.toDataURL("image/png"), width: canvas.width, height: canvas.height };
  check(result.url.length > 32);
  canvas.width = canvas.height = 1;
  return result;
}
function legacy(buf) {
  const [doc, user] = ole(buf), { u16, u32 } = view(doc);
  check(view(user).u32(12) === 3817979999, "此 PPT 加密或格式不受支持，请改用 PDF。");
  let edit = view(user).u32(16), rootId, recCount = 0;
  const map = /* @__PURE__ */ new Map();
  function record(p, limit = doc.length) {
    check(++recCount < 3e5 && p + 8 <= limit);
    const data = p + 8, end = data + u32(p + 4), f = u16(p);
    check(end <= limit);
    return { type: u16(p + 2), index: f >>> 4, container: (f & 15) === 15, data, end };
  }
  function scan(node, fn) {
    for (let p = node.data; p + 8 <= node.end; ) {
      const r = record(p, node.end);
      fn(r);
      p = r.end;
    }
  }
  for (let i = 0; edit && i < 256; ++i) {
    const atom = record(edit);
    check(atom.type === 4085 && atom.data + 20 <= atom.end);
    if (!i) rootId = u32(atom.data + 16);
    const dir = record(u32(atom.data + 12));
    check([6001, 6002].includes(dir.type));
    for (let p = dir.data; p + 4 <= dir.end; ) {
      const descriptor = u32(p), count = descriptor >>> 20, first2 = descriptor & 1048575;
      p += 4;
      check(p + count * 4 <= dir.end && map.size < 1e5 && count);
      for (let j = 0; j < count; j++, p += 4) if (!map.has(first2 + j)) map.set(first2 + j, u32(p));
    }
    edit = u32(atom.data + 8);
  }
  check(map.has(rootId));
  const root = record(map.get(rootId)), slides = [];
  let current;
  function textAtom(r) {
    const data = doc.subarray(r.data, r.end);
    check(data.length < 25e4);
    if (r.type === 4e3) return utf16.decode(data);
    let s = "";
    for (let i = 0; i < data.length; i += 8192) s += String.fromCharCode(...data.subarray(i, i + 8192));
    return s;
  }
  function words(slide, r) {
    if (!slide || ![4e3, 4008].includes(r.type)) return;
    const line = textAtom(r).replace(/[\r\v]/g, "\n").replace(/\0/g, "").trim();
    if (line && slide.chars < 3e4) {
      slide.chars += line.length;
      slide.lines.push(line);
    }
  }
  scan(root, (list) => {
    if (list.type !== 4080 || list.index !== 0) return;
    scan(list, (r) => {
      if (r.type === 1011) {
        check(slides.length < 5e3);
        current = { id: u32(r.data), lines: [], chars: 0 };
        slides.push(current);
      } else words(current, r);
    });
  });
  check(slides.length, "课件没有可用的幻灯片，请用 PowerPoint 另存为 PDF。");
  function getPage(page) {
    const slide = slides[page - 1];
    check(slide, "页码超出范围。");
    if (!slide.scanned && map.has(slide.id)) {
      let walk2 = function(r, depth) {
        check(depth < 36);
        if (r.type === 61453) scan(r, (atom) => words(slide, atom));
        else if (r.container) scan(r, (n) => walk2(n, depth + 1));
      };
      var walk = walk2;
      recCount = 0;
      const s = record(map.get(slide.id));
      check(s.type === 1006);
      walk2(s, 0);
      slide.scanned = true;
    }
    return slide.lines;
  }
  return { count: slides.length, warning: "旧版 PPT 仅提取分页文字，图片、图表与版式请用 PDF 查看。", async render(page, width) {
    const lines = getPage(page);
    const c = canvasAt(width, 4 / 3), scale = c.canvas.width / 960;
    c.scale(scale, scale);
    c.fillStyle = "#22579c";
    c.font = "bold 18px sans-serif";
    c.fillText("课件文字    /    " + page + "   ·   " + slides.length, 54, 55);
    c.fillStyle = "#cbd7eb";
    c.fillRect(54, 76, 852, 1.5);
    const items = lines.length ? lines : ["此页没有可提取的文字", "建议将原始课件另存为 PDF 后导入。"];
    let prepared, sz;
    for (sz = 30; sz >= 12; sz -= 2) {
      prepared = [];
      c.font = sz + "px sans-serif";
      for (const item of items) for (const line of item.split("\n")) {
        let run = "", x = 0;
        for (const ch of line) {
          const w = c.measureText(ch).width;
          if (x + w > 843) {
            prepared.push(run);
            run = "";
            x = 0;
          }
          run += ch;
          x += w;
        }
        prepared.push(run);
      }
      if (prepared.length * sz * 1.55 < 560 || sz === 12) break;
    }
    let y = 122;
    for (const [i, line] of prepared.entries()) {
      if (y >= 680) {
        c.fillStyle = "#aa431e";
        c.font = "18px sans-serif";
        c.fillText("本页文字过长，请用 PDF 查看完整内容。", 54, 700);
        break;
      }
      c.fillStyle = i === 0 ? "#1e4274" : "#152d46";
      c.font = (i === 0 ? "bold " : "") + sz + "px sans-serif";
      c.fillText(line, 54, y, 852);
      y += sz * 1.55;
    }
    return finish(c);
  } };
}
const children = (n) => n ? Array.from(n.children) : [];
const of = (n, name) => children(n).filter((x) => x.localName === name);
const first = (n, name) => children(n).find((x) => x.localName === name);
const down = (n, ...names) => names.reduce(first, n);
const any = (n, name) => n == null ? void 0 : n.getElementsByTagNameNS("*", name)[0];
const a = (n, key, def = "") => {
  var _a;
  return (_a = n == null ? void 0 : n.getAttribute(key)) != null ? _a : def;
};
const num = (n, key, def = 0) => {
  const v = Number(a(n, key, def));
  return Number.isFinite(v) ? clip(v, -1e9, 1e9) : def;
};
const pt = (n, k, def = 0) => num(n, k, def * 12700) / 12700;
const yes = (n, key) => /^(1|true|on)$/i.test(a(n, key));
const attrNS = (n, key) => {
  var _a;
  return (_a = Array.from((n == null ? void 0 : n.attributes) || []).find((x) => x.localName === key && x.prefix)) == null ? void 0 : _a.value;
};
function rels(zipfile, path) {
  const i = path.lastIndexOf("/") + 1, base = path.slice(0, i), doc = zipfile.xml(base + "_rels/" + path.slice(i) + ".rels");
  const refs = /* @__PURE__ */ new Map(), types = /* @__PURE__ */ new Map();
  for (const rel of of(doc, "Relationship")) {
    const target = a(rel, "Target");
    if (!target || a(rel, "TargetMode") === "External" || target.includes(":") || target.includes("\\")) continue;
    const stack = [];
    for (const p of ((target.startsWith("/") ? "" : base) + target).split("/")) {
      if (!p || p === ".") continue;
      if (p === "..") {
        stack.pop();
        continue;
      }
      stack.push(p);
    }
    let normalized = stack.join("/");
    if (!zipfile.files.has(normalized)) {
      try {
        normalized = decodeURIComponent(normalized);
      } catch {
        continue;
      }
    }
    if (!zipfile.files.has(normalized)) continue;
    refs.set(a(rel, "Id"), normalized);
    types.set(a(rel, "Type").split("/").pop(), normalized);
  }
  return { refs, types };
}
const basic = { dk1: "#131822", lt1: "#ffffff", dk2: "#24324c", lt2: "#e2e9ed", accent1: "#2967b8", accent2: "#db673a", accent3: "#40a78b", accent4: "#8474c1", accent5: "#37a6cb", accent6: "#eb9f40", white: "#ffffff", black: "#000000", red: "#dd1021", blue: "#2050bb", yellow: "#ffff00", green: "#218851" };
function paint(node, theme, defaultColor) {
  if (!node) return defaultColor;
  const value = children(node).find((x) => ["schemeClr", "srgbClr", "sysClr", "prstClr"].includes(x.localName));
  if (!value) return defaultColor;
  const s = a(value, "lastClr") || a(value, "val");
  const hex = /^[0-9A-Fa-f]{6}$/.test(s) ? "#" + s : theme[s];
  if (typeof hex !== "string" || !/^#[0-9A-Fa-f]{6}$/.test(hex)) return defaultColor;
  if (!value.children.length) return hex;
  let rgb = hex.slice(1).match(/../g).map((x) => parseInt(x, 16)), alpha = 1;
  for (const part of children(value)) {
    const r = clip(num(part, "val") / 1e5, 0, 1);
    switch (part.localName) {
      case "tint":
        rgb = rgb.map((c) => 255 - (255 - c) * r);
        break;
      case "shade":
      case "lumMod":
        rgb = rgb.map((c) => c * r);
        break;
      case "lumOff":
        rgb = rgb.map((c) => c + 255 * r);
        break;
      case "alpha":
        alpha = r;
    }
  }
  return "rgba(" + rgb.map((c) => clip(Math.round(c), 0, 255)).join(",") + "," + alpha + ")";
}
function palette(themeXML, master) {
  const theme = Object.assign(/* @__PURE__ */ Object.create(null), basic);
  for (const item of children(any(themeXML, "clrScheme"))) theme[item.localName] = paint(item, theme, theme[item.localName]);
  const link = first(master, "clrMap");
  for (const [id, key] of Object.entries({ tx1: "dk1", tx2: "dk2", bg1: "lt1", bg2: "lt2" }))
    theme[id] = theme[a(link, id, key)] || theme[key];
  return theme;
}
function frame(shape) {
  const props = first(shape, "spPr") || first(shape, "grpSpPr");
  const v = first(props, "xfrm") || first(shape, "xfrm");
  if (!v) return null;
  const off = first(v, "off"), ext = first(v, "ext");
  return { x: pt(off, "x"), y: pt(off, "y"), w: pt(ext, "cx"), h: pt(ext, "cy"), rotate: num(v, "rot") / 6e4, flipX: yes(v, "flipH"), flipY: yes(v, "flipV"), v };
}
function placeholder(shape) {
  return down(children(shape).find((n) => n.localName.startsWith("nv")), "nvPr", "ph");
}
function placeholders(doc) {
  const byIndex = /* @__PURE__ */ new Map(), byRole = /* @__PURE__ */ new Map();
  for (const obj of children(down(doc, "cSld", "spTree"))) {
    const ph = placeholder(obj);
    if (ph) {
      byIndex.set(a(ph, "idx", "0"), obj);
      byRole.set(a(ph, "type", "obj"), obj);
    }
  }
  return { byIndex, byRole };
}
function penPath(c, geom, w, h) {
  c.beginPath();
  switch (geom) {
    case "line":
    case "straightConnector1":
      c.moveTo(0, 0);
      c.lineTo(w, h);
      break;
    case "ellipse":
      c.ellipse(w / 2, h / 2, w / 2, h / 2, 0, 0, 2 * Math.PI);
      break;
    case "roundRect": {
      const r = Math.min(w, h) * 0.14;
      c.moveTo(r, 0);
      c.arcTo(w, 0, w, h, r);
      c.arcTo(w, h, 0, h, r);
      c.arcTo(0, h, 0, 0, r);
      c.arcTo(0, 0, w, 0, r);
      c.closePath();
      break;
    }
    case "diamond":
      c.moveTo(w * 0.5, 0);
      c.lineTo(w, h * 0.5);
      c.lineTo(w * 0.5, h);
      c.lineTo(0, h * 0.5);
      c.closePath();
      break;
    case "rtTriangle":
    case "triangle":
      c.moveTo(geom === "triangle" ? w * 0.5 : 0, 0);
      c.lineTo(w, h);
      c.lineTo(0, h);
      c.closePath();
      break;
    case "rightArrow":
      c.moveTo(0, h * 0.3);
      c.lineTo(w * 0.7, h * 0.3);
      c.lineTo(w * 0.7, 0);
      c.lineTo(w, h * 0.5);
      c.lineTo(w * 0.7, h);
      c.lineTo(w * 0.7, h * 0.7);
      c.lineTo(0, h * 0.7);
      c.closePath();
      break;
    default:
      c.rect(0, 0, w, h);
  }
}
function shapePaint(c, obj, g, theme) {
  const props = first(obj, "spPr"), style = first(obj, "style");
  const kind = a(first(props, "prstGeom"), "prst", obj.localName === "cxnSp" ? "line" : "rect");
  const line = first(props, "ln"), lineRef = first(style, "lnRef"), fillRef = first(style, "fillRef");
  const isLine = obj.localName === "cxnSp" || kind === "line";
  const fill = paint(first(props, "solidFill"), theme, num(fillRef, "idx") ? paint(fillRef, theme) : null);
  const color = paint(first(line, "solidFill"), theme, num(lineRef, "idx") ? paint(lineRef, theme) : isLine || line ? theme.tx1 : null);
  penPath(c, kind, g.w, g.h);
  if (fill && !isLine && !first(props, "noFill")) {
    c.fillStyle = fill;
    c.fill();
  }
  if (color && !first(line, "noFill")) {
    c.strokeStyle = color;
    c.lineWidth = clip(pt(line, "w", 1.1), 0.2, 40);
    if (first(line, "prstDash") && a(first(line, "prstDash"), "val") !== "solid") c.setLineDash([4, 2]);
    c.stroke();
    c.setLineDash([]);
  }
}
function equation(c, root) {
  let nodes = 0;
  function box(node, fs = 1, depth = 0) {
    if (++nodes > 4096 || depth > 24) throw new Error("此公式过于复杂，请改用 PDF。");
    const empty = { w: 0, a: 0, b: 0, draw: () => {
    } };
    if (!node || node.localName.endsWith("Pr")) return empty;
    function text(s, size = fs) {
      if (!s) return empty;
      const family = '"Cambria Math", "STIX Two Math", "Times New Roman", serif';
      c.font = "64px " + family;
      const w = c.measureText(s).width * size / 64;
      return { w, a: size * 0.78, b: size * 0.22, draw(x, y) {
        c.font = size + "px " + family;
        c.fillText(s, x, y);
      } };
    }
    const get = (tag, ratio = 1) => box(first(node, tag), fs * ratio, depth + 1);
    const symbol = (n, def) => {
      var _a;
      return (_a = attrNS(first(node.firstElementChild, n), "val")) != null ? _a : def;
    };
    const elements = () => children(node).filter((q) => !q.localName.endsWith("Pr")).map((q) => box(q, fs, depth + 1));
    function row(items) {
      let w = 0, a2 = 0, b = 0;
      for (const item of items) {
        w += item.w;
        a2 = Math.max(a2, item.a);
        b = Math.max(b, item.b);
      }
      return { w, a: a2, b, draw(x, y) {
        for (const item of items) {
          item.draw(x, y);
          x += item.w;
        }
      } };
    }
    function scripts(base, upper, lower) {
      const up = -Math.max(0.46 * fs, base.a * 0.71), lo = Math.max(0.22 * fs, base.b * 0.7);
      return {
        w: base.w + Math.max(upper.w, lower.w),
        a: upper.w ? Math.max(base.a, upper.a - up) : base.a,
        b: lower.w ? Math.max(base.b, lower.b + lo) : base.b,
        draw(x, y) {
          base.draw(x, y);
          upper.draw(x + base.w, y + up);
          lower.draw(x + base.w, y + lo);
        }
      };
    }
    switch (node.localName) {
      case "t":
        return text(node.textContent);
      case "sSup":
      case "sSub":
      case "sSubSup":
        return scripts(get("e"), get("sup", 0.7), get("sub", 0.7));
      case "limUpp":
        return scripts(get("e"), get("lim", 0.7), empty);
      case "limLow":
        return scripts(get("e"), empty, get("lim", 0.7));
      case "f": {
        const n = get("num", 0.88), d = get("den", 0.88), w = Math.max(n.w, d.w) + 0.29 * fs;
        return { w, a: n.a + n.b + 0.42 * fs, b: d.a + d.b - 0.07 * fs, draw(x, y) {
          n.draw(x + (w - n.w) / 2, y - 0.39 * fs - n.b);
          c.fillRect(x + 0.04 * fs, y - 0.255 * fs, w - 0.08 * fs, 0.047 * fs);
          d.draw(x + (w - d.w) / 2, y - 0.095 * fs + d.a);
        } };
      }
      case "rad": {
        const body = get("e"), index = get("deg", 0.52);
        const w = body.w + Math.max(0.7 * fs, index.w + 0.3 * fs) + 0.08 * fs;
        const a2 = Math.max(body.a + 0.13 * fs, 0.86 * fs), b = Math.max(body.b, 0.13 * fs);
        return { w, a: a2, b, draw(x, y) {
          const bx = x + w - body.w - 0.08 * fs;
          body.draw(bx, y);
          index.draw(bx - 0.36 * fs - index.w, y - 0.36 * fs);
          c.beginPath();
          c.moveTo(bx - 0.68 * fs, y - 0.16 * fs);
          c.lineTo(bx - 0.55 * fs, y - 0.25 * fs);
          c.lineTo(bx - 0.36 * fs, y + b * 0.79);
          c.lineTo(bx - 0.12 * fs, y - a2);
          c.lineTo(x + w, y - a2);
          c.strokeStyle = c.fillStyle;
          c.lineWidth = 0.048 * fs;
          c.stroke();
        } };
      }
      case "d": {
        const parts = elements(), sep = text(symbol("sepChr", "|"));
        const terms = [];
        parts.forEach((part, i) => {
          if (i) terms.push(sep);
          terms.push(part);
        });
        const middle = row(terms);
        const z = Math.max(fs, middle.a + middle.b);
        return row([text(symbol("begChr", "("), z), middle, text(symbol("endChr", ")"), z)]);
      }
      case "nary":
        return row([scripts(text(symbol("chr", "∫"), fs * 1.33), get("sup", 0.55), get("sub", 0.55)), text(" "), get("e")]);
      case "eqArr":
      case "m": {
        const matrix = of(node, "mr");
        if (!matrix.length && node.localName === "m") return row(elements());
        const rows = matrix.length ? matrix.map((r) => of(r, "e").map((n) => box(n, fs * 0.9, depth + 1))) : elements().map((el) => [el]);
        const widths = [], heights = [];
        let full = 0;
        for (const cells of rows) {
          let a3 = 0, b2 = 0;
          cells.forEach((cell, i) => {
            widths[i] = Math.max(widths[i] || 0, cell.w);
            a3 = Math.max(a3, cell.a);
            b2 = Math.max(b2, cell.b);
          });
          const h = a3 + b2 + fs * 0.17;
          heights.push({ a: a3, h });
          full += h;
        }
        const a2 = full / 2 + fs * 0.23, b = full - a2, w = widths.reduce((sum, q) => sum + q + fs * 0.48, 0);
        return { w, a: a2, b, draw(x, y) {
          let top = y - a2;
          rows.forEach((cells, j) => {
            let col = x + 0.24 * fs;
            cells.forEach((cell, i) => {
              cell.draw(col + (widths[i] - cell.w) / 2, top + heights[j].a);
              col += widths[i] + fs * 0.48;
            });
            top += heights[j].h;
          });
        } };
      }
      case "acc":
      case "bar": {
        const base = get("e"), mark = symbol("chr", "¯"), glyph = text(mark, 0.75 * fs);
        return { w: base.w, a: base.a + 0.3 * fs, b: base.b, draw(x, y) {
          base.draw(x, y);
          if (mark === "¯") c.fillRect(x, y - base.a - 0.08 * fs, base.w, 0.04 * fs);
          else glyph.draw(x + (base.w - glyph.w) / 2, y - base.a + 0.3 * fs);
        } };
      }
      default:
        return row(elements());
    }
  }
  return box(root);
}
function drawText(c, body, g, theme, opts = {}) {
  var _a;
  if (!body || g.w < 0.2) return;
  const bodyProps = first(body, "bodyPr"), l = pt(bodyProps, "lIns", opts.cell ? 4 : 7.2), r = pt(bodyProps, "rIns", opts.cell ? 4 : 7.2);
  const t = pt(bodyProps, "tIns", opts.cell ? 2 : 3.6), b = pt(bodyProps, "bIns", opts.cell ? 2 : 3.6);
  const width = Math.max(2, g.w - l - r), height = Math.max(3, g.h - t - b);
  const scale = clip(num(first(bodyProps, "normAutofit"), "fontScale", 1e5) / 1e5, 0.2, 1);
  const noWrap = a(bodyProps, "wrap") === "none", lines = [];
  let processed = 0;
  for (const p of of(body, "p")) {
    let newline2 = function(force = false) {
      if (parts.length || force) lines.push({ parts, x, size: size || defaultSize * scale, align, margin, spacing: clip(spacing, 0.5, 2.5) });
      parts = [];
      x = 0;
      size = 0;
    }, add2 = function(text, rpr, math = false) {
      if (!text || processed > 5e4) return;
      processed += math ? text.textContent.length : text.length;
      const style = [rpr, ...base].filter(Boolean), sf = clip(Number(pickStyle(style, "sz", defaultSize * 100)) / 100 || defaultSize, 3, 300) * scale;
      const bold = /^(1|true)$/.test(pickStyle(style, "b", "0")), italic = pickStyle(style, "i", "0") === "1";
      const color = paint(first(style.find((x2) => first(x2, "solidFill")), "solidFill"), theme, defaultColor);
      const baseline = clip(Number(pickStyle(style, "baseline", "0")) / 1e5 || 0, -1, 1);
      const fs = baseline ? sf * 0.76 : sf;
      if (math) {
        const eq = equation(c, text);
        const w = eq.w * fs;
        if (!noWrap && x > 0 && x + w > limit) {
          newline2();
        }
        const ascent = eq.a * fs, descent = eq.b * fs;
        parts.push({ eq, fs, color, w });
        x += w;
        size = Math.max(size, fs, ascent + descent);
        return;
      }
      const font = (italic ? "italic " : "") + (bold ? "bold " : "") + fs + 'px "Microsoft YaHei","Noto Sans SC",sans-serif';
      c.font = font;
      const tokens = noWrap ? text.split(/(\n)/) : text.match(/[a-zA-Z0-9_.]+|[\s\S]/gu) || [];
      let segment = "", segmentWidth = 0;
      const emit = () => {
        if (segment) {
          parts.push({ text: segment, font, color, shift: sf * baseline, w: segmentWidth, underline: pickStyle(style, "u", "none") !== "none" });
          segment = "";
          segmentWidth = 0;
        }
      };
      for (const token of tokens) {
        if (token === "\n") {
          emit();
          newline2(true);
          continue;
        }
        const w = c.measureText(token).width;
        if (!noWrap && x > 0 && x + w > limit + 0.2) {
          emit();
          newline2();
        }
        segment += token;
        segmentWidth += w;
        x += w;
        size = Math.max(size, sf);
      }
      emit();
    };
    var newline = newline2, add = add2;
    const para = first(p, "pPr"), level = "lvl" + (1 + num(para, "lvl")) + "pPr";
    const paragraphStyles = [para, down(body, "lstStyle", level), first(opts.style, level)].filter(Boolean);
    const base = paragraphStyles.map((x2) => first(x2, "defRPr")).filter(Boolean);
    const pickStyle = (list, key, def) => a(list.find((x2) => x2.hasAttribute(key)), key, def);
    const align = pickStyle(paragraphStyles, "algn", opts.center ? "ctr" : "l");
    const margin = clip(Number(pickStyle(paragraphStyles, "marL", 0)) / 12700, 0, width * 0.8);
    const defaultSize = opts.cell ? 14 : opts.title ? 31 : 19;
    const defaultColor = opts.color || theme.tx1;
    const limit = width - margin;
    const spacing = num(down(para, "lnSpc", "spcPct"), "val", 1e5) / 1e5;
    let parts = [], x = 0, size = 0;
    const bullet = paragraphStyles.find((x2) => children(x2).some((q) => ["buNone", "buChar", "buAutoNum"].includes(q.localName)));
    if (bullet && !first(bullet, "buNone")) add2("•  ");
    for (const run of children(p)) {
      if (["r", "fld"].includes(run.localName)) add2(((_a = first(run, "t")) == null ? void 0 : _a.textContent) || "", first(run, "rPr"));
      if (run.localName === "br") newline2(true);
      if (["m", "oMath", "oMathPara"].includes(run.localName)) add2(run, null, true);
      if (run.localName === "AlternateContent") {
        const m = any(run, "oMath") || any(run, "oMathPara");
        if (m) add2(m, null, true);
      }
    }
    newline2(true);
    lines[lines.length - 1].after = clip(num(down(para, "spcAft", "spcPts"), "val") / 100, 0, 150);
  }
  const full = lines.reduce((sum, line) => sum + line.size * 1.18 * line.spacing + (line.after || 0), 0);
  const anchor = a(bodyProps, "anchor", opts.cell ? "ctr" : "t");
  const fit = full > height + 2 && !first(bodyProps, "spAutoFit") ? clip(height / full, 0.45, 1) : 1;
  let y = t + (anchor === "ctr" ? 0.5 : anchor === "b" ? 1 : 0) * Math.max(0, height - full * fit);
  for (const line of lines) {
    const max = width - line.margin, sx = Math.min(fit, max / Math.max(0.01, line.x));
    const dx = (line.align === "ctr" ? 0.5 : line.align === "r" ? 1 : 0) * (max - line.x * sx);
    c.save();
    c.translate(l + line.margin + dx, y + line.size * 0.96 * fit);
    c.scale(sx, fit);
    let left = 0;
    for (const part of line.parts) {
      c.fillStyle = part.color;
      if (part.eq) {
        c.save();
        const f = part.fs, lineHeight = line.size;
        c.translate(left, f * (part.eq.a - part.eq.b) * 0.5 - lineHeight * 0.55);
        c.scale(f, f);
        part.eq.draw(0, 0);
        c.restore();
        left += part.w;
        continue;
      }
      c.font = part.font;
      c.fillText(part.text, left, -part.shift);
      if (part.underline) c.fillRect(left, 1.25 - part.shift, part.w, 0.7);
      left += part.w;
    }
    c.restore();
    y += fit * (line.size * 1.18 * line.spacing + (line.after || 0));
  }
}
function table(c, grid, g, theme) {
  const cols = of(first(grid, "tblGrid"), "gridCol").map((x) => pt(x, "w")), rows = of(grid, "tr");
  const width = cols.reduce((sum, v) => sum + v, 0) || 1, height = rows.reduce((sum, row) => sum + pt(row, "h"), 0) || 1;
  const head = yes(first(grid, "tblPr"), "firstRow");
  c.save();
  c.scale(g.w / width, g.h / height);
  let y = 0;
  rows.forEach((row, i) => {
    let x = 0;
    const h = pt(row, "h");
    of(row, "tc").forEach((cell, j) => {
      const w = cols[j] || 0, tw = cols.slice(j, j + clip(num(cell, "gridSpan", 1), 1, cols.length)).reduce((sum, w2) => sum + w2, 0);
      if (!yes(cell, "hMerge") && !yes(cell, "vMerge")) {
        c.fillStyle = paint(down(cell, "tcPr", "solidFill"), theme, i === 0 && head ? theme.accent1 : i % 2 ? "#eef4fb" : "white");
        c.fillRect(x, y, tw, h);
        c.strokeStyle = "#b5c9dd";
        c.lineWidth = 0.75;
        c.strokeRect(x, y, tw, h);
        c.save();
        c.translate(x, y);
        drawText(c, first(cell, "txBody"), { w: tw, h }, theme, { cell: true, color: i === 0 && head ? "#ffffff" : theme.tx1 });
        c.restore();
      }
      x += w;
    });
    y += h;
  });
  c.restore();
}
function imageType(bytes2) {
  if (!bytes2 || bytes2.length < 26) return null;
  const d = new DataView(bytes2.buffer, bytes2.byteOffset, bytes2.length);
  const valid = (type, w, h) => w > 0 && h > 0 && w * h <= 18e6 && w <= 12e3 && h <= 12e3 ? type : null;
  if (d.getUint32(0) === 2303741511 && d.getUint32(4) === 218765834) return valid("png", d.getUint32(16), d.getUint32(20));
  if (d.getUint16(0) === 18249 && bytes2[2] === 70) return valid("gif", d.getUint16(6, true), d.getUint16(8, true));
  if (d.getUint16(0) === 65496) {
    let p = 2;
    while (p + 10 <= bytes2.length && bytes2[p] === 255) {
      if (bytes2[p + 1] === 255) {
        p++;
        continue;
      }
      const tag = bytes2[p + 1];
      if (tag >= 192 && tag <= 207 && ![196, 200, 204].includes(tag)) return valid("jpeg", d.getUint16(p + 7), d.getUint16(p + 5));
      const len = d.getUint16(p + 2);
      if (len < 2) break;
      p += len + 2;
    }
  }
  return null;
}
async function raster(c, zipfile, refs, fill, g, budget) {
  var _a;
  const path = refs.get(attrNS(first(fill, "blip"), "embed"));
  if (!path || !path.startsWith("ppt/media/")) return false;
  try {
    const size = ((_a = zipfile.files.get(path)) == null ? void 0 : _a.size) || 0;
    if (size > 16 * MB || ++budget.images > 120 || (budget.bytes += size) > 64 * MB) return false;
    const block = zipfile.read(path, 16 * MB), format = imageType(block);
    if (!format) return false;
    const blob = new Blob([block], { type: "image/" + format });
    let image, url;
    try {
      if (typeof createImageBitmap === "function") image = await createImageBitmap(blob);
      else {
        image = new Image();
        url = URL.createObjectURL(blob);
        await new Promise((resolve, reject) => {
          image.onload = resolve;
          image.onerror = reject;
          image.src = url;
        });
      }
      const crop = first(fill, "srcRect");
      const frac = (k) => clip(num(crop, k) / 1e5, -4, 1);
      const l = frac("l"), t = frac("t"), r = frac("r"), b = frac("b");
      c.drawImage(image, image.width * l, image.height * t, image.width * (1 - l - r), image.height * (1 - t - b), 0, 0, g.w, g.h);
      return true;
    } finally {
      if (url) URL.revokeObjectURL(url);
      if (image && typeof image.close === "function") image.close();
    }
  } catch {
    return false;
  }
}
function omitted(c, g) {
  if (g.w < 12 || g.h < 12) return;
  const fs = clip(g.w / 14, 5, 15);
  c.fillStyle = "#f2f5fa";
  c.fillRect(0, 0, g.w, g.h);
  c.fillStyle = "#506279";
  c.font = fs + "px sans-serif";
  c.textAlign = "center";
  c.fillText("对象请在 PDF 中查看", g.w / 2, (g.h + fs * 0.7) / 2, g.w * 0.89);
  c.textAlign = "left";
}
function pptx(buf) {
  const pack = zip(buf), name = "ppt/presentation.xml", root = pack.xml(name);
  check(root);
  const list = rels(pack, name), slides = of(first(root, "sldIdLst"), "sldId").map((item) => list.refs.get(attrNS(item, "id")));
  check(slides.length && slides.length <= 5e3, "课件页数为空或超过 5000 页。");
  const size = first(root, "sldSz"), sw = pt(size, "cx", 960), sh = pt(size, "cy", 540);
  check(sw >= 24 && sh >= 24 && sw / sh > 0.15 && sw / sh < 7);
  const ratio = sw / sh;
  function load(path) {
    if (!path) return null;
    const doc = pack.xml(path);
    return { doc, ...rels(pack, path), ph: placeholders(doc) };
  }
  async function render(page, pixelWidth) {
    check(Number.isInteger(page) && page > 0 && page <= slides.length, "页码超出范围。");
    const slide = load(slides[page - 1]);
    check(slide == null ? void 0 : slide.doc, "该页内容无法打开，请先转换成 PDF。");
    const layout = load(slide.types.get("slideLayout")), master = load(layout == null ? void 0 : layout.types.get("slideMaster"));
    const theme = palette(pack.xml((master == null ? void 0 : master.types.get("theme")) || "ppt/theme/theme1.xml"), master == null ? void 0 : master.doc);
    const c = canvasAt(pixelWidth, ratio);
    c.scale(c.canvas.width / sw, c.canvas.height / sh);
    c.lineCap = "round";
    c.lineJoin = "round";
    const budget = { images: 0, bytes: 0, elements: 0 };
    for (const src of [slide, layout, master]) {
      if (!src) continue;
      const bg = down(src.doc, "cSld", "bg");
      if (!bg) continue;
      const color = paint(down(bg, "bgPr", "solidFill"), theme, paint(first(bg, "bgRef"), theme, theme.bg1));
      c.fillStyle = color;
      c.fillRect(0, 0, sw, sh);
      const fill = down(bg, "bgPr", "blipFill");
      if (fill) await raster(c, pack, src.refs, fill, { w: sw, h: sh }, budget);
      break;
    }
    async function renderNodes(parent, src, depth) {
      check(depth < 24, "此页图形嵌套过深，请转换成 PDF。");
      for (const obj of children(parent)) {
        check(++budget.elements < 8e3, "此页对象过多，请先转换成 PDF 后阅读。");
        if (obj.localName === "AlternateContent") {
          const choice = first(obj, "Choice"), fallback = first(obj, "Fallback");
          const chosen = children(choice).some((n) => ["sp", "pic", "grpSp", "graphicFrame"].includes(n.localName)) ? choice : fallback;
          if (chosen) await renderNodes(chosen, src, depth + 1);
          continue;
        }
        if (!["pic", "graphicFrame", "sp", "cxnSp", "grpSp"].includes(obj.localName)) continue;
        const ph = placeholder(obj);
        if (ph && src !== slide) continue;
        const nv = children(obj).find((x) => x.localName.startsWith("nv"));
        if (yes(first(nv, "cNvPr"), "hidden")) continue;
        const template = ph && (layout == null ? void 0 : layout.ph.byIndex.get(a(ph, "idx", "0")));
        const type = a(ph, "type") || a(placeholder(template), "type", "obj");
        if (ph && ["dt", "ftr", "sldNum", "hdr"].includes(type) && src !== slide) continue;
        const title = ["title", "ctrTitle"].includes(type);
        const masterShape = ph && (master == null ? void 0 : master.ph.byRole.get(title ? "title" : type === "obj" ? "body" : type));
        const g = frame(obj) || frame(template) || frame(masterShape);
        if (!g || g.w < 0 || g.h < 0) continue;
        c.save();
        c.translate(g.x + g.w / 2, g.y + g.h / 2);
        c.rotate(g.rotate * Math.PI / 180);
        c.scale(g.flipX ? -1 : 1, g.flipY ? -1 : 1);
        c.translate(-g.w / 2, -g.h / 2);
        if (obj.localName === "grpSp") {
          const ext = first(g.v, "chExt"), off = first(g.v, "chOff");
          c.scale(g.w / (pt(ext, "cx") || g.w || 1), g.h / (pt(ext, "cy") || g.h || 1));
          c.translate(-pt(off, "x"), -pt(off, "y"));
          await renderNodes(obj, src, depth + 1);
        } else if (obj.localName === "pic") {
          if (!await raster(c, pack, src.refs, first(obj, "blipFill"), g, budget)) omitted(c, g);
        } else if (obj.localName === "graphicFrame") {
          const grid = any(obj, "tbl"), image = any(obj, "blipFill");
          if (grid) table(c, grid, g, theme);
          else if (!image || !await raster(c, pack, src.refs, image, g, budget)) omitted(c, g);
        } else {
          shapePaint(c, obj, g, theme);
          const fill = down(obj, "spPr", "blipFill");
          if (fill) await raster(c, pack, src.refs, fill, g, budget);
          const body = first(obj, "txBody");
          if (body) {
            const style = down(master == null ? void 0 : master.doc, "txStyles", title ? "titleStyle" : ph && type !== "subTitle" ? "bodyStyle" : "otherStyle");
            const color = paint(down(obj, "style", "fontRef"), theme, theme.tx1);
            drawText(c, body, g, theme, { style, title, color, center: type === "ctrTitle" });
          }
        }
        c.restore();
      }
    }
    if (a(slide.doc, "showMasterSp") !== "0" && a(layout == null ? void 0 : layout.doc, "showMasterSp") !== "0" && master) await renderNodes(down(master.doc, "cSld", "spTree"), master, 0);
    if (layout) await renderNodes(down(layout.doc, "cSld", "spTree"), layout, 0);
    await renderNodes(down(slide.doc, "cSld", "spTree"), slide, 0);
    return finish(c);
  }
  return { count: slides.length, warning: "课件为本机预览，复杂公式、图表和动画请核对原件。", render };
}
window.AlanSlides = Object.freeze({ async open(input, filename) {
  try {
    const data = bytes(input);
    check(data.length > 64);
    const sig = view(data).u32(0);
    if (sig === 67324752) return pptx(data);
    if (sig === 3759263696 && view(data).u32(4) === 3776623009) return legacy(data);
    throw new Error("请导入 PPT、PPTX 或先转换成 PDF。");
  } catch (error) {
    if (/[\u3400-\u9fff]/.test(error.message)) throw error;
    throw new Error("无法读取此课件，请检查文件或另存为 PDF。");
  }
} });

})();
