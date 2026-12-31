// Installed metadata is data. Never accept markup, script or import names from a study.
import {$, esc as e} from "./forms.js";
import {button, fmt, table} from "./explore.js";

const label=p=>p.distribution+" "+p.distribution_version+" · "+p.id+" v"+p.version;
const provider=p=>"model."+p.id;
const matching=(a,b)=>a.sha256===b.sha256 && a.version===b.version &&
  a.distribution===b.distribution && a.distribution_version===b.distribution_version &&
  JSON.stringify(a.dependencies)===JSON.stringify(b.dependencies);

function control(id,key,spec,value){
  const caption=e(spec.title||key)+(spec.unit?" ("+e(spec.unit)+")":"");
  let input;
  if(spec.enum||spec.type==="boolean"){
    const choices=spec.enum||[true,false];
    input='<select id="'+id+'">'+choices.map(v=>'<option value="'+e(JSON.stringify(v))+'" '+(value===v?"selected":"")+'>'+e(v)+'</option>').join("")+'</select>';
  }else{
    const numeric=["integer","number"].includes(spec.type);
    const attrs=Object.entries({min:spec.minimum,max:spec.maximum,maxlength:spec.maxLength,step:spec.type==="integer"?1:"any"})
      .filter(([,v])=>v!=null).map(([k,v])=>k+'="'+e(v)+'"').join(" ");
    input='<input required id="'+id+'" type="'+(numeric?"number":"text")+'" '+attrs+' value="'+e(value)+'">';
  }
  return '<label>'+caption+input+'<small>'+e(spec.description)+'</small></label>';
}

export function setupModels(study,catalog,bind,sync,refresh){
  const selected=study.models||[];
  const candidates=catalog.filter(item=>!selected.some(m=>m.identity.id===item.id));
  const requests=Object.entries(study.designs).map(([name,d])=>[name,Object.entries(d.engineering?.requests||{}).filter(([,r])=>r.transfer_via)]);
  const eligible=!study.sweep && requests.every(([,r])=>r.length);
  const host=$("m-models");
  if(!selected.length && (!eligible||!catalog.length)){
    if(eligible)host.innerHTML='<details><summary>Models · no external calculations enabled</summary><p>Review and install the package, then restart with <code>theatryx studio --enable-model DISTRIBUTION</code>. Trusted Python runs with your permissions.</p></details>';
    return ()=>{};
  }
  host.innerHTML='<h3>Models · after delivery</h3><p>Applied separately to every listed request. Only enable trusted Python packages.</p>'+
    requests.map(([name,rows])=>'<p>'+e(name)+' · '+rows.map(([id,r])=>e(id+" → "+r.receiver)).join(", ")+'</p>').join("")+
    (!eligible?'<p class="m-alert">Use a delivery in every design and remove any campaign.</p>':"");
  const readers=[];
  function revise(models){
    sync();
    study.version=models.length?"2":"1";
    if(models.length)study.models=models;else delete study.models;
    return refresh();
  }
  for(const [i,m] of selected.entries()){
    const item=catalog.find(x=>x.id===m.identity.id);
    const active=item && matching(item.identity,m.identity);
    const props=active?Object.entries(item.parameters.properties):[];
    const id="m-model-"+i;
    host.insertAdjacentHTML("beforeend",'<div class="m-rule"><strong>'+e(active?item.description:m.identity.id)+'</strong><p>'+e(label(m.identity))+'</p>'+
      (active?'<div class="m-row">'+props.map(([key,spec],j)=>control(id+"-"+j,key,spec,m.parameters[key])).join("")+'</div><p>'+e([...item.assumptions,...item.limitations].join(" "))+'</p>':
        '<p class="m-alert">Recorded model unavailable. Restart with the exact package using --enable-model '+e(m.identity.distribution)+'.</p>'+
        (item?button(id+"-revise","Start new revision with installed model"):""))+
      button(id+"-remove","Remove model")+'</div>');
    if(active)for(const [key,spec] of Object.entries(item.output.properties)){
      if(!Number.isFinite(spec.minimum_check) || study.requirements.some(r=>r.query.provider===provider(m.identity)&&r.field===key))continue;
      const check=id+"-check-"+key;
      host.insertAdjacentHTML("beforeend",button(check,"Add requirement · "+(spec.title||key)+" ≥ "+spec.minimum_check+" "+spec.unit));
      bind(check,()=>{
        sync();
        study.requirements.push({name:spec.title||key,field:key,query:{provider:provider(m.identity),field:key,statistic:"min"},
                                  op:">=",limit:spec.minimum_check,mandatory:true});
        return refresh();
      });
    }
    readers.push(()=>{
      props.forEach(([key,spec],j)=>{
        const node=$(id+"-"+j);
        if(!node.checkValidity())throw Error(node.validationMessage);
        m.parameters[key]=node.tagName==="SELECT"?JSON.parse(node.value):node.type==="number"?node.valueAsNumber:node.value;
      });
    });
    bind(id+"-revise",()=>{m.identity=item.identity;return revise(selected)});
    bind(id+"-remove",()=>{
      if([...study.requirements,...study.objectives].some(rule=>rule.query.provider===provider(m.identity)))
        throw Error("Remove dependent requirements and ranking goals first.");
      return revise(selected.filter(x=>x!==m));
    });
  }
  if(eligible)candidates.forEach((item,i)=>{
    const id="m-enable-"+i;
    host.insertAdjacentHTML("beforeend",button(id,"Add "+item.description));
    bind(id,()=>{
      const parameters=Object.fromEntries(Object.entries(item.parameters.properties).map(([k,v])=>[k,v.default??v.enum?.[0]??(v.type==="boolean"?false:"")]));
      return revise([...selected,{identity:item.identity,parameters}]);
    });
  });
  return ()=>readers.forEach(fn=>fn());
}

