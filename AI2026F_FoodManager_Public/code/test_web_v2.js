// Node-based DOM/Canvas contract tests. Browser decoding and Canvas rendering are mocked.
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const vm=require('node:vm');
const root=path.resolve(__dirname,'..');
const html=fs.readFileSync(path.join(root,'web/index.html'),'utf8');
const source=fs.readFileSync(path.join(root,'web/app.js'),'utf8');
const ids=new Map([...html.matchAll(/\bid="([^"]+)"/g)].map(m=>[m[1],{
 value:'',innerHTML:'',textContent:'',disabled:false,hidden:false,
 addEventListener(){},reset(){},insertAdjacentHTML(){},classList:{toggle(){}}
}]));
let dims={width:6000,height:4000};
let canvasCount=0, bitmapClosed=0;
const sandbox={
 Blob,URL,Uint8Array,console, Math, setTimeout, clearTimeout,
 document:{getElementById:id=>ids.get(id)||null,addEventListener(){},createElement(tag){
  assert.equal(tag,'canvas');canvasCount++;
  return {width:0,height:0,getContext(){return {fillRect(){},drawImage(){}}},
          toBlob(cb){cb(new Blob([new Uint8Array([255,216,255,217])],{type:"image/jpeg"}));}};
 }},
 createImageBitmap:async blob=>({...dims,close(){bitmapClosed++;}}),
};
vm.createContext(sandbox);
vm.runInContext(source.replace(/\binit\(\);\s*$/,''),sandbox);
vm.runInContext(`
meta={foods:[{code:"apple",name:"蘋果",unit:"顆"},{code:"egg",name:"雞蛋",unit:"顆"}],
food_aliases:{"蘋果":"apple","雞蛋":"egg","apple":"apple","egg":"egg"},
food_state_options:{apple:[{value:"fresh_whole",label:"完整未切"},{value:"fresh_cut",label:"已切開"},{value:"unknown",label:"其他／不確定"}],egg:[{value:"raw_shell",label:"帶殼生雞蛋"},{value:"hard_boiled",label:"全熟水煮蛋"},{value:"unknown",label:"其他／不確定"}]},
default_food_state_options:[{value:"unknown",label:"其他／不確定"}]};
`,sandbox);
(async()=>{
 const field=ids.get('food'), state=ids.get('food-state');
 field.value='蘋果';vm.runInContext('updateFoodState()',sandbox);
 assert.match(state.innerHTML,/fresh_whole/);assert.doesNotMatch(state.innerHTML,/raw_shell|ripening|ripe_tomato_whole/);
 field.value='egg';vm.runInContext('updateFoodState("fresh_cut")',sandbox);
 assert.match(state.innerHTML,/raw_shell/);assert.doesNotMatch(state.innerHTML,/fresh_cut/);assert.equal(state.value,'');
 field.value='蝦仁';vm.runInContext('updateFoodState()',sandbox);assert.match(state.innerHTML,/unknown/);
 field.value='';vm.runInContext('updateFoodState()',sandbox);assert.equal(state.disabled,true);
 console.log('PASS food-specific options, aliases, reset, missing elements');
 const jpg = new Blob([new Uint8Array([255,216,255,0,1,2,3])],{type:'application/octet-stream'});
 Object.defineProperty(jpg,'name',{value:'PHOTO.JPG'});
 const result=await vm.runInContext('preparePhoto',sandbox)(jpg,{max_image_bytes:7*1024*1024,max_image_pixels:16000000});
 assert.equal(result.resized,true);assert(result.width*result.height<=16000000);assert(canvasCount>=1);assert.equal(bitmapClosed,1);
 dims={width:800,height:600};
 const result2=await vm.runInContext('preparePhoto',sandbox)(jpg,{max_image_bytes:7*1024*1024,max_image_pixels:16000000});
 assert.equal(result2.resized,false);assert.equal(result2.blob.type,'image/jpeg');
 await assert.rejects(vm.runInContext('preparePhoto',sandbox)(new Blob(['wrong file']),{}),/照片內容不是/);
 console.log('PASS JPEG magic bytes, .JPG independent of MIME, 24MP resize branch, small photo preservation, invalid header rejection');
 // A low-pixel but oversized file must also enter resize.
 const big=new Blob([new Uint8Array([255,216,255]),new Uint8Array(8*1024*1024)]);
 const result3=await vm.runInContext('preparePhoto',sandbox)(big,{max_image_bytes:7*1024*1024,max_image_pixels:16000000});
 assert.equal(result3.resized,true);assert(result3.blob.size<=7*1024*1024);
 console.log('PASS oversized byte limit branch');
})().catch(e=>{console.error(e);process.exit(1)});
