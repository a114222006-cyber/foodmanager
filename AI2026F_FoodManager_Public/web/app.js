"use strict";
const $ = id => document.getElementById(id);
const esc = value => String(value ?? "").replace(/[&<>"']/g,ch=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[ch]));
const safeUrl = value => {try{const url=new URL(value);return ["http:","https:"].includes(url.protocol)?esc(url.href):"#";}catch{return "#";}};
const icons={apple:"🍎",egg:"🥚",lemon:"🍋",onion:"🧅",tomato:"🍅",spinach:"🥬",leaf_lettuce:"🥬",lettuce:"🥬",cabbage:"🥬",carrot:"🥕",cauliflower:"🥦",broccoli:"🥦",ground_meat:"🥩",whole_cut_meat:"🥩",banana:"🍌",pear:"🍐",avocado:"🥑",peach:"🍑",potato:"🥔",garlic:"🧄",rice:"🍚",tofu:"◈",noodles:"🍜"};
const navNames={dashboard:"總覽",inventory:"食材庫存",add:"食材登入",rules:"效期推論",menu:"料理規劃",preferences:"口味推薦",analytics:"浪費分析"};
let meta=null, current=null, recipeData=null, report=null, previewUrl=null, toastTimer=null;
const selectedItems=new Set();
let visibleItemIds=[], bulkDeleting=false;
const status=(item)=>item.remaining_days===null?"unknown":item.remaining_days<=0?"expired":item.remaining_days<3?"near":"normal";
const label=item=>item.compatibility_priority&&status(item)==="normal"?["相容性提醒","warm"]:({unknown:["資料不足","gray"],expired:["達估算期限","red"],near:["即期提醒","warm"],normal:["未達即期門檻","green"]}[status(item)]);
const icon=item=>icons[item.food_code]||"●";
const dayText=item=>item.remaining_days===null?"未知":item.remaining_days<0?"超過 "+Math.abs(item.remaining_days)+" 天":item.remaining_days+" 天";
const pill=(text,kind="gray")=>'<span class="pill '+kind+'">'+esc(text)+'</span>';
function notify(text,error=false){const el=$("toast");el.textContent=text;el.className="toast"+(error?" error":"");el.hidden=false;clearTimeout(toastTimer);toastTimer=setTimeout(()=>el.hidden=true,4400);}
async function api(path,body,method){
  const opts={method:method||(body===undefined?"GET":"POST")};
  if(body!==undefined){opts.headers={"Content-Type":"application/json"};opts.body=JSON.stringify(body);}
  const res=await fetch(path,opts);let payload;
  try{payload=await res.json();}catch{throw Error("伺服器回應異常（HTTP "+res.status+"）");}
  if(!res.ok)throw Error(payload.error||"請求失敗");
  return payload;
}
async function busy(button,fn){const prior=button.textContent;button.disabled=true;button.textContent="處理中…";try{await fn();}catch(error){notify(error.message,true);}finally{button.disabled=false;button.textContent=prior;}}
function go(page){
  if(!(page in navNames))return;
  if(page==="add"&&!$("edit-id").value)clearForm();
  document.querySelectorAll(".page").forEach(x=>x.classList.toggle("active",x.id===page));
  document.querySelectorAll(".nav").forEach(x=>{x.classList.toggle("active",x.dataset.target===page);if(x.dataset.target===page)x.setAttribute("aria-current","page");else x.removeAttribute("aria-current");});
  $("crumb").textContent=navNames[page];
  if(page==="analytics")refreshAnalytics();
  window.scrollTo(0,0);
}
function metric(title,n,sub,symbol){return '<div class="metric"><div class="metric-label"><span>'+esc(title)+'</span><span class="metric-icon">'+esc(symbol)+'</span></div><strong>'+esc(n)+'</strong><small>'+esc(sub)+'</small></div>';}
function module(name,desc,state,kind){return '<div class="module"><strong>'+esc(name)+'</strong>'+pill(state,kind)+'<p>'+esc(desc)+'</p></div>';}
function renderModules(){
  const svm=meta.svm_model_present?(meta.svm_dependencies?["已接入・待實測","green"]:["模型存在・缺套件","warm"]):["缺模型檔","warm"];
  const m=[
    ["Rule Base",meta.rule_count+" 條專家知識規則","已串接","green"],
    ["Logic Reasoning","依序輸出 Match / Fire Log","已串接","green"],
    ["Searching","A* / Greedy / BFS / UCS","已串接","green"],
    ["SVM","照片分類、人工確認後登入",...svm],
    ["KNN","食譜近鄰推薦","待組員模型","gray"],
    ["Decision Tree","模擬口味偏好分類",...(meta.decision_tree_ready?["已串接","green"]:["缺套件或資料","warm"])],
    ["K-means","浪費模式分群","待組員模型","gray"],
    ["Linear Regression","消耗速度與採買建議","待組員模型","gray"]
  ];
  $("module-summary").innerHTML=[...m.slice(0,4),m[5]].map(x=>module(...x)).join("");
  $("analytics-modules").innerHTML=m.slice(3).map(x=>module(...x)).join("");
}
function applyReasoning(r,changed=true){
  current=r;
  $("today").textContent="推論日期："+r.as_of;
  const n=r.items.filter(x=>x.source==="demo").length;
  const source=n===0?"本機庫存":n===r.items.length?"示範庫存":"示範＋手動庫存";
  $("source-badge").textContent=source;$("source-badge").className="pill "+(n?"warm":"green");
  renderDashboard();renderInventory();renderReasoning();
  if(changed&&report){report=null;$("search-results").innerHTML='<article class="panel empty"><h2>庫存已更新</h2><p>請重新執行搜尋，以最新庫存規劃。</p></article>';}
}
function renderDashboard(){
  const items=current.items, near=items.filter(x=>status(x)==="near"), expired=items.filter(x=>status(x)==="expired"),unknown=items.filter(x=>status(x)==="unknown");
  $("metrics").innerHTML=metric("庫存批次",items.length,"依實際批次計算","▤")+metric("即期提醒",near.length,"估算剩餘 1–2 天","◷")+metric("期限待確認",unknown.length,"資料不足／規則未涵蓋","?")+metric("已達估算期限",expired.length,"需依真實食品安全確認","!");
  const prioritised=items.filter(x=>status(x)!=="normal"||x.compatibility_priority).sort((a,b)=>(a.remaining_days??999999)-(b.remaining_days??999999));
  $("priority-list").innerHTML=prioritised.length?prioritised.slice(0,6).map(x=>{const [name,kind]=label(x);return '<div class="priority-row"><span class="food-icon">'+icon(x)+'</span><div><strong>'+esc(x.food)+'</strong><small>'+esc(x.compartment)+' · '+esc(x.quantity+x.unit)+(x.compatibility_priority?" · 分格提醒":"")+'</small></div>'+pill(x.remaining_days===null?"待確認":dayText(x),kind)+'</div>';}).join(""):'<div class="compact-empty">目前沒有優先處理提醒。</div>';
  $("storage-summary").innerHTML=meta.compartments.map(c=>{const count=items.filter(x=>x.compartment===c).length;return '<div class="storage-row"><div class="label"><span>'+esc(c)+'</span><span>'+count+' 批次</span></div><div class="track"><div class="fill" style="width:'+Math.round(100*count/(items.length||1))+'%"></div></div></div>';}).join("");
}
function renderInventory(){
  if(!current)return;
  const q=$("inventory-search").value.trim().toLowerCase(),s=$("inventory-filter").value,c=$("compartment-filter").value;
  const items=current.items.filter(i=>(i.food+" "+i.id+" "+i.food_code).toLowerCase().includes(q)&&(s==="all"||status(i)===s)&&(c==="all"||i.compartment===c));
  visibleItemIds=items.map(x=>x.id);
  // 選取篩選後仍顯示的批次；不會刪到隱藏列。
  const visible=new Set(visibleItemIds);
  for(const id of selectedItems)if(!visible.has(id))selectedItems.delete(id);
  $("inventory-count").textContent=items.length+" 筆";
  $("inventory-body").innerHTML=items.map(x=>{const [name,kind]=label(x);return '<tr><td><input type="checkbox" data-select-item="'+esc(x.id)+'" aria-label="勾選 '+esc(x.food)+' '+esc(x.id)+'"'+(selectedItems.has(x.id)?' checked':'')+(bulkDeleting?' disabled':'')+'></td><td><div class="table-food"><span class="food-icon">'+icon(x)+'</span><div><strong>'+esc(x.food)+'</strong><small class="batch">'+esc(x.id)+(x.source==="demo"?" · 示範":"")+'</small><small class="batch">'+esc(meta?.processing_categories?.[x.processing_state]||"加工狀態未確認")+'</small></div></div></td><td>'+esc(x.quantity+x.unit)+'</td><td>'+esc(x.compartment)+'</td><td>'+esc(x.stored_on||"未知")+'</td><td><b>'+esc(dayText(x))+'</b></td><td>'+pill(name,kind)+(x.warnings.length?'<small class="muted" style="display:block">分格提醒 '+x.warnings.length+' 條</small>':'')+'</td><td><div class="table-buttons"><button class="button ghost small" data-edit="'+esc(x.id)+'">編輯</button><button class="button danger small" data-delete="'+esc(x.id)+'">刪除</button></div></td></tr>';}).join("")||'<tr><td colspan="8" class="compact-empty">沒有符合條件的食材，請新增食材或調整篩選。</td></tr>';
  syncSelection();
}
function syncSelection(){
  $("selection-count").textContent="已勾選 "+selectedItems.size+" 筆";
  const all=$("select-all-items");
  all.checked=visibleItemIds.length>0&&visibleItemIds.every(id=>selectedItems.has(id));
  all.indeterminate=selectedItems.size>0&&!all.checked;
  all.disabled=bulkDeleting||visibleItemIds.length===0;
  $("bulk-delete").disabled=bulkDeleting||selectedItems.size===0;
}
function renderReasoning(){
  $("reason-metrics").innerHTML=metric("Knowledge Bank",current.rules_in_bank,"獨立專家規則","◇")+metric("Match 回合",current.match_rounds,"每次 Fire 後重新比對","↻")+metric("Fire 次數",current.fire_count,"實際規則觸發","⚡");
  const goal=current.stop_reason==="goal_reached";
  $("stop-reason").className="pill "+(goal?"green":"warm");$("stop-reason").textContent=goal?"目標達成":"規則探索結束";
  $("fire-log").innerHTML=current.fire_log.map(f=>{
    const names=f.target.map(id=>f.before[id].food).join("、");
    const conclusion=f.conclusion.action==="set_shelf_life"?"保存估算 "+f.conclusion.shelf_life_days+" 天；剩餘 "+(f.conclusion.remaining_days??"未知")+" 天":f.conclusion.message;
    return '<div class="fire-card"><div class="fire-title">'+pill("Step "+f.step,"green")+'<strong>Fire '+esc(f.rule_id)+' · '+esc(names)+'</strong>'+pill(f.category)+'</div><p>'+esc(conclusion)+'</p><p class="muted">'+esc(f.source_note)+'</p>'+f.sources.map(s=>'<a class="source-link" href="'+safeUrl(s.url)+'" target="_blank" rel="noopener noreferrer">['+esc(s.id)+'] '+esc(s.title)+' ↗</a>').join("")+'<details><summary>查看匹配事實、執行前後與 THEN</summary><pre>'+esc(JSON.stringify({matched_facts:f.matched_facts,before:f.before,conclusion:f.conclusion,after:f.after},null,2))+'</pre></details></div>';
  }).join("")||'<div class="compact-empty">沒有規則被觸發。請新增或確認食材資料。</div>';
  if(current.unresolved_ids.length)$("fire-log").insertAdjacentHTML("beforeend",'<p class="notice warn">資料不足／無法推論：'+esc(current.unresolved_ids.join("、"))+'。不自行補答案。</p>');
}
function updateFormDetail(preferred="unknown"){
  const category=$("processing-state").value;
  const forms=meta?.category_forms?.[category]||[];
  $("form-state").innerHTML='<option value="unknown">待確認</option>'+forms.map(k=>'<option value="'+esc(k)+'">'+esc(meta.forms[k])+'</option>').join("");
  $("form-state").value=forms.includes(preferred)?preferred:"unknown";
  $("form-detail-field").hidden=forms.length===0;
}
function clearForm(){
  $("item-form").reset();$("edit-id").value="";$("add-title").textContent="新增食材";$("save-item").textContent="儲存並推論";$("stored-on").value=meta?.date||"";$("unit").value="份";$("quantity").value="1";$("processing-state").value="";updateFormDetail();$("proper").value="unknown";$("temperature").value="";
  $("scan-result").hidden=true;$("barcode-result").textContent="";$("barcode-query").value="";$("photo").value="";$("photo-preview").hidden=true;if(previewUrl){URL.revokeObjectURL(previewUrl);previewUrl=null;}
}
function fillFood(food){
  $("food").value=food;
  updateUnit();
  $("processing-state").value="";updateFormDetail();
}
function updateUnit(){
  const q=$("food").value.trim().toLowerCase();
  const x=meta?.foods.find(f=>f.code.toLowerCase()===q||f.name.toLowerCase()===q);
  if(x)$("unit").value=x.unit;
}
function editItem(id){
  const x=current.items.find(i=>i.id===id);if(!x)return;
  clearForm();$("edit-id").value=x.id;$("add-title").textContent="編輯食材";$("save-item").textContent="儲存修改並推論";
  $("food").value=x.food;$("quantity").value=x.quantity;$("unit").value=x.unit;$("processing-state").value=meta.processing_categories[x.processing_state]?x.processing_state:"";updateFormDetail(x.form);$("compartment").value=x.compartment;$("stored-on").value=x.stored_on||meta.date;$("temperature").value=x.temperature_c??"";$("proper").value=x.proper_storage===true?"yes":x.proper_storage===false?"no":"unknown";$("item-barcode").value=x.barcode||"";go("add");
}
async function reset(mode,button){
  if(!window.confirm(mode==="demo"?"會取代現有本機庫存，載入 10 筆示範食材。確定？":"會清空本機庫存。確定？"))return;
  await busy(button,async()=>{const r=await api("/api/reset",{mode});selectedItems.clear();applyReasoning(r);clearForm();go("dashboard");notify(mode==="demo"?"已載入示範庫存":"已清空本機庫存");});
}
const quantities=(rows)=>rows.length?rows.map(x=>esc((x.food||meta.foods.find(f=>f.code===x.food_code)?.name||x.food_code)+" "+x.quantity+x.unit)).join("、"):"無";
function renderSearch(r){
  report=r;
  const best=r.results.find(x=>x.algorithm==="A*");
  const h=r.initial_heuristics;
  const filtered=r.excluded_inventory.map(x=>esc(x.food)+": "+esc(x.reason)).join("；");
  const resultCards=best.status==="ok"?
  '<article class="panel"><div class="panel-head"><div><span class="eyebrow">A* RECOMMENDATION</span><h2>搜尋結果 · 最低模擬成本</h2></div>'+pill("總成本 "+best.total_cost,"green")+'</div><div class="menu-grid">'+best.menu.map(d=>'<div class="menu-card"><span class="eyebrow">DAY 0'+d.day+'</span><h3>'+esc(d.name)+'</h3><p><b>使用庫存</b><br>'+quantities(d.used)+'</p><p><b>補買</b><br>'+quantities(d.purchased)+'（'+d.purchase_cost+'）</p><p><b>到期浪費估算</b><br>'+quantities(d.wasted)+'（'+d.waste_cost+'）</p></div>').join("")+'</div><p class="hint">仍未達估算期限的剩餘庫存：'+quantities(best.remaining_inventory)+'</p></article>':'<article class="panel empty"><h2>無可行菜單</h2><p>請調整食譜數量、補買設定，或確認期限與庫存。</p></article>';
  $("search-results").innerHTML=resultCards+'<article class="panel"><div class="panel-head"><div><h2>搜尋演算法比較</h2><p class="muted">模擬權重：補買 '+r.config.purchase_weight+' / 浪費 '+r.config.waste_weight+'；非實際金額。</p></div>'+pill(r.optimal_baseline_agreement?"最佳成本基準一致":"基準不一致",r.optimal_baseline_agreement?"green":"red")+'</div><div class="table-scroll"><table><thead><tr><th>演算法</th><th>總成本</th><th>補買</th><th>浪費</th><th>展開</th><th>目標</th><th>時間 ms</th></tr></thead><tbody>'+r.results.map(x=>'<tr><td><b>'+esc(x.algorithm)+'</b></td><td>'+esc(x.total_cost??"無解")+'</td><td>'+esc(x.purchase_cost??"—")+'</td><td>'+esc(x.waste_cost??"—")+'</td><td>'+x.expanded_nodes+'</td><td>'+x.goal_nodes+'</td><td>'+x.elapsed_ms+'</td></tr>').join("")+'</tbody></table></div><p class="hint">初始 H1（不可挽救浪費）='+h.H1+' · H2（急迫度）='+h.H2+' · H3（最低補買）='+h.H3+'。A* 不使用 H2；BFS 完整列舉，Greedy 不保證最佳。</p>'+(filtered?'<div class="notice warn">排除庫存：'+filtered+'</div>':'')+'<div class="hint">符合食譜數：'+r.eligible_recipe_count+'｜有效庫存批次：'+r.eligible_batch_count+'｜排除食譜數：'+r.excluded_recipes.length+'</div></article>';
}
async function refreshAnalytics(){
  try{const a=await api("/api/analytics");
    $("analytics-summary").innerHTML=Object.entries(a.source_counts).map(([s,n])=>pill((s==="simulated"?"模擬資料":s)+" · "+n+" 筆","warm")).join(" ");
    $("analytics-chart").innerHTML=a.groups.map(g=>'<div class="bar-row"><span>'+esc(g.food)+'</span><div class="track"><div class="fill" style="width:'+Math.max(0,Math.min(100,g.rate??0))+'%"></div></div><span class="right">'+esc(g.rate??"未知")+'%</span></div>').join("")||'<div class="compact-empty">尚無浪費紀錄。</div>';
    $("analytics-notice").textContent=a.notice+"。圖中比率為各食材紀錄的浪費量 / 購買量。";
  }catch(e){notify(e.message,true);}
}
function splitList(s){return s.split(/[,，、\s]+/).map(x=>x.trim()).filter(Boolean);}
async function barcodeLookup(code){
  const b=await api("/api/barcode/lookup",{barcode:code});
  $("item-barcode").value=b.code;$("barcode-query").value=b.code;
  if(b.found){fillFood(b.record.food);$("barcode-result").textContent="本機對應："+b.record.food+"；請確認食材資料。";}
  else $("barcode-result").textContent="本機尚無此商品。可手動填名稱，並儲存條碼對應。";
}
async function scan(mode,button){
  await busy(button,async()=>{
    const file=$("photo").files[0];if(!file)throw Error("先選擇照片");
    if(file.size>7*1024*1024)throw Error("照片須為 7MB 以內");
    const encoded=await new Promise((resolve,reject)=>{const r=new FileReader();r.onload=()=>resolve(String(r.result).split(",")[1]);r.onerror=reject;r.readAsDataURL(file);});
    const response=await api("/api/scan",{mode,image:encoded});
    const box=$("scan-result");box.hidden=false;box.className="notice";
    if(mode==="food"){
      fillFood(response.food);box.textContent="SVM 預測："+response.food+"。"+response.notice;
    }else if(!response.codes.length){box.textContent="沒有辨識出條碼，請重新拍攝或手動輸入。";}
    else {box.innerHTML='<b>辨識到 '+response.codes.length+' 個條碼</b><div>'+response.codes.map(c=>'<button type="button" class="button ghost small" data-barcode="'+esc(c.code)+'">'+esc(c.code)+(c.found?" · "+esc(c.record.food):" · 未知")+'</button>').join(" ")+'</div><p class="hint">點選欲使用的條碼。</p>';}
  });
}
document.addEventListener("click",async e=>{
  const bt=e.target.closest("button");
  if(!bt)return;
  if(bt.dataset.target){if(bt.dataset.target==="add")clearForm();go(bt.dataset.target);}
  if(bt.dataset.go){if(bt.dataset.go==="add")clearForm();go(bt.dataset.go);}
  if(bt.dataset.edit)editItem(bt.dataset.edit);
  if(bt.dataset.delete && confirm("確定刪除這個庫存批次？")){
    await busy(bt,async()=>{applyReasoning(await api("/api/items/"+encodeURIComponent(bt.dataset.delete),undefined,"DELETE"));notify("已刪除食材");});
  }
  if(bt.dataset.barcode)await busy(bt,()=>barcodeLookup(bt.dataset.barcode));
});
$("inventory-search").addEventListener("input",renderInventory);
$("inventory-filter").addEventListener("change",renderInventory);
$("compartment-filter").addEventListener("change",renderInventory);
$("food").addEventListener("change",()=>{updateUnit();updateFormDetail();});
$("processing-state").addEventListener("change",()=>updateFormDetail());
$("inventory-body").addEventListener("change",e=>{
  const box=e.target;
  if(!box.matches("input[data-select-item]")||bulkDeleting)return;
  const id=box.dataset.selectItem;
  if(box.checked)selectedItems.add(id);else selectedItems.delete(id);
  syncSelection();
});
$("select-all-items").addEventListener("change",e=>{
  if(bulkDeleting)return;
  for(const id of visibleItemIds){if(e.target.checked)selectedItems.add(id);else selectedItems.delete(id);}
  renderInventory();
});
$("bulk-delete").addEventListener("click",async()=>{
  if(bulkDeleting||!selectedItems.size)return;
  const ids=Array.from(selectedItems);
  const names=current.items.filter(x=>selectedItems.has(x.id)).slice(0,5).map(x=>x.food+"（"+x.id+"）");
  if(!confirm("確定刪除已勾選的 "+ids.length+" 筆食材？\n"+names.join("、")+(ids.length>5?" 等":"")))return;
  bulkDeleting=true;renderInventory();
  try{
    const r=await api("/api/items/bulk-delete",{ids});
    selectedItems.clear();applyReasoning(r);notify("已刪除 "+ids.length+" 筆食材");
  }catch(error){notify(error.message,true);}
  finally{bulkDeleting=false;renderInventory();}
});
$("cancel-edit").addEventListener("click",clearForm);
$("load-demo").addEventListener("click",e=>reset("demo",e.currentTarget));
$("clear-demo").addEventListener("click",e=>reset("empty",e.currentTarget));
$("item-form").addEventListener("submit",async e=>{
  e.preventDefault();
  const raw={food:$("food").value,quantity:Number($("quantity").value),unit:$("unit").value,form:$("form-state").value,processing_state:$("processing-state").value,compartment:$("compartment").value,stored_on:$("stored-on").value,temperature_c:$("temperature").value===""?null:Number($("temperature").value),proper_storage:$("proper").value==="unknown"?null:$("proper").value==="yes",barcode:$("item-barcode").value.trim()};
  const id=$("edit-id").value;
  await busy($("save-item"),async()=>{applyReasoning(await api(id?"/api/items/"+encodeURIComponent(id):"/api/items",raw,id?"PUT":"POST"));clearForm();go("inventory");notify("食材已儲存，效期推論已更新");});
});
$("photo").addEventListener("change",()=>{
  if(previewUrl)URL.revokeObjectURL(previewUrl);
  const f=$("photo").files[0];
  if(f){previewUrl=URL.createObjectURL(f);$("photo-preview").src=previewUrl;$("photo-preview").hidden=false;}else $("photo-preview").hidden=true;
  $("scan-result").hidden=true;
});
$("scan-food").addEventListener("click",e=>scan("food",e.currentTarget));
$("scan-barcode").addEventListener("click",e=>scan("barcode",e.currentTarget));
$("lookup-barcode").addEventListener("click",e=>busy(e.currentTarget,()=>barcodeLookup($("barcode-query").value)));
$("save-barcode").addEventListener("click",e=>busy(e.currentTarget,async()=>{
  const code=$("barcode-query").value.trim()||$("item-barcode").value.trim();
  const prior=await api("/api/barcode/lookup",{barcode:code});
  if(prior.found&&!confirm("此條碼已有對應："+prior.record.food+"。要更新嗎？"))return;
  await api("/api/barcode/save",{barcode:code,food:$("food").value});
  await barcodeLookup(code);notify("已儲存本機條碼對應");
}));
$("rerun").addEventListener("click",e=>busy(e.currentTarget,async()=>{applyReasoning(await api("/api/reason",{}));notify("推論完成");}));
$("toggle-bank").addEventListener("click",async e=>{const button=e.currentTarget;await busy(button,async()=>{
  const panel=$("bank-detail");if(!panel.hidden){panel.hidden=true;return;}
  const b=await api("/api/rules");panel.innerHTML=b.rules.map(r=>'<details class="rule-row"><summary>'+esc(r.rule_id)+' · '+esc(r.category)+' · '+esc(r.source_note)+'</summary><pre>'+esc(JSON.stringify({IF:r.conditions,THEN:r.conclusion},null,2))+'</pre>'+r.source_id.map(id=>'<a class="source-link" href="'+safeUrl(b.sources[id]?.url)+'" target="_blank" rel="noopener noreferrer">['+esc(id)+'] '+esc(b.sources[id]?.title)+' ↗</a>').join("")+'</details>').join("");panel.hidden=false;
});button.textContent=$("bank-detail").hidden?"展開規則庫":"收合規則庫";button.setAttribute("aria-expanded",String(!$("bank-detail").hidden));});
$("search-form").addEventListener("submit",async e=>{
  e.preventDefault();await busy($("run-search"),async()=>{
    const diet=$("diet").value;
    const r=await api("/api/search",{days:Number($("days").value),allow_purchase:$("allow-purchase").value==="yes",avoid_allergens:splitList($("allergens").value),required_tags:diet?[diet]:[],excluded_food_codes:splitList($("excluded-food").value)});
    renderSearch(r);notify("搜尋比較完成");
  });
});
$("toggle-recipes").addEventListener("click",async e=>{const button=e.currentTarget;await busy(button,async()=>{
  const panel=$("recipe-detail");if(!panel.hidden){panel.hidden=true;return;}
  recipeData=await api("/api/recipes");
  panel.innerHTML=recipeData.recipes.map(r=>'<div class="recipe-card"><strong>'+esc(r.recipe_id)+" · "+esc(r.name)+'</strong><span>'+r.ingredients.map(i=>esc((recipeData.unit_catalog[i.food_code]?.name||i.food_code)+" "+i.quantity+i.unit)).join("、")+'</span><span>標籤：'+esc(r.tags.join("、")||"無")+'｜過敏原：'+esc(r.allergens.join("、")||"資料標籤未列")+'</span></div>').join("");panel.hidden=false;
});button.textContent=$("recipe-detail").hidden?"檢視食譜":"收合食譜";button.setAttribute("aria-expanded",String(!$("recipe-detail").hidden));});
function renderTaste(r){
  const liked=r.results.filter(x=>x.predicted_liked).length;
  const metrics='<div class="metrics three">'+metric("可評估食譜",r.results.length,"共 "+r.total_recipes+" 道","☰")+metric("預測可能喜歡",liked,"模型分類為 1","♥")+metric("訓練資料",r.training_rows,r.simulated_users+" 位模擬使用者","▤")+'</div>';
  const rows=r.results.map(x=>'<tr><td><b>'+esc(x.name)+'</b><div class="muted">'+esc(x.recipe_id)+'</div></td><td>'+esc(x.cuisine)+' · '+esc(x.cooking_method)+'</td><td>'+esc(["不辣","微辣","辣"][x.spice_level]||"未知")+'</td><td>'+pill(x.predicted_liked?"可能喜歡":"可能不喜歡",x.predicted_liked?"green":"gray")+'</td><td>'+esc(x.like_score.toFixed(1))+'%</td><td><a href="'+safeUrl(x.source_url)+'" target="_blank" rel="noopener noreferrer">食譜來源</a></td></tr>').join("");
  const evaluation=r.evaluation.length?'<article class="panel"><h2>決策樹模型評估</h2><p class="muted">依模擬使用者分組的 5 折交叉驗證（max_depth='+r.max_depth+'）；各折測試資料相同。以下為平均值，不是個人口味預測的準確率。</p><div class="table-scroll"><table><thead><tr><th>資料</th><th>Accuracy</th><th>Precision</th><th>Recall</th><th>平均訓練筆數</th></tr></thead><tbody>'+r.evaluation.map(x=>'<tr><td>'+esc(x.data)+'</td><td>'+esc(x.accuracy.toFixed(3))+'</td><td>'+esc(x.precision.toFixed(3))+'</td><td>'+esc(x.recall.toFixed(3))+'</td><td>'+esc(x.n_train)+'</td></tr>').join("")+'</tbody></table></div><p class="hint">原始資料刻意加入缺值、別名與不同標籤，前處理效果主要用來展示流程。</p></article>':'';
  $("taste-results").innerHTML=metrics+'<article class="panel"><div class="panel-head"><div><h2>口味分類結果</h2><p class="muted">依模型喜歡分數排序</p></div>'+pill("深度 "+r.max_depth,"green")+'</div><div class="table-scroll"><table><thead><tr><th>食譜</th><th>料理類型 / 方式</th><th>辣度</th><th>預測類別</th><th>喜歡分數</th><th>來源</th></tr></thead><tbody>'+rows+'</tbody></table></div><p class="hint">'+esc(r.notice)+'</p></article>'+evaluation;
}
$("taste-form").addEventListener("submit",async e=>{
  e.preventDefault();
  $("taste-results").innerHTML='<article class="panel empty"><p>正在進行決策樹分類…</p></article>';
  await busy($("run-tree"),async()=>{
    try{
      const result=await api("/api/decision-tree",{
        user_spice_tolerance:Number($("taste-spice").value),
        user_vegetarian:Number($("taste-vegetarian").value),
        user_fav_cuisine:$("taste-cuisine").value,
        user_sweet_lover:Number($("taste-sweet").value)
      });
      renderTaste(result);notify("決策樹預測完成");
    }catch(error){
      $("taste-results").innerHTML='<article class="panel empty"><h2>預測未完成</h2><p>'+esc(error.message)+'</p></article>';
      throw error;
    }
  });
});
async function init(){
  try{
    meta=await api("/api/meta");
    $("food-options").innerHTML=meta.foods.map(f=>'<option value="'+esc(f.name)+'">'+esc(f.code)+'</option>').join("");
    $("processing-state").innerHTML='<option value="" disabled>請選擇加工狀態</option>'+Object.entries(meta.processing_categories).map(([k,v])=>'<option value="'+esc(k)+'">'+esc(v)+'</option>').join("");
    updateFormDetail();
    $("compartment").innerHTML=meta.compartments.map(x=>'<option>'+esc(x)+'</option>').join("");
    $("compartment-filter").insertAdjacentHTML("beforeend",meta.compartments.map(x=>'<option>'+esc(x)+'</option>').join(""));
    $("recipe-note").textContent=meta.recipe_note;
    $("recipe-count").textContent=meta.recipe_count+" 道食譜，資料來源依 JSON 標示。";
    $("scan-status").textContent=(meta.svm_dependencies&&meta.svm_model_present?"SVM 套件與模型檔存在；仍需確認版本相容。":"SVM 模型或依賴尚未就緒；仍可使用手動登入。")+(meta.barcode_dependencies?" 條碼套件存在，仍需 ZBar。":" 條碼影像辨識需要 pyzbar、Pillow 與 ZBar。");
    $("tree-status").textContent=meta.decision_tree_ready?"模型資料已備妥":"缺少套件或資料";
    $("tree-status").className="pill "+(meta.decision_tree_ready?"green":"warm");
    $("run-tree").disabled=!meta.decision_tree_ready;
    clearForm();renderModules();applyReasoning(await api("/api/inventory"),false);
  }catch(e){$("fatal").hidden=false;$("fatal").textContent="無法連線本機 API："+e.message+"。請確認終端機仍在執行 app.py。";}
}
init();
