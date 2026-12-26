// Node runs one conversion in its own process, without native Office or macro execution.
const {readFileSync,existsSync}=require('node:fs');
const {join}=require('node:path');
const lib=join(process.cwd(),'node_modules/@matbee/libreoffice-converter');
const {createConverter}=require(lib);
const wasmLoader=require(join(lib,'wasm/loader.cjs'));

async function render() {
  const fonts=[];
  for(const filename of ['msyh.ttc','msyhbd.ttc','simsun.ttc']){
    const path=join(process.env.WINDIR,'Fonts',filename);
    if(existsSync(path))fonts.push({filename,data:readFileSync(path)});
  }
  const input=readFileSync(0);
  const converter=await createConverter({fonts,wasmLoader});
  try {
    const result=await converter.convert(input,{outputFormat:'pdf'},'slides.'+process.argv[2]);
    await new Promise(resolve => process.stdout.write(result.data, resolve));
  } finally {
    await converter.destroy();
  }
}
render().then(()=>process.exit(0),error=>{console.error(error);process.exit(1)});
