// FoodManager 前端：導覽、庫存、推論、搜尋與非深度學習 JSON API 互動。
// 動態輸入皆先逸出，網址只接受 HTTP(S)；不將模型結果當食品安全判定。
"use strict";
const $ = id => document.getElementById(id);
const esc = value => String(value ?? "").replace(/[&<>"']/g,ch=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[ch]));
const safeUrl = value => {try{const url=new URL(value);return ["http:","https:"].includes(url.protocol)?esc(url.href):"#";}catch{return "#";}};
const icons={apple:"🍎",egg:"🥚",lemon:"🍋",onion:"🧅",tomato:"🍅",spinach:"🥬",leaf_lettuce:"🥬",lettuce:"🥬",cabbage:"🥬",carrot:"🥕",cauliflower:"🥦",broccoli:"🥦",ground_meat:"🥩",whole_cut_meat:"🥩",banana:"🍌",pear:"🍐",avocado:"🥑",peach:"🍑",potato:"🥔",garlic:"🧄",rice:"🍚",tofu:"◈",noodles:"🍜"};
const navNames={dashboard:"總覽",inventory:"食材庫存",add:"食材登入",rules:"效期推論",menu:"料理規劃",preferences:"口味推薦",analytics:"浪費分析"};
let meta=null, current=null, recipeData=null, report=null, toastTimer=null;
let photoJob=null, photoGeneration=0;
const selectedItems=new Set();
let visibleItemIds=[], bulkDeleting=false;
const status=(item)=>item.remaining_days===null?"unknown":item.remaining_days<=0?"expired":item.remaining_days<3?"near":"normal";
const label=item=>item.compatibility_priority&&status(item)==="normal"?["相容性提醒","warm"]:({unknown:["資料不足","gray"],expired:["達估算期限","red"],near:["即期提醒","warm"],normal:["未達即期門檻","green"]}[status(item)]);
const icon=item=>icons[item.food_code]||"●";
const dayText=item=>item.remaining_days===null?"未知":item.remaining_days<0?"超過 "+Math.abs(item.remaining_days)+" 天":item.remaining_days+" 天";
const pill=(text,kind="gray")=>'<span class="pill '+kind+'">'+esc(text)+'</span>';
// 顯示短暫成功或錯誤提示。
function notify(text,error=false){const el=$("toast");el.textContent=text;el.className="toast"+(error?" error":"");el.hidden=false;clearTimeout(toastTimer);toastTimer=setTimeout(()=>el.hidden=true,4400);}
// 送出同來源 JSON HTTP 請求，將錯誤回應轉為例外。
async function api(path,body,method){
  const opts={method:method||(body===undefined?"GET":"POST")};
  if(body!==undefined){opts.headers={"Content-Type":"application/json"};opts.body=JSON.stringify(body);}
  const res=await fetch(path,opts);let payload;
  try{payload=await res.json();}catch{throw Error("伺服器回應異常（HTTP "+res.status+"）");}
  // 保留 HTTP 狀態與結構化回應，讓條碼衝突可進行確認而非直接覆蓋。
  if(!res.ok){const error=Error(payload.error||"請求失敗");error.status=res.status;error.payload=payload;throw error;}
  return payload;
}
// 執行請求期間鎖定按鈕，避免重複送出；完成後恢復。
async function busy(button,fn){const prior=button.textContent;button.disabled=true;button.textContent="處理中…";try{await fn();}catch(error){notify(error.message,true);}finally{button.disabled=false;button.textContent=prior;}}
// 切換功能頁面與導覽狀態，選到浪費分析時更新統計。
function go(page){
  if(!(page in navNames))return;
  if(page==="add"&&!$("edit-id").value)clearForm();
  document.querySelectorAll(".page").forEach(x=>x.classList.toggle("active",x.id===page));
  document.querySelectorAll(".nav").forEach(x=>{x.classList.toggle("active",x.dataset.target===page);if(x.dataset.target===page)x.setAttribute("aria-current","page");else x.removeAttribute("aria-current");});
  $("crumb").textContent=navNames[page];
  if(page==="analytics")refreshAnalytics();
  window.scrollTo(0,0);
}
// 建立總覽指標卡，對所有內容進行 HTML 逸出。
function metric(title,n,sub,symbol){return '<div class="metric"><div class="metric-label"><span>'+esc(title)+'</span><span class="metric-icon">'+esc(symbol)+'</span></div><strong>'+esc(n)+'</strong><small>'+esc(sub)+'</small></div>';}
// 建立 AI 模組功能及狀態卡。
function module(name,desc,state,kind){return '<div class="module"><strong>'+esc(name)+'</strong>'+pill(state,kind)+'<p>'+esc(desc)+'</p></div>';}
// 依後端就緒資訊更新各 AI 功能狀態。
function renderModules(){
  const svm=meta.svm_model_present?(meta.svm_dependencies?["已串接","green"]:["模型存在・缺套件","warm"]):["缺模型檔","warm"];
  const m=[
    ["Rule Base",meta.rule_count+" 條專家知識規則","已串接","green"],
    ["Logic Reasoning","依序輸出 Match / Fire Log","已串接","green"],
    ["Searching","A* / Greedy / BFS / UCS","已串接","green"],
    ["SVM","照片分類、人工確認後登入",...svm],
    ["Decision Tree","模擬口味偏好分類",...(meta.decision_tree_ready?["已串接","green"]:["缺套件或資料","warm"])],
    ["K-means","模擬浪費模式分群",...(meta.waste_models_ready?["已串接","green"]:["缺套件或資料","warm"])],
    ["Linear Regression","模擬消耗量估算",...(meta.waste_models_ready?["已串接","green"]:["缺套件或資料","warm"])]
  ];
  $("module-summary").innerHTML=m.map(x=>module(...x)).join("");
  $("analytics-modules").innerHTML=m.slice(3).map(x=>module(...x)).join("");
}
// 更新前端的推論結果並使過時的菜單規劃失效。
function applyReasoning(r,changed=true){
  current=r;
  $("today").textContent="推論日期："+r.as_of;
  const n=r.items.filter(x=>x.source==="demo").length;
  const source=n===0?"本機庫存":n===r.items.length?"示範庫存":"示範＋手動庫存";
  $("source-badge").textContent=source;$("source-badge").className="pill "+(n?"warm":"green");
  renderDashboard();renderInventory();renderReasoning();
  if(changed&&report){report=null;$("search-results").innerHTML='<article class="panel empty"><h2>庫存已更新</h2><p>請重新執行搜尋，以最新庫存規劃。</p></article>';}
}
// 依最新庫存計算各批次狀態及優先處理列表。
function renderDashboard(){
  const items=current.items, near=items.filter(x=>status(x)==="near"), expired=items.filter(x=>status(x)==="expired"),unknown=items.filter(x=>status(x)==="unknown");
  $("metrics").innerHTML=metric("庫存批次",items.length,"依實際批次計算","▤")+metric("即期提醒",near.length,"估算剩餘 1–2 天","◷")+metric("期限待確認",unknown.length,"資料不足／規則未涵蓋","?")+metric("已達估算期限",expired.length,"需依真實食品安全確認","!");
  const prioritised=items.filter(x=>status(x)!=="normal"||x.compatibility_priority).sort((a,b)=>(a.remaining_days??999999)-(b.remaining_days??999999));
  $("priority-list").innerHTML=prioritised.length?prioritised.slice(0,6).map(x=>{const [name,kind]=label(x);return '<div class="priority-row"><span class="food-icon">'+icon(x)+'</span><div><strong>'+esc(x.food)+'</strong><small>'+esc(x.compartment)+' · '+esc(x.quantity+x.unit)+(x.compatibility_priority?" · 分格提醒":"")+'</small></div>'+pill(x.remaining_days===null?"待確認":dayText(x),kind)+'</div>';}).join(""):'<div class="compact-empty">目前沒有優先處理提醒。</div>';
  $("storage-summary").innerHTML=meta.compartments.map(c=>{const count=items.filter(x=>x.compartment===c).length;return '<div class="storage-row"><div class="label"><span>'+esc(c)+'</span><span>'+count+' 批次</span></div><div class="track"><div class="fill" style="width:'+Math.round(100*count/(items.length||1))+'%"></div></div></div>';}).join("");
}
// 依分區、食材搜尋和狀態篩選更新庫存表格。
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
// 同步可見批次的勾選狀態與批次刪除按鈕。
function syncSelection(){
  $("selection-count").textContent="已勾選 "+selectedItems.size+" 筆";
  const all=$("select-all-items");
  all.checked=visibleItemIds.length>0&&visibleItemIds.every(id=>selectedItems.has(id));
  all.indeterminate=selectedItems.size>0&&!all.checked;
  all.disabled=bulkDeleting||visibleItemIds.length===0;
  $("bulk-delete").disabled=bulkDeleting||selectedItems.size===0;
}
// 渲染規則觸發順序、前後事實及停機原因。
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
// 將輸入的別名、正式名稱或代碼轉換成後端使用的食材代碼。
function foodCode(){
  const name=$("food").value.trim().toLowerCase();
  const aliases=meta?.food_aliases||{};
  if(Object.hasOwn(aliases,name))return aliases[name];
  return meta?.foods.find(f=>f.code.toLowerCase()===name||f.name.toLowerCase()===name)?.code||"";
}
// 只顯示該食材相關的狀態；未知品名不自行猜測，已知品名需由人選擇。
function updateFoodStates(preferred=null){
  const container=$("food-state-options");
  if(!$("food").value.trim()){
    container.innerHTML='<p class="muted">請先輸入食材名稱或完成辨識。</p>';
    updateProcessingHelp();return;
  }
  const code=foodCode(),all=meta?.food_state_options||{};
  const options=Object.hasOwn(all,code)?all[code]:meta?.default_food_state_options||[];
  if(options.length===1&&options[0].value==="unknown"){
    container.innerHTML='<p class="muted">目前沒有此食材的適用狀態選項。可直接登錄，效期待確認。</p><input type="radio" name="food-state" value="unknown" checked hidden>';
  }else{
    container.innerHTML=options.map((x,i)=>'<label class="state-option"><input type="radio" name="food-state" value="'+esc(x.value)+'" '+(i===0?'required ':'')+(preferred===x.value?'checked':'')+'><span>'+esc(x.label)+'</span></label>').join("");
  }
  updateProcessingHelp();
}
// 取得目前唯一的使用者確認狀態；後端再轉換原本兩欄推論事實。
function selectedFoodState(){return document.querySelector('input[name="food-state"]:checked')?.value||"";}
// 新規則須由使用者確認實際處理日期和保存方式，而非由 SVM 判定。
function updateProcessingHelp(){
  const form=selectedFoodState(),code=foodCode();
  let hint="請選擇符合實際情況的食材狀態。沒有規則或保存條件未確認時，顯示無法推論。";
  let dateLabel="放入日期";
  if(form==="fresh_cut"){
    dateLabel="切開／削皮日期";
    hint="請填實際切開或削皮日（未知不可猜測）。確認衛生處理、適當包覆、及時冷藏且全程 0–4°C；不確定就選「不確定」。商品標示優先。";
  }else if(form==="ripe_tomato_whole"){
    dateLabel="熟成後開始保存日";
    hint="以熟成後開始保存日計算，不因重新登錄或搬移而延長。確認陰涼避光室溫 10–21°C 或全程冷藏 0–4°C。";
  }else if(code==="tomato"&&form==="fresh_whole"){
    hint="未確認成熟的整顆番茄，系統不估算保存天數。";
  }else if(form==="fresh_whole"&&code==="onion"){
    hint="完整洋蔥規則限成熟乾燥球莖，確認適當乾燥保存：室溫 10–21°C、通風避光，或冷藏 0–4°C。不是青蔥或切洋蔥。";
  }else if(form==="fresh_whole"&&code==="lemon"){
    hint="完整檸檬規則限未切、未清洗且妥善存放：避光室溫 10–21°C，或適當包裝冷藏 0–4°C。";
  }else if(form==="unknown"){
    hint="目前狀態不確定或沒有適用規則，系統不自行猜測保存天數；商品標示優先。";
  }
  $("stored-on-label").textContent=dateLabel;
  $("processing-hint").textContent=hint;
}
// 將食材表單及照片恢復新增狀態。
function clearForm(){
  $("item-form").reset();$("edit-id").value="";$("add-title").textContent="新增食材";$("save-item").textContent="儲存並推論";$("stored-on").value=meta?.date||"";$("unit").value="份";$("quantity").value="1";updateFoodStates();$("proper").value="unknown";$("temperature").value="";
  $("scan-result").hidden=true;$("barcode-result").textContent="";$("barcode-query").value="";$("photo").value="";resetPhoto();
}
// 辨識只填入名稱；實際食材狀態仍必須由使用者確認。
function fillFood(food){
  $("food").value=food;updateUnit();updateFoodStates();$("proper").value="unknown";
}
// 依食材代碼或別名填入既有食譜單位。
function updateUnit(){
  const code=foodCode();
  const x=meta?.foods.find(f=>f.code===code);
  if(x)$("unit").value=x.unit;
}
// 從指定庫存批次填入完整編輯表單。
function editItem(id){
  const x=current.items.find(i=>i.id===id);if(!x)return;
  clearForm();$("edit-id").value=x.id;$("add-title").textContent="編輯食材";$("save-item").textContent="儲存修改並推論";
  $("food").value=x.food;$("quantity").value=x.quantity;$("unit").value=x.unit;updateFoodStates(x.form);$("compartment").value=x.compartment;$("stored-on").value=x.stored_on||meta.date;$("temperature").value=x.temperature_c??"";$("proper").value=x.proper_storage===true?"yes":x.proper_storage===false?"no":"unknown";$("item-barcode").value=x.barcode||"";go("add");
}
// 獲使用者確認後重設工作階段庫存。
async function reset(mode,button){
  if(!window.confirm(mode==="demo"?"會取代現有本機庫存，載入 10 筆示範食材。確定？":"會清空本機庫存。確定？"))return;
  await busy(button,async()=>{const r=await api("/api/reset",{mode});selectedItems.clear();applyReasoning(r);clearForm();go("dashboard");notify(mode==="demo"?"已載入示範庫存":"已清空本機庫存");});
}
const quantities=(rows)=>rows.length?rows.map(x=>esc((x.food||meta.foods.find(f=>f.code===x.food_code)?.name||x.food_code)+" "+x.quantity+x.unit)).join("、"):"無";
// 呈現 A* 菜單、比較結果、啟發值、成本及無解狀態。
function renderSearch(r){
  report=r;
  const best=r.results.find(x=>x.algorithm==="A*");
  const h=r.initial_heuristics;
  const comparisonState={
    optimal_agreement:["最佳成本基準一致","green"],
    no_solution:["所有演算法皆無解","warm"],
    inconsistent:["基準不一致","red"]
  }[r.comparison_status]||["需重新驗證","warm"];
  const filtered=r.excluded_inventory.map(x=>esc(x.food)+": "+esc(x.reason)).join("；");
  const resultCards=best.status==="ok"?
  '<article class="panel"><div class="panel-head"><div><span class="eyebrow">A* RECOMMENDATION</span><h2>搜尋結果 · A* 方案</h2></div>'+pill("總成本 "+best.total_cost,"green")+'</div><div class="menu-grid">'+best.menu.map(d=>'<div class="menu-card"><span class="eyebrow">DAY 0'+d.day+'</span><h3>'+esc(d.name)+'</h3><p><b>使用庫存</b><br>'+quantities(d.used)+'</p><p><b>補買</b><br>'+quantities(d.purchased)+'（'+d.purchase_cost+'）</p><p><b>到期浪費估算</b><br>'+quantities(d.wasted)+'（'+d.waste_cost+'）</p></div>').join("")+'</div><p class="hint">仍未達估算期限的剩餘庫存：'+quantities(best.remaining_inventory)+'</p></article>':'<article class="panel empty"><h2>無可行菜單</h2><p>請調整食譜數量、補買設定，或確認期限與庫存。</p></article>';
  $("search-results").innerHTML=resultCards+'<article class="panel"><div class="panel-head"><div><h2>搜尋演算法比較</h2><p class="muted">模擬權重：補買 '+r.config.purchase_weight+' / 浪費 '+r.config.waste_weight+'；非實際金額。</p></div>'+pill(...comparisonState)+'</div><div class="table-scroll"><table><thead><tr><th>演算法</th><th>總成本</th><th>補買</th><th>浪費</th><th>展開</th><th>目標</th><th>時間 ms</th></tr></thead><tbody>'+r.results.map(x=>'<tr><td><b>'+esc(x.algorithm)+'</b></td><td>'+esc(x.total_cost??"無解")+'</td><td>'+esc(x.purchase_cost??"—")+'</td><td>'+esc(x.waste_cost??"—")+'</td><td>'+x.expanded_nodes+'</td><td>'+x.goal_nodes+'</td><td>'+x.elapsed_ms+'</td></tr>').join("")+'</tbody></table></div><p class="hint">初始 H1（不可挽救浪費）='+h.H1+' · H2（急迫度）='+h.H2+' · H3（最低補買）='+h.H3+'。A* 不使用 H2；BFS 完整列舉，Greedy 不保證最佳。</p>'+(filtered?'<div class="notice warn">排除庫存：'+filtered+'</div>':'')+'<div class="hint">符合食譜數：'+r.eligible_recipe_count+'｜有效庫存批次：'+r.eligible_batch_count+'｜排除食譜數：'+r.excluded_recipes.length+'</div></article>';
}
// 取得既有模擬浪費描述統計，依食材渲染比率。
async function refreshAnalytics(){
  try{const a=await api("/api/analytics");
    $("analytics-summary").innerHTML=Object.entries(a.source_counts).map(([s,n])=>pill((s==="simulated"?"模擬資料":s)+" · "+n+" 筆","warm")).join(" ");
    $("analytics-chart").innerHTML=a.groups.map(g=>'<div class="bar-row"><span>'+esc(g.food)+'</span><div class="track"><div class="fill" style="width:'+Math.max(0,Math.min(100,g.rate??0))+'%"></div></div><span class="right">'+esc(g.rate??"未知")+'%</span></div>').join("")||'<div class="compact-empty">尚無浪費紀錄。</div>';
    $("analytics-notice").textContent=a.notice+"。圖中比率為各食材紀錄的浪費量 / 購買量。";
  }catch(e){notify(e.message,true);}
}
// 將逗號及空白分隔的條件文字拆成非空字串。
function splitList(s){return s.split(/[,，、\s]+/).map(x=>x.trim()).filter(Boolean);}
// 儲存時若遇到 409 條碼衝突，先取得使用者同意，再帶入舊代碼重送。
// 取消則不寫入、不清空表單；若確認後對應再次變動，後端仍拒絕舊確認值。
async function saveWithBarcodeConfirmation(path, body, method){
  try{return await api(path,body,method);}
  catch(error){
    const conflict=error.payload;
    if(error.status!==409||conflict?.error_code!=="barcode_conflict")throw error;
    if(!window.confirm("條碼 "+conflict.barcode+" 已對應「"+conflict.existing.food+"」。\n確定要改為「"+conflict.requested.food+"」嗎？\n原有庫存批次不會自動改名。")){
      notify("已取消儲存，原有條碼對應未變更。");return null;
    }
    return await api(path,{...body,expected_barcode_food_code:conflict.existing.food_code},method);
  }
}
// 查詢目前工作階段的商品對應；若已知則帶入食材名稱。
async function barcodeLookup(code){
  const b=await api("/api/barcode/lookup",{barcode:code});
  $("item-barcode").value=b.code;$("barcode-query").value=b.code;
  if(b.found){if($("food").value.trim()!==b.record.food)fillFood(b.record.food);$("barcode-result").textContent="已找到商品對應："+b.record.food+"；請確認食材資料。";}
  else $("barcode-result").textContent="目前尚無此商品對應；填寫食材名稱後按「儲存並推論」，即會自動建立。";
}
// 只依真正的檔案標頭判斷 MIME，避免 .JPG 大寫或錯誤的瀏覽器 MIME 造成誤判。
function photoMime(bytes){
  if(bytes[0]===255&&bytes[1]===216&&bytes[2]===255)return "image/jpeg";
  if([137,80,78,71,13,10,26,10].every((b,i)=>bytes[i]===b))return "image/png";
  const part=(a,b)=>String.fromCharCode(...bytes.slice(a,b));
  if(part(0,4)==="RIFF"&&part(8,12)==="WEBP")return "image/webp";
  if(part(4,8)==="ftyp")throw Error("檔案內容不是 JPG、PNG 或 WebP（可能是 HEIC／HEIF）。請用預覽程式輸出 JPEG，不要只改副檔名。");
  throw Error("檔案內容不是可支援的 JPG、PNG 或 WebP，請重新輸出照片。");
}
// FileReader 會依 Blob 的真實 MIME 建立可供瀏覽器預覽的 Data URL。
function photoDataURL(blob){
  return new Promise((resolve,reject)=>{
    const reader=new FileReader();
    reader.onload=()=>resolve(String(reader.result));
    reader.onerror=reader.onabort=()=>reject(Error("無法讀取照片，請重新選擇檔案。"));
    reader.readAsDataURL(blob);
  });
}
// 嘗試在瀏覽器解碼預覽，以便先確認像素大小；後端仍會獨立驗證。
function decodePreview(url){
  return new Promise((resolve,reject)=>{
    const img=new Image();
    img.onload=()=>resolve(img);
    img.onerror=()=>reject(Error("瀏覽器無法預覽照片。"));
    img.src=url;
  });
}
// 只有超過上傳限制時才縮小及轉成 JPEG，正常照片保留原始資料。
async function compactPhoto(img,maxBytes){
  let scale=Math.min(1,Math.sqrt(12_000_000/(img.naturalWidth*img.naturalHeight)),4096/Math.max(img.naturalWidth,img.naturalHeight));
  const canvas=document.createElement("canvas");
  for(let attempt=0;attempt<5;attempt++){
    canvas.width=Math.max(1,Math.round(img.naturalWidth*scale));
    canvas.height=Math.max(1,Math.round(img.naturalHeight*scale));
    const ctx=canvas.getContext("2d");
    if(!ctx)throw Error("瀏覽器無法縮小照片，請手動輸出較小的 JPEG。");
    ctx.fillStyle="#ffffff";ctx.fillRect(0,0,canvas.width,canvas.height);
    ctx.drawImage(img,0,0,canvas.width,canvas.height);
    const blob=await new Promise(resolve=>canvas.toBlob(resolve,"image/jpeg",Math.max(.72,.94-attempt*.055)));
    if(blob&&blob.size>0&&blob.size<=maxBytes)return {blob,width:canvas.width,height:canvas.height};
    scale*=.8;
  }
  throw Error("照片仍過大，請用預覽程式縮小後再上傳。");
}
// 驗證檔案內容、修正 MIME 並準備預覽和上傳資料，不依副檔名。
async function preparePhoto(file){
  const maxBytes=meta?.max_image_bytes||7*1024*1024,maxPixels=meta?.max_image_pixels||16_000_000;
  if(!file||!file.size)throw Error("請選擇有內容的照片。");
  if(file.size>25*1024*1024)throw Error("原始照片超過 25 MB，請先縮小後再選擇。");
  const mime=photoMime(new Uint8Array(await file.slice(0,32).arrayBuffer()));
  const typed=new Blob([file],{type:mime});
  let url=await photoDataURL(typed),img;
  try{img=await decodePreview(url);}
  catch{
    if(file.size>maxBytes)throw Error("照片過大且瀏覽器無法縮小，請重新輸出 JPEG。");
    // 瀏覽器解碼失敗不等於伺服器也無法解碼；允許後端做最終檢查。
    return {image:url.split(",")[1],preview:null,message:"瀏覽器無法預覽；可嘗試辨識，網站將檢查實際照片內容。",warning:true};
  }
  let message="照片已就緒："+img.naturalWidth+" × "+img.naturalHeight+" 像素。";
  if(file.size>maxBytes||img.naturalWidth*img.naturalHeight>maxPixels){
    const smaller=await compactPhoto(img,maxBytes);
    url=await photoDataURL(smaller.blob);
    message="已自動縮小照片為 "+smaller.width+" × "+smaller.height+" 像素；原始檔不會被修改。";
  }
  return {image:url.split(",")[1],preview:url,message,warning:false};
}
// 選取新照片或清空表單時，忽略尚未完成的舊預覽工作。
function resetPhoto(){
  photoGeneration++;photoJob=null;
  $("photo-preview").hidden=true;$("photo-preview").removeAttribute("src");
  $("photo-status").hidden=true;$("photo-status").textContent="";
}
// 將照片處理結果與原因直接顯示在上傳區，不留破損預覽圖。
function choosePhoto(file){
  resetPhoto();$("scan-result").hidden=true;
  if(!file)return;
  const generation=photoGeneration,status=$("photo-status");
  status.hidden=false;status.className="hint photo-status";status.textContent="讀取照片中…";
  photoJob=preparePhoto(file).then(result=>{
    if(generation===photoGeneration){
      status.textContent=result.message;
      status.className="hint photo-status"+(result.warning?" photo-warning":"");
      if(result.preview){
        $("photo-preview").src=result.preview;$("photo-preview").hidden=false;
      }
    }
    return result;
  }).catch(error=>{
    if(generation===photoGeneration){status.textContent=error.message;status.className="hint photo-status photo-warning";}
    return {error:error.message};
  });
}
// 將已驗證或縮小的照片送給辨識 API；錯誤原因直接保留於畫面。
async function scan(mode,button){
  await busy(button,async()=>{
    const generation=photoGeneration,box=$("scan-result");
    try{
      if(!photoJob)throw Error("請先選擇照片。");
      const prepared=await photoJob;
      if(generation!==photoGeneration)return;
      if(prepared.error)throw Error(prepared.error);
      const response=await api("/api/scan",{mode,image:prepared.image});
      if(generation!==photoGeneration)return;
      box.hidden=false;box.className="notice";
      if(mode==="food"){
        fillFood(response.food);box.textContent="SVM 預測："+response.food+"。"+response.notice;
      }else if(!response.codes.length){
        box.textContent="照片格式驗證已通過，但沒有辨識出條碼。請重新拍攝清晰條碼或手動輸入。";
      }else{
        box.innerHTML='<b>辨識到 '+response.codes.length+' 個條碼</b><div>'+response.codes.map(c=>'<button type="button" class="button ghost small" data-barcode="'+esc(c.code)+'">'+esc(c.code)+(c.found?" · "+esc(c.record.food):" · 未知")+'</button>').join(" ")+'</div><p class="hint">點選欲使用的條碼。</p>';
      }
    }catch(error){
      if(generation===photoGeneration){box.hidden=false;box.className="notice error";box.textContent=error.message;throw error;}
    }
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
// 食材改名時清除舊狀態，讓新食材的選項與保存確認重新選擇。
$("food").addEventListener("input",()=>{updateUnit();updateFoodStates();$("proper").value="unknown";});
$("food").addEventListener("change",()=>{updateUnit();updateProcessingHelp();});
$("food-state-options").addEventListener("change",e=>{
  if(!e.target.matches('input[name="food-state"]'))return;
  updateProcessingHelp();$("proper").value="unknown";
  if(["fresh_cut","ripe_tomato_whole"].includes(selectedFoodState()))$("stored-on").value="";
});
// 勾選與批次刪除：只修改已選 ID。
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
// 庫存新增或編輯：送出完整表單並以推論結果更新頁面。
$("item-form").addEventListener("submit",async e=>{
  e.preventDefault();
  const raw={food:$("food").value,quantity:Number($("quantity").value),unit:$("unit").value,food_state:selectedFoodState(),compartment:$("compartment").value,stored_on:$("stored-on").value,temperature_c:$("temperature").value===""?null:Number($("temperature").value),proper_storage:$("proper").value==="unknown"?null:$("proper").value==="yes",barcode:$("item-barcode").value.trim()};
  const id=$("edit-id").value;
  if(!raw.food_state){notify("請先選擇食材目前狀態。",true);return;}
  await busy($("save-item"),async()=>{
    const result=await saveWithBarcodeConfirmation(id?"/api/items/"+encodeURIComponent(id):"/api/items",raw,id?"PUT":"POST");
    if(!result)return;
    applyReasoning(result);clearForm();go("inventory");
    const barcodeNotice={created:"，已自動建立條碼對應",matched:"，已沿用條碼對應",updated:"，已更新條碼對應"}[result.barcode_sync]||"";
    notify("食材已儲存，效期推論已更新"+barcodeNotice);
  });
});
// 照片預覽、辨識與條碼資料庫操作。
$("photo").addEventListener("change",()=>choosePhoto($("photo").files[0]));
$("scan-food").addEventListener("click",e=>scan("food",e.currentTarget));
$("scan-barcode").addEventListener("click",e=>scan("barcode",e.currentTarget));
$("lookup-barcode").addEventListener("click",e=>busy(e.currentTarget,()=>barcodeLookup($("barcode-query").value)));
$("save-barcode").addEventListener("click",e=>busy(e.currentTarget,async()=>{
  const code=$("barcode-query").value.trim()||$("item-barcode").value.trim();
  const result=await saveWithBarcodeConfirmation("/api/barcode/save",{barcode:code,food:$("food").value},"POST");
  if(!result)return;
  // 手動儲存對應不清空使用者已填好的加工狀態與保存條件。
  $("barcode-query").value=result.code;$("item-barcode").value=result.code;
  $("barcode-result").textContent="已儲存商品對應："+result.record.food+"；請確認食材資料。";
  notify("已儲存條碼對應");
}));
$("rerun").addEventListener("click",e=>busy(e.currentTarget,async()=>{applyReasoning(await api("/api/reason",{}));notify("推論完成");}));
$("toggle-bank").addEventListener("click",async e=>{const button=e.currentTarget;await busy(button,async()=>{
  const panel=$("bank-detail");if(!panel.hidden){panel.hidden=true;return;}
  const b=await api("/api/rules");panel.innerHTML=b.rules.map(r=>'<details class="rule-row"><summary>'+esc(r.rule_id)+' · '+esc(r.category)+' · '+esc(r.source_note)+'</summary><pre>'+esc(JSON.stringify({IF:r.conditions,THEN:r.conclusion},null,2))+'</pre>'+r.source_id.map(id=>'<a class="source-link" href="'+safeUrl(b.sources[id]?.url)+'" target="_blank" rel="noopener noreferrer">['+esc(id)+'] '+esc(b.sources[id]?.title)+' ↗</a>').join("")+'</details>').join("");panel.hidden=false;
});button.textContent=$("bank-detail").hidden?"展開規則庫":"收合規則庫";button.setAttribute("aria-expanded",String(!$("bank-detail").hidden));});
// 搜尋：將表單條件與最新庫存交由後端比較演算法。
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
// 呈現各食譜決策樹分類、分數及分組交叉驗證比較。
function renderTaste(r){
  const liked=r.results.filter(x=>x.predicted_liked).length;
  const metrics='<div class="metrics three">'+metric("可評估食譜",r.results.length,"共 "+r.total_recipes+" 道","☰")+metric("預測可能喜歡",liked,"模型分類為 1","♥")+metric("訓練資料",r.training_rows,r.simulated_users+" 位模擬使用者","▤")+'</div>';
  const rows=r.results.map(x=>'<tr><td><b>'+esc(x.name)+'</b><div class="muted">'+esc(x.recipe_id)+'</div></td><td>'+esc(x.cuisine)+' · '+esc(x.cooking_method)+'</td><td>'+esc(["不辣","微辣","辣"][x.spice_level]||"未知")+'</td><td>'+pill(x.predicted_liked?"可能喜歡":"可能不喜歡",x.predicted_liked?"green":"gray")+'</td><td>'+esc(x.like_score.toFixed(1))+'%</td><td><a href="'+safeUrl(x.source_url)+'" target="_blank" rel="noopener noreferrer">食譜來源</a></td></tr>').join("");
  const evaluation=r.evaluation.length?'<article class="panel"><h2>決策樹模型評估</h2><p class="muted">依模擬使用者分組的 5 折交叉驗證（max_depth='+r.max_depth+'）；各折測試資料相同。以下為平均值，不是個人口味預測的準確率。</p><div class="table-scroll"><table><thead><tr><th>資料</th><th>Accuracy</th><th>Precision</th><th>Recall</th><th>平均訓練筆數</th></tr></thead><tbody>'+r.evaluation.map(x=>'<tr><td>'+esc(x.data)+'</td><td>'+esc(x.accuracy.toFixed(3))+'</td><td>'+esc(x.precision.toFixed(3))+'</td><td>'+esc(x.recall.toFixed(3))+'</td><td>'+esc(x.n_train)+'</td></tr>').join("")+'</tbody></table></div><p class="hint">原始資料刻意加入缺值、別名與不同標籤，前處理效果主要用來展示流程。</p></article>':'';
  $("taste-results").innerHTML=metrics+'<article class="panel"><div class="panel-head"><div><h2>口味分類結果</h2><p class="muted">依模型喜歡分數排序</p></div>'+pill("深度 "+r.max_depth,"green")+'</div><div class="table-scroll"><table><thead><tr><th>食譜</th><th>料理類型 / 方式</th><th>辣度</th><th>預測類別</th><th>喜歡分數</th><th>來源</th></tr></thead><tbody>'+rows+'</tbody></table></div><p class="hint">'+esc(r.notice)+'</p></article>'+evaluation;
}
// 決策樹：傳送四項偏好選項；不修改庫存。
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
// 直接顯示後端 K-means 真實分群結果；不將群編號解讀成真實人群。
// 以群組資料及輪廓係數顯示真實分群結果。
function renderClusters(data){
  const rows=data.profiles.map(p=>'<tr><td>群組 '+esc(p.cluster)+'</td><td>'+esc(p.records)+'</td><td>'+esc((100*p.mean_consumed_rate).toFixed(1))+'%</td><td>'+esc((100*p.mean_wasted_rate).toFixed(1))+'%</td><td>'+esc(p.mean_storage_days.toFixed(1))+'</td></tr>').join("");
  const scores=data.candidates.map(p=>'<li>k = '+esc(p.k)+'：'+esc(p.silhouette.toFixed(3))+(p.k===data.selected_k?'（選定）':'')+'</li>').join("");
  $("cluster-result").innerHTML='<p>共 '+esc(data.samples)+' 筆，選擇 k = '+esc(data.selected_k)+'</p><div class="table-scroll"><table><thead><tr><th>群組（浪費率排序）</th><th>筆數</th><th>平均消耗率</th><th>平均浪費率</th><th>平均保存天數</th></tr></thead><tbody>'+rows+'</tbody></table></div><h3>輪廓係數比較</h3><ul>'+scores+'</ul><p class="hint">'+esc(data.notice)+'</p>';
}
$("run-clusters").addEventListener("click",async()=>{await busy($("run-clusters"),async()=>{renderClusters(await api("/api/kmeans"));notify("K-means 分群完成");});});
// 真實執行訓練集擬合模型；呈現原始預測及有界情境數量，不隱藏基準模型。
// 顯示原始預測、有界估算、未消耗量及三種誤差基準。
function renderRegression(data){
  const e=data.evaluation;
  const rows=[["Linear Regression",e.metrics],["訓練平均基準",e.mean_baseline],["購買量一半基準",e.half_purchase_baseline]].map(([name,m])=>'<tr><td>'+esc(name)+'</td><td>'+esc(m.mae.toFixed(3))+'</td><td>'+esc(m.rmse.toFixed(3))+'</td><td>'+esc(m.r2.toFixed(3))+'</td></tr>').join("");
  $("regression-result").innerHTML='<div class="metrics three">'+metric("原始消耗量預測",data.raw_prediction,"線性迴歸原始值","▥")+metric("情境估計消耗量",data.bounded_consumption,"限制於 0～購買量","◎")+metric("情境估計未消耗量",data.unconsumed_estimate,"未消耗不等於浪費","◇")+'</div><h3>留出測試評估</h3><p class="muted">訓練 '+esc(e.train_rows)+' 筆、測試 '+esc(e.test_rows)+' 筆，誤差依原數量單位計算。</p><div class="table-scroll"><table><thead><tr><th>模型</th><th>MAE</th><th>RMSE</th><th>R²</th></tr></thead><tbody>'+rows+'</tbody></table></div><p class="hint">'+esc(e.notice)+' '+esc(data.notice)+'</p>';
}
$("regression-form").addEventListener("submit",async e=>{
  e.preventDefault();
  await busy($("run-regression"),async()=>{const response=await api("/api/regression",{food:$("regression-food").value,purchased_quantity:Number($("regression-qty").value),storage_days:Number($("regression-days").value)});renderRegression(response);notify("Linear Regression 預測完成");});
});
// 載入模型功能、食材目錄、規則狀態及初始庫存。
async function init(){
  try{
    meta=await api("/api/meta");
    $("food-options").innerHTML=meta.foods.map(f=>'<option value="'+esc(f.name)+'">'+esc(f.code)+'</option>').join("");
    updateFoodStates();
    $("compartment").innerHTML=meta.compartments.map(x=>'<option>'+esc(x)+'</option>').join("");
    $("compartment-filter").insertAdjacentHTML("beforeend",meta.compartments.map(x=>'<option>'+esc(x)+'</option>').join(""));
    $("recipe-note").textContent=meta.recipe_note;
    $("recipe-count").textContent=meta.recipe_count+" 道食譜，資料來源依 JSON 標示。";
    $("scan-status").textContent=(meta.svm_dependencies&&meta.svm_model_present?"SVM 可嘗試辨識：蘋果、番茄、雞蛋、洋蔥、檸檬。":"SVM 尚未就緒，可改用手動登錄。")+(meta.barcode_dependencies?" 包裝商品請選「掃描條碼」。":" 條碼辨識尚未就緒，可手動輸入。");
    $("tree-status").textContent=meta.decision_tree_ready?"模型資料已備妥":"缺少套件或資料";
    $("tree-status").className="pill "+(meta.decision_tree_ready?"green":"warm");
    $("run-tree").disabled=!meta.decision_tree_ready;
    $("run-clusters").disabled=!meta.waste_models_ready;
    $("run-regression").disabled=!meta.waste_models_ready;
    clearForm();renderModules();applyReasoning(await api("/api/inventory"),false);
  }catch(e){$("fatal").hidden=false;$("fatal").textContent="網站暫時無法連線："+e.message+"。請重新整理網頁，或稍後再試。";}
}
init();
