const vm=require('vm'),fs=require('fs'),assert=require('assert');
const code=fs.readFileSync(__dirname+'/dcc_config.html','utf8').split('<script>')[1].split('</script>')[0];
const elements={};function element(){return {textContent:'',value:'',children:[],style:{},hidden:false,dataset:{},className:'',append(...a){this.children.push(...a)},replaceChildren(...a){this.children=a},setAttribute(){},get options(){return this.children}}}
const ids=['system','clock','disk','record','quality','events','cameras'];
const tabs=ids.map(id=>({...element(),dataset:{tab:id}}));
const fixture={csrf:'token',revision:'rev',write_enabled:true,clock:{receiver_wall_time:'2027-01-01T10:00:00',local_reference:'2027-01-01T10:00:01+01:00',offset_seconds:-1},ntp:{ntp_enable:1,interval:86400,tz_hour:1,tz_minute:0},ntp_server:'ntp.example.test',dst_profile:'candidate',dst:{dst_enable:1,begin_month:2,begin_week_index:4,begin_week_day:0,begin_hour:2,begin_minute:0,end_month:9,end_week_index:4,end_week_day:0,end_hour:3,end_minute:0}};
const requests=[];
const ctx=vm.createContext({document:{getElementById:id=>elements[id]??=element(),createElement:()=>element(),querySelectorAll:()=>tabs},window:{},location:{hash:'',pathname:'/configuration'},history:{replaceState(){}},Date,console,fetch:async(path,opts)=>{
 const body=opts?.body?JSON.parse(opts.body):null;requests.push({path,body});
 let data=fixture;
 if(path.endsWith('/audit'))data=[];
 if(path.endsWith('/preview'))data={token:'preview',change:{field:'interval',before:'86400',after:'604800'}};
 if(path.endsWith('/apply'))data={status:'saved',snapshot:{...fixture,ntp:{...fixture.ntp,interval:604800}}};
 return {ok:true,json:async()=>data};
}});
vm.runInContext(code.slice(0,code.lastIndexOf('renderReceiver();loadLayout();')),ctx);
(async()=>{assert.equal(requests.length,0);
 elements.timeField.value='interval';
 await elements.timeRead.onclick();assert.equal(elements.timeSelect.value,'86400');assert.equal(elements.timeEdit.hidden,false);
 elements.timeSelect.value='604800';await elements.timePreview.onclick();
 assert.equal(elements.timeApply.disabled,true);assert.equal(elements.timeConfirm.hidden,false);
 await elements.timeApply.onclick();assert(!requests.some(r=>r.path.endsWith('/apply')));
 elements.timeCancel.onclick();assert(elements.timeConfirm.hidden);
 await elements.timePreview.onclick();elements.timeChecked.checked=true;elements.timeChecked.onchange();
 assert.equal(elements.timeApply.disabled,false);
 await elements.timeApply.onclick();const writes=requests.filter(r=>r.path.endsWith('/apply'));assert.equal(writes.length,1);assert.deepEqual(writes[0].body,{token:'preview',confirmed:true,csrf:'token'});
 assert.equal(elements.timeSelect.value,'604800');assert(elements.timeStatus.textContent.includes('Gespeichert'));
 console.log('Zeitkonfiguration: kein automatischer Abruf, Vorschau, Abbruch, Bestätigung, Rücklesen: OK');
})().catch(e=>{console.error(e);process.exit(1)});