export function modelEvidence(c){
  return Object.values(c.model_results||{}).map(m=>{
    const pin=m.selection.identity, fields=Object.entries(m.declaration.output.properties);
    return '<h3>'+e(m.declaration.description)+'</h3>'+
      table(["Request","Receiver","Delivered MB","Completion UTC",...fields.map(([k,v])=>k+(v.unit?" ("+v.unit+")":"")),"Reason"],
        m.rows.map(r=>[e(r.request),e(r.receiver),fmt(r.delivered_mb),fmt(r.completion_utc),...fields.map(([k])=>fmt(r[k])),e(r.reason)]))+
      '<details><summary>'+e(label(pin))+' · inputs and evidence</summary><pre>'+e(JSON.stringify({selection:m.selection,inputHashes:m.input_hashes,assumptions:m.declaration.assumptions,limitations:m.declaration.limitations,verification:m.declaration.verification},null,2))+'</pre></details>';
  }).join("");
}

export function modelComparison(current,previous){
  if(!previous||!current.model_results)return "";
  const changes=[];
  for(const [name,m] of Object.entries(current.model_results)){
    const old=previous.model_results?.[name];
    if(!old)continue;
    const a=old.selection,b=m.selection;
    if(!matching(a.identity,b.identity))changes.push(["Model",e(label(a.identity)+" "+a.identity.sha256.slice(0,8)),e(label(b.identity)+" "+b.identity.sha256.slice(0,8))]);
    for(const [k,v] of Object.entries(b.parameters))if(v!==a.parameters[k])changes.push([e(k),fmt(a.parameters[k]),fmt(v)]);
    for(const row of m.rows){
      const prior=old.rows.find(x=>x.request===row.request);
      if(prior)for(const k of Object.keys(m.declaration.output.properties))
        if(row[k]!==prior[k])changes.push([e(row.request+" · "+k),fmt(prior[k]),fmt(row[k])]);
    }
  }
  return changes.length?"<h3>Changes since previous run</h3>"+table(["Field","Previous","Current"],changes):"";
}
