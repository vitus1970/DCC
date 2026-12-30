// Minimal DOM stub: test pure player logic, not actual browser/MSE decoding.
const fs=require('fs'),vm=require('vm'),assert=require('assert');
const code=fs.readFileSync(__dirname+'/player.html','utf8').split('<script>')[1].split('</script>')[0];
const elements={};
function element(id){return elements[id]??=( {value:'',hidden:true,style:{},textContent:'',addEventListener(){},replaceChildren(){},append(){},getContext(){return {drawImage(){}}},pause(){this.paused=true},play(){this.paused=false;return Promise.resolve()},load(){this.readyState=0},removeAttribute(){}} )}
const v=element('video');Object.assign(v,{readyState:2,videoWidth:1920,videoHeight:1080,currentTime:8,paused:false,buffered:{length:1,start:()=>0,end:()=>12}});
const ctx=vm.createContext({document:{getElementById:element,createElement:()=>element(Math.random())},window:{addEventListener(){}},setInterval(){},setTimeout,Date,Math,URL:{revokeObjectURL(){}},console});
vm.runInContext(code.slice(0,code.lastIndexOf('(async()=>')),ctx);
vm.runInContext("record={id:'rec',start:100,end:140};sessionRecord='rec';job='test';first=100;pos=108;mode='playing';last={pause_expired:false}",ctx);
assert.equal(vm.runInContext('inBuffer(105)',ctx),true);
assert.equal(v.currentTime,5);
assert.equal(vm.runInContext('inBuffer(125)',ctx),false);
assert.equal(v.currentTime,5);
vm.runInContext('freeze();releaseVideo()',ctx);
assert.equal(element('freeze').hidden,false);
assert.equal(element('still').hidden,false);
vm.runInContext('releaseVideo(true)',ctx);
assert.equal(element('freeze').hidden,true);
assert.equal(element('still').hidden,true);
console.log('Player-Logik: Puffersprung, externe Zielerkennung, Standbild bleibt beim Release, expliziter Stopp löscht Standbild: OK');
