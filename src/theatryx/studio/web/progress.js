// One progress view per request. A finished or abandoned job cannot update another view.
export async function tracked(api,path,body,host){
  const token=crypto.randomUUID(),row=document.createElement("div");
  row.className="m-row";
  row.innerHTML='<progress aria-label="Calculation progress"></progress><span role="status">Starting…</span><button type="button">Cancel</button>';
  host.append(row);
  const [bar,label,cancel]=row.children;
  let active=true,timer;
  cancel.disabled=true;
  async function poll(){
    try {
      const p=await api("mission/progress",{id:token});
      if(!active)return;
      if(p.phase){
        if(cancel.textContent==="Cancel")cancel.disabled=false;
        bar.max=p.total;bar.value=p.completed;
        label.textContent=p.phase+" · "+p.completed+" / "+p.total+" · "+Math.round(p.elapsed_s)+" s";
      }
    }catch{if(active)label.textContent="Waiting for progress…"}
    if(active)timer=setTimeout(poll,500);
  }
  cancel.onclick=async()=>{
    cancel.disabled=true;
    try{await api("mission/cancel",{id:token});cancel.textContent="Cancelling…"}
    catch{cancel.disabled=false;label.textContent="Cancellation failed. Retry."}
  };
  try{
    timer=setTimeout(poll,350);
    return await api(path,{...body,token});
  }finally{active=false;clearTimeout(timer);row.remove()}
}
