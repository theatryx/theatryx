import {$,esc as e} from "./forms.js";
export const fmt=x=>typeof x==="number"?x.toLocaleString("en-US",{maximumFractionDigits:3}):e(x??"—");
export const options=(values,current)=>values.map(v=>'<option '+(v===current?'selected':'')+'>'+e(v)+'</option>').join("");
export const button=(id,title,primary=false)=>'<button id="'+id+'" '+(primary?'class="primary"':'')+'>'+e(title)+'</button>';
export const table=(heads,rows)=>'<div class="m-table"><table><thead><tr>'+heads.map(k=>'<th>'+e(k)+'</th>').join('')+'</tr></thead><tbody>'+rows.map(r=>'<tr>'+r.map(v=>'<td>'+v+'</td>').join('')+'</tr>').join('')+'</tbody></table></div>';
const select=(id,label,values,current)=>'<label>'+e(label)+'<select id="'+id+'">'+options(values,current)+'</select></label>';
const input=(id,label,value="",type="text")=>'<label>'+e(label)+'<input id="'+id+'" type="'+type+'" step="any" value="'+e(value)+'"></label>';
export const formats=['csv','xlsx','json','parquet','html','pdf','png','svg','zip'];
export async function sendFile(body,download){
 const response=await fetch("/api/mission/export",{method:"POST",headers:{"Content-Type":"application/json","X-Theatryx":"studio"},body:JSON.stringify(body)});
 if(!response.ok)throw Error((await response.json()).error);
 download("mission-"+(body.query?.provider||"evidence")+"."+body.format,await response.blob(),response.headers.get("Content-Type"));
}
const units=[["m","km"],["s","min","h"],["deg","rad"],["Wh","kWh"],["MB","GB"],["m/s","km/h"],["%","fraction"]];
export function explore({result,index,q,call,bind,download,draw,add,saveQuery,saved,reopen}){
 const providers=result.cases[index].providers;
 const p=providers.find(x=>x.id===q.provider)||providers[0], fields=Object.keys(p.fields), derived=q.derived||[], names=[...fields,...derived.map(d=>d.name)];
 const ids=Object.keys(p.filters);
 const order=q.columns?.length?[...q.columns,...names.filter(k=>!q.columns.includes(k))]:names;
 const numbers=names.filter(k=>p.types[k]==="number"||!fields.includes(k));
 const fieldList=order.map(k=>'<div class="m-row" data-field="'+e(k)+'"><label class="m-inline"><input type="checkbox" '+(!q.columns?.length||q.columns.includes(k)?'checked':'')+'>'+e(k)+'</label><select aria-label="Unit">'+options(units.find(a=>a.includes(p.fields[k]))||[p.fields[k]||""],q.units?.[k]||p.fields[k])+'</select><input aria-label="Column label" placeholder="Column label" value="'+e(q.aliases?.[k])+'"><button title="Move earlier">↑</button><button title="Move later">↓</button></div>').join("");
 $("m-body").innerHTML='<div class="m-layout"><aside>'+input("m-find","Find dataset, field or object","","search")+
 '<select aria-label="Dataset" size="9" id="m-provider">'+providers.map(x=>'<option value="'+x.id+'" '+(x===p?'selected':'')+'>'+e(x.name)+' ('+x.rows+')</option>').join("")+'</select><h3>Saved queries</h3>'+saved.map((v,i)=>'<button data-load="'+i+'">'+(v.favorite?'★ ':'')+e(v.name)+'</button>').join("")+'</aside><div class="m-main"><h2>'+e(p.name)+'</h2><p>'+e([p.frame,p.time_basis,p.source+" v"+p.version,p.limitation].join(" · "))+'</p>'+
 '<div class="m-row">'+ids.map(k=>select("mf-"+k,k,["All",...p.filters[k]],q.where?.[k]?.[0]||"All")).join("")+'</div>'+
 (fields.includes("time")||fields.includes("start")?'<div class="m-row">'+input("mq-start","Start UTC",q.start||"")+input("mq-end","End UTC",q.end||"")+(["state","samples","relative","timeline"].includes(p.id)?input("mq-step","Step (s), blank for native",q.step_s||"","number"):"")+'</div>':"")+
 '<details><summary>Columns, order, labels and units</summary>'+button("mq-all","All")+button("mq-none","None")+'<div id="mq-cols">'+fieldList+'</div></details>'+
 '<details><summary>Calculate a field ('+derived.length+')</summary>'+derived.map(x=>'<p>'+e([x.name,"=",x.left,x.op,x.right].join(" "))+'</p>').join("")+'<div class="m-row">'+input("mq-name","New field","metric_"+(1+derived.length))+select("mq-left","Field",numbers)+select("mq-op","Operation",["+","-","*","/","moving_mean","integrate","cumulative"])+select("mq-right","Operand",["Constant",...numbers])+input("mq-val","Value / window",1,"number")+button("mq-add","Add field")+button("mq-clear","Clear calculations")+'</div></details>'+
 '<div class="m-row">'+select("mq-stat","Statistic",["raw","min","max","mean","sum","std","rms","count","percentile","integral","above_s","below_s","compliance_pct"],q.statistic)+select("mq-field","Measure",numbers,q.field)+select("mq-group","Group",["None",...ids,"All IDs"],q.group?.length>1?"All IDs":q.group?.[0])+input("mq-limit","Threshold / percentile",q.statistic==="percentile"?q.percentile:q.threshold??0,"number")+button("mq-apply","Preview",true)+'</div>'+
 '<details><summary>Save or use this query</summary><div class="m-row">'+input("mq-title","Query name",p.name)+'<label class="m-inline"><input id="mq-star" type="checkbox"> Favorite</label>'+button("mq-save","Save query")+select("mq-relation","Relation",["Choose",">=","<=","="])+input("mq-bound","Engineering limit (displayed unit)","","number")+button("mq-require","Add requirement")+button("mq-objective","Add ranking goal")+'</div></details>'+
 '<p id="mq-state" role="status"></p><div id="mq-out"></div><div class="m-row">'+select("mq-fmt","Export all matching rows",formats)+select("mq-delim","Delimiter",[",",";","|","Tab"],q.delimiter==="\t"?"Tab":q.delimiter)+input("mq-prec","Decimals (CSV / XLSX)",q.precision??"","number")+button("mq-export","Export",true)+'</div><small>Excel, PDF, PNG and Parquet use the optional reports extra. ZIP includes the full study.</small></div></div>';
 const val=id=>$(id)?.value||"";
 const cols=() => [...$("mq-cols").children];
 for(const row of cols()){
   const [up,down]=row.querySelectorAll("button");
   up.onclick=()=>{if(row.previousElementSibling)row.previousElementSibling.before(row)};
   down.onclick=()=>{if(row.nextElementSibling)row.nextElementSibling.after(row)};
 }
 for(const key of ["all","none"])bind("mq-"+key,()=>cols().forEach(r=>r.firstElementChild.firstElementChild.checked=key==="all"));
 $("m-find").oninput=()=>[...$("m-provider").options].forEach((el,i)=>el.hidden=!JSON.stringify(providers[i]).toLowerCase().includes(val("m-find").toLowerCase()));
 $("m-provider").onchange=()=>reopen({provider:val("m-provider")});
 document.querySelectorAll("#m-body [data-load]").forEach(b=>b.onclick=()=>reopen(saved[b.dataset.load].query));
 function read(){
   const where={},columns=[],aliases={},conversions={};
   for(const k of ids)if(val("mf-"+k)!=="All")where[k]=val("mf-"+k)===(q.where?.[k]||[])[0]?q.where[k]:[val("mf-"+k)];
   for(const row of cols()){
     const k=row.dataset.field, [check,alias]=row.querySelectorAll("input"),unit=row.querySelector("select").value;
     if(check.checked)columns.push(k);
     if(alias.value)aliases[k]=alias.value;
     if(unit && unit!==p.fields[k])conversions[k]=unit;
   }
   if(!columns.length && fields.length)throw Error("Select at least one column");
   const key=val("mq-group"),stat=val("mq-stat"),delimiter=val("mq-delim");
   return {provider:p.id,columns,aliases,units:conversions,where,start:val("mq-start")||null,end:val("mq-end")||null,step_s:val("mq-step")?+val("mq-step"):null,derived,statistic:stat,field:val("mq-field"),group:key==="None"?[]:key==="All IDs"?ids.filter(k=>["sensor","target","platform"].includes(k)):[key],threshold:+val("mq-limit"),percentile:stat==="percentile"?+val("mq-limit"):50,delimiter:delimiter==="Tab"?"\t":delimiter,precision:val("mq-prec")===""?null:+val("mq-prec")};
 }
 bind("mq-add",async()=>{
    const query=read(), name=val("mq-name");
    query.derived=[...derived,{name,left:val("mq-left"),op:val("mq-op"),right:val("mq-right")==="Constant"?+val("mq-val"):val("mq-right")}];
    query.columns.push(name);
    await call("query",{query});reopen(query);
 });
 bind("mq-clear",()=>reopen({...read(),derived:[],columns:fields}));
 bind("mq-save",()=>saveQuery({query:read(),name:val("mq-title"),favorite:$("mq-star").checked}));
 for(const key of ["require","objective"])bind("mq-"+key,async()=>{
    if(key==="require"&&(val("mq-relation")==="Choose"||!Number.isFinite($("mq-bound").valueAsNumber)))throw Error("Choose a relation and enter an engineering limit.");
    const query={...read(),aliases:{},precision:null,columns:[]};
    if(["requirements","objectives"].includes(p.id))throw Error("Choose the underlying evidence for this measure.");
    const response=await call("query",{query});
    const col=query.statistic==="raw"?query.field:"value";
    if(response.total!==1||typeof response.rows[0][col]!=="number"||query.step_s||query.group.length)throw Error("Choose one numeric field and filter to one row or aggregate at native spacing.");
    if(!host.isConnected||applied!==JSON.stringify(read()))return;
    if(Object.keys(response.scope.missing).length)throw Error("Missing selected objects. Choose represented IDs before using this measurement.");
    await add(query,key,{op:val("mq-relation"),limit:$("mq-bound").valueAsNumber},val("mq-title"));
 });
 const host=$("mq-out");
 let orderId=0,applied="";
 function pending(){
   if(!host.isConnected)return;
   let changed=true;
   try{changed=applied!==JSON.stringify(read())}catch{}
   for(const id of ["mq-export","mq-require","mq-objective"])$(id).disabled=changed;
   $("mq-state").textContent=changed?"Query changed. Apply to update the preview and enable export.":"Preview current · exports include every matching row.";
 }
 host.closest(".m-main").addEventListener("input",pending);
 host.closest(".m-main").addEventListener("click",()=>queueMicrotask(pending));
 pending();
 async function preview(offset=0){
   const ticket=++orderId,query=read(),d=await call("query",{query,offset});
   if(ticket!==orderId||!host.isConnected)return;
   applied=JSON.stringify(query);pending();
   const keys=Object.keys(d.units),rows=d.rows, numeric=keys.filter(k=>rows.some(r=>typeof r[k]==="number"));
   $("mq-out").innerHTML='<div class="m-row"><strong>'+d.total.toLocaleString()+' matching rows · '+(d.total?offset+1:0)+'–'+(offset+rows.length)+'</strong>'+button("mq-prev","Previous")+button("mq-next","Next")+select("mq-y","Plot this page",numeric,query.statistic==="raw"?query.field:"value")+'</div><div id="mq-chart"></div>'+table(keys.map(k=>k+(d.units[k]?" ("+d.units[k]+")":"")),rows.map(r=>keys.map(k=>query.precision!=null&&typeof r[k]==="number"?r[k].toFixed(query.precision):fmt(r[k]))));
   if(d.scope)host.insertAdjacentHTML("afterbegin",'<p>'+d.scope.matching_rows+' source rows · exploratory aggregates use matching evidence. Decision checks require all selected objects.</p>'+
     Object.entries(d.scope.requested).map(([k,v])=>'<p>'+e(k+" requested "+v.join(", ")+" · represented "+(d.scope.represented[k].join(", ")||"none")+" · missing "+(d.scope.missing[k]?.join(", ")||"none"))+'</p>').join(""));
   $("mq-prev").disabled=!offset;$("mq-next").disabled=offset+rows.length>=d.total;
   bind("mq-prev",()=>preview(offset-100));bind("mq-next",()=>preview(offset+100));
   $("mq-y").onchange=()=>draw($("mq-chart"),rows,val("mq-y"),d.units[val("mq-y")]);
   if(numeric.length)$("mq-y").onchange();
 }
 bind("mq-apply",()=>preview());bind("mq-export",()=>sendFile({case:index,id:result.id,query:JSON.parse(applied),format:val("mq-fmt"),y:val("mq-y")},download));
 return preview();
}
