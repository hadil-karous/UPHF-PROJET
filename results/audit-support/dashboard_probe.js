const fs=require('fs'),vm=require('vm');
(async()=>{
 const html=fs.readFileSync('results/dashboard/index.html','utf8');
 const ids=[...html.matchAll(/\bid="([^"]+)"/g)].map(x=>x[1]);
 const refs=[...html.matchAll(/\$\('([^']+)'\)/g)].map(x=>x[1]);
 const data=await fetch('http://127.0.0.1:8765/api/data').then(x=>x.json());
 const status=await fetch('http://127.0.0.1:8765/api/status').then(x=>x.json());
 const elements={};let canvasCalls=0;
 function el(){return {value:'0',textContent:'',style:{},append(){},replaceChildren(...children){this.children=children;if(children[0]&&children[0].value)this.value=children[0].value},getContext(){canvasCalls++;return new Proxy({},{get(){return ()=>{}}})}}}
 for(const id of ids)elements[id]=el();
 const context={document:{getElementById:id=>elements[id]||null,createElement:()=>el()},fetch:async url=>({json:async()=>url.includes('status')?status:data}),setInterval:()=>0,clearInterval(){},console};
 vm.runInNewContext(html.split('<script>')[1].split('</script>')[0],context);
 await new Promise(r=>setTimeout(r,50));
 const result={kind:'Static DOM check plus isolated JS execution with stub DOM; not a real browser test',missingDomIds:[...new Set(refs.filter(x=>!ids.includes(x)))],selectedRun:data.run,messageAfterRefresh:elements.run.textContent,canvasContextCalls:canvasCalls};
 fs.writeFileSync('results/audit-support/dashboard-check.json',JSON.stringify(result,null,2));
 console.log(JSON.stringify(result,null,2));
})();
