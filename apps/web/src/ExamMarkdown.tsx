import ChatMarkdown from './ChatMarkdown'

// Some older papers use plain E_z=H_z=0 next to real TeX. Only typeset
// field components in prose; leave code, links and explicit math intact.
const protectedSpan=/(```[\s\S]*?```|`[^`\n]*`|\$\$[\s\S]*?\$\$|\$[^\n$]+\$|\\\([\s\S]*?\\\)|\\\[[\s\S]*?\\\]|\]\([^\n)]*\)|https?:\/\/[^\s]+)/g
const field=/(?<![A-Za-z0-9_\\])[EHDJB]_(?:[xyz]|\{[xyz]\})(?![A-Za-z0-9_])(?:[ \t]*(?:=|≠|!=|\\neq\b)[ \t]*(?:[EHDJB]_(?:[xyz]|\{[xyz]\})|0)(?![A-Za-z0-9_.]))*/g

export function ExamMarkdown({text}:{text:string}){
 const formatted=text.split(protectedSpan).map((part,i)=>i%2?part:part.replace(field,
   value=>'$'+value.replace(/≠|!=/g,'\\ne ')+'$')).join('')
 return <ChatMarkdown text={formatted}/>
}
