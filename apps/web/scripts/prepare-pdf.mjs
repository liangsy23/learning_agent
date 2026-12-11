import {cp, mkdir} from 'node:fs/promises';
import {fileURLToPath} from 'node:url';

const source = new URL('../node_modules/pdfjs-dist/', import.meta.url);
const target = new URL('../public/pdfjs/', import.meta.url);
await mkdir(target, {recursive:true});
for (const file of ['build/pdf.min.mjs','build/pdf.worker.min.mjs',
  'web/pdf_viewer.css','web/pdf_viewer.mjs','web/images','cmaps','iccs','standard_fonts','wasm','LICENSE']) {
  const servedName = file.replace(/\.mjs$/, '.js');
  await cp(fileURLToPath(new URL(file, source)), fileURLToPath(new URL(servedName,target)), {recursive:true});
}
