// Test the real monitor script using deferred HTTP responses and a minimal DOM.
const fs=require('fs'),vm=require('vm'),assert=require('assert');
const code=fs.readFileSync(__dirname+'/dcc.py','utf8').split("MONITOR = r'''")[1].split('<script>')[1].split('</script>')[0];
const elements={},calls=[];let server={interval:5,retention:24},pending=null,downloads=[];
function elem(id){return elements[id]??={value:({hours:'24',interval:'5',retention:'24'})[id]||'',disabled:false,textContent:'',append(){},replaceChildren(){},querySelectorAll(){return[]},setAttribute(){},style:{},click(){downloads.push(this.download)}}}
const context=vm.createContext({document:{getElementById:elem,createElement:()=>elem(Math.random())},crypto:{getRandomValues:a=>a},Uint32Array,window:{addEventListener(){}},setTimeout(){},setInterval(){},Date,Math,URL:{createObjectURL:()=>'',revokeObjectURL(){}},confirm:()=>true,alert:m=>{throw Error(m)},fetch:async(url,opts)=>{
 calls.push(url);if(url==='/history/config'){const j=JSON.parse(opts.body);server={interval:j.interval,retention:j.hours};return{ok:true}}
 if(url.startsWith('/history.csv'))return{ok:true,blob:async()=>({})};
 if(url.startsWith('/history?')){const data={...server,rows:[],count:0,effective_hours:server.retention};if(pending){const p=pending;pending=null;await p};return{ok:true,json:async()=>data}}
 return{ok:true,json:async()=>({})}
}});
vm.runInContext(code.slice(0,code.lastIndexOf('async function poll()')),context);
const evaluate=s=>vm.runInContext(s,context);
(async()=>{
 await evaluate('loadHistory()');
 assert.equal(evaluate('appliedHours'),24);
 elem('interval').value='2';elem('interval').onchange();elem('retention').value='1';elem('retention').onchange();
 assert.equal(elem('hours').value,'1');assert.equal(evaluate('appliedHours'),24);
 await evaluate('loadHistory()');assert.equal(elem('retention').value,'1');
 let release;pending=new Promise(ok=>release=ok);let stale=evaluate('loadHistory()');
 await elem('apply').onclick();release();await stale;
 assert.equal(evaluate('appliedHours'),1);assert.equal(elem('retention').value,'1');
 await elem('export').onclick();assert.equal(downloads.at(-1),'DCC_1.5.1_Messwerte-1h.csv');
 elem('interval').value='5';elem('interval').onchange();elem('retention').value='24';elem('retention').onchange();
 assert.equal(evaluate('appliedHours'),1);await elem('apply').onclick();
 assert.equal(evaluate('appliedHours'),24);assert.equal(elem('interval').value,'5');
 await elem('export').onclick();assert.equal(downloads.at(-1),'DCC_1.5.1_Messwerte-24h.csv');
 elem('hours').value='6';elem('hours').onchange();await evaluate('loadHistory()');assert.equal(elem('hours').value,'6');assert.equal(evaluate('appliedHours'),24);
 await elem('apply').onclick();assert.equal(evaluate('appliedHours'),6);assert.equal(server.retention,24);
 console.log('Monitor: Entwurf, 2s/1h → 5s/24h, verspätete Antwort, unabhängige Anzeige, CSV-Namen: OK');
})().catch(e=>{console.error(e);process.exitCode=1});
