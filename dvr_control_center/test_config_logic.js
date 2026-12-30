const vm=require('vm'),fs=require('fs'),assert=require('assert');
const code=fs.readFileSync(__dirname+'/dcc_config.html','utf8').split('<script>')[1].split('</script>')[0];
const elements={};function element(){return {textContent:'',value:'',children:[],style:{},hidden:false,dataset:{},className:'',append(...a){this.children.push(...a)},replaceChildren(...a){this.children=a},setAttribute(){},get options(){return this.children}}}
const ids=['system','clock','disk','record','quality','events','cameras'];
const tabs=ids.map(id=>({...element(),dataset:{tab:id}}));
const ctx=vm.createContext({document:{getElementById:id=>elements[id]??=element(),createElement:()=>element(),querySelectorAll:()=>tabs},window:{},location:{hash:'',pathname:'/configuration'},history:{replaceState(){}},Date,console});
vm.runInContext(code.slice(0,code.lastIndexOf('renderReceiver();loadLayout();')),ctx);
const e=s=>vm.runInContext(s,ctx);
e("showTab('cameras')");assert.equal(elements.cameras.hidden,false);assert.equal(elements.system.hidden,true);
const t=e("wallTime({receiver_wall_time:'2026-12-30T21:24:53',reference_utc:'2026-12-30T19:24:54+00:00'})");
assert.equal(t[0],'2026-12-30 21:24:53');assert.equal(t[2],'+3599.0 s'); // TZ=Europe/Berlin
assert.equal(e("yes('unknown')"),'Nicht verfügbar');assert.equal(e("fmt(null)"),'Nicht verfügbar');
const fixture={complete:true,commands:[{command:1100,channel:null,status:0,elements:[{tag:'dev_info',values:{digital_ch_cnt:'4'}},{tag:'disk1',values:{total_size:'100',free_size:'25',disk_type:'Testdisk'}}]},{command:1101,channel:null,status:0,elements:[{tag:'info1',values:{channel:'0',is_recording:'1',is_motion:'1',is_videolost:'0'}}]}],clock_samples:[]};
ctx.fixture=fixture;e('report=fixture;rows=[{channel:0,name:"Testkamera"}];cameraSelects();renderReceiver()');
assert(elements.diskData.children.some(v=>v.className==='meter'));
assert(elements.eventData.children.some(v=>v.className==='tablewrap'));
console.log('Konfiguration: Untermenü, Uhrzeitvergleich, fehlende Werte, HDD und Kanalstatus: OK');
