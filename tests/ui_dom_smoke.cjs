/* DOM-level test against real local HTTP endpoints; no browser binary required.
   Requires jsdom installed in the local Node environment. */
const {JSDOM}=require("jsdom");
const assert=require("node:assert/strict");
const base=process.env.REPOLENS_TEST_URL||"http://127.0.0.1:8765";
const wait=async pred=>{
  for(let i=0;i<100;i++){if(pred())return;await new Promise(r=>setTimeout(r,30));}
  throw Error("UI did not reach expected state");
};
(async()=>{
  const html=await (await fetch(base)).text();
  let tamper=false,foreign=[];
  const dom=new JSDOM(html,{url:base,runScripts:"dangerously",beforeParse(window){
    window.fetch=async(url,options)=>{
      const target=new URL(url,base);
      if(target.origin!==new URL(base).origin)foreign.push(target.href);
      const response=await fetch(target,options);
      if(tamper&&target.pathname==="/api/source"){
        const data=await response.json();data.sha256="0".repeat(64);
        return new Response(JSON.stringify(data),{status:200});
      }
      return response;
    };
    Object.defineProperty(window.navigator,"clipboard",{value:{writeText:async()=>{throw Error("denied");}}});
  }});
  try{
    const {document}=dom.window;
    const status=()=>document.getElementById("status").textContent;
    document.querySelector('[data-question="Where are maximum retries configured?"]').click();
    await wait(()=>status()==="Verified source excerpts");
    const first=document.querySelector(".citation");
    assert(first);
    const [inspect,copy]=first.querySelectorAll("button");
    await inspect.onclick();
    assert.equal(first.querySelector(".notice").textContent,"Exact excerpt and snapshot hash match.");
    assert(first.querySelectorAll(".context-panel .source-line.match").length>0);
    assert.equal(inspect.getAttribute("aria-expanded"),"true");
    await inspect.onclick();
    assert(first.querySelector(".context-panel").hidden);
    await copy.onclick();
    const exported=first.querySelector("textarea").value;
    assert(exported.startsWith(first.querySelector(".path").textContent+"\nSHA-256: "));
    assert(exported.includes("MAX_RETRIES"));
    tamper=true;
    await inspect.onclick();
    assert(first.querySelector(".notice").textContent.startsWith("Could not verify"));
    assert(first.querySelector(".context-panel").hidden);
    tamper=false;
    document.querySelector('[data-question="What is the database encryption algorithm?"]').click();
    await wait(()=>status()==="Insufficient evidence");
    assert.equal(document.querySelectorAll(".citation").length,0);
    assert.deepEqual(foreign,[]);
    console.log("PASS: actual API search, context verification, copy fallback, mismatch rejection, abstention, offline network");
  }finally{dom.window.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
