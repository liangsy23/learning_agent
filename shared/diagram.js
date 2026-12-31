// Runs only inside the isolated diagram. Keep numbers and the last canvas
// selection, never text fields, document markup, or a bridge into the app.
(() => {
  const sliders = () => Array.from(document.querySelectorAll('input[type=range],input[type=number]')).slice(0,12)
  const canvases = () => Array.from(document.querySelectorAll('canvas'))
  let hit = null, dirty = false, version = 0
  const read = () => ({
    version, hit, values: sliders().map((field,i) => {
      const name = (field.getAttribute('aria-label') || field.labels?.[0]?.textContent || field.id || ('参数'+(i+1)))
        .replace(/[^a-zA-Z0-9\u3400-\u9fffα-ωΩλ]/g,'').slice(0,14)
      const output = field.closest('label, .ctl, .control, .slider-row')?.querySelector('output')?.textContent?.trim()
      const display = output && /^[-+\d. ]{1,12}[a-zA-ZΩ°%]{0,6}$/.test(output) ? output : field.value
      return [name,field.value,display]
    })
  })
  const emit = () => {
    if(!dirty)return
    dirty=false
    version++
    if(parent!==window)parent.postMessage({alanDiagram:read()},'*')
  }
  function change(e) {
    if(!e.isTrusted)return
    if (e.target.tagName==='CANVAS' && e.type==='click'){
      const b=e.target.getBoundingClientRect()
      hit=[canvases().indexOf(e.target),(e.clientX-b.left)/b.width,(e.clientY-b.top)/b.height]
    } else if(e.target.closest('button,[type=reset]') && /重置|复位|reset/i.test(e.target.textContent)) hit=null
    else if(!sliders().includes(e.target))return
    dirty=true
    requestAnimationFrame(emit)
  }
  for(const event of ['input','change','click'])document.addEventListener(event,change,true)
  const restore = data => {
    if(!data || version>0)return
    data.values?.forEach(([,v],i)=>{
      const s=sliders()[i]
      if(s && s.value!==v && Number.isFinite(+v)){
        s.value=v
        for(const t of ['input','change'])s.dispatchEvent(new Event(t,{bubbles:true}))
      }
    })
    if(data.hit)requestAnimationFrame(()=>{
      if(version>0)return
      const [index,x,y]=data.hit,c=canvases()[index]
      if(!c)return
      const b=c.getBoundingClientRect()
      hit=data.hit
      c.dispatchEvent(new MouseEvent('click',{bubbles:true,clientX:b.left+b.width*x,clientY:b.top+b.height*y}))
    })
  }
  window.alanView={read,restore}
  if(parent!==window)addEventListener('message',e=>{if(e.source===parent && e.data?.alanRestore)restore(e.data.alanRestore)})
  const style=document.createElement('style')
  style.textContent='html{overscroll-behavior:auto}body{overflow-wrap:anywhere}canvas,svg,img{max-width:100%}input[type=range]{max-width:100%} @media(max-width:520px){body{padding:10px!important}h1{font-size:17px!important;line-height:1.45!important;margin-top:0!important}}'
  document.head.appendChild(style)
  // Transparent generated pages often assume a dark canvas. Match the
  // declared foreground instead of painting a white WebView behind it.
  const rgb=getComputedStyle(document.body).color.match(/\d+/g)
  if(rgb && +rgb[0]*.21 + +rgb[1]*.72 + +rgb[2]*.07>166){
    document.documentElement.style.backgroundColor='#101b2d'
    if(getComputedStyle(document.body).backgroundImage==='none')document.body.style.backgroundColor='#101b2d'
  }
})()
