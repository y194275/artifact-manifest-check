import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync,writeFileSync,mkdtempSync,mkdirSync,rmSync} from 'node:fs';
import {join} from 'node:path';
import {fileURLToPath} from 'node:url';
import {tmpdir} from 'node:os';
import {runInThisContext} from 'node:vm';
import {spawnSync} from 'node:child_process';
import {createHash} from 'node:crypto';

const html=readFileSync(new URL('./artifact-check.html',import.meta.url),'utf8');
const script=html.match(/<script id="core">([\s\S]*?)<\/script>/)?.[1];
assert.ok(script);
runInThisContext(script,{filename:'artifact-check.html:core'});
const C=globalThis.ArtifactCore;
const file=(name,data,path='')=>{
 const f=new File([data],name);
 if(path)Object.defineProperty(f,'webkitRelativePath',{value:path});
 return f;
};
const sel=(rows,folder=true)=>C.selectedFiles(rows.map(([name,data])=>file(name.split('/').at(-1),data,folder?'Export/'+name:'')),folder);
const expectError=(fn,code)=>assert.throws(fn,new RegExp(code));
const fixtures=[['a.txt','abc'],['sub/b.txt','xyz'],['.hidden',''],['写真.txt','日本語']];
const clean=()=>sel(fixtures);
const known='ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad';

test('known SHA-256 vectors and empty file',async()=>{
 assert.equal(await C.digest(file('a','abc')),known);
 assert.equal(await C.digest(file('empty','')),'e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855');
 const data=Uint8Array.from([0,255,128,1,2,3]);
 assert.equal(await C.digest(file('binary',data)),createHash('sha256').update(data).digest('hex'));
});
test('folder snapshot roundtrip, deterministic order, hidden and Unicode',async()=>{
 const a=await C.snapshot(clean()),b=await C.snapshot(sel([...fixtures].reverse()));
 assert.deepEqual(a,b);assert.equal(a.schema,C.V2);assert.equal(a.scope,'directory');assert.equal(a.files.length,4);
 assert.deepEqual(a.files.map(f=>f.path),['.hidden','a.txt','sub/b.txt','写真.txt']);
 const check=await C.check(clean(),a);
 assert.equal(check.ok,true);assert.deepEqual(check.summary,{unchanged:4,changed:0,missing:0,added:0,error:0});
});
test('changed missing and added are aggregated with both hashes',async()=>{
 const m=await C.snapshot(clean());
 const report=await C.check(sel([['a.txt','longer changed'],['.hidden',''],['写真.txt','日本語'],['extra','new']]),m);
 assert.equal(report.ok,false);assert.deepEqual(report.summary,{unchanged:2,changed:1,missing:1,added:1,error:0});
 const changed=report.files.find(f=>f.status==='changed');
 assert.equal(changed.actual_sha256,createHash('sha256').update('longer changed').digest('hex'));
 assert.equal(changed.expected_sha256,known);
});
test('selected v1 ignores unlisted files, strict checks them',async()=>{
 const m=await C.snapshot(sel([['a.txt','abc']],false));
 assert.equal(m.schema,C.V1);assert.equal((await C.check(clean(),m)).ok,true);
 assert.equal((await C.check(clean(),m,{strict:true})).summary.added,3);
 await assert.rejects(C.check(sel([['a.txt','abc']],false),m,{strict:true}),/SELECT_WHOLE_FOLDER/);
});
test('directory manifest requires folder selection',async()=>await assert.rejects(C.check(sel([['a.txt','abc']],false),await C.snapshot(clean())),/SELECT_WHOLE_FOLDER/));
test('paths reject traversal, reserved devices, control characters and nonportable forms',()=>{
 for(const p of ['../x','/x','C:/x','foo\\bar','a//b','a/./b','NUL','com¹.txt','trail.','space ','a\nb','x:y',''])expectError(()=>C.pathParts(p),'INVALID_PATH');
 assert.deepEqual(C.pathParts('sub/写真😀.jpg'),['sub','写真😀.jpg']);
});
test('duplicate and case-fold conflicts, including directory prefixes',()=>{
 expectError(()=>sel([['A.txt','1'],['a.txt','2']]),'CONFLICTING_PATH');
 expectError(()=>sel([['Straße/a','1'],['STRASSE/b','2']]),'CONFLICTING_PATH');
 expectError(()=>sel([['a','1'],['a/b','2']]),'CONFLICTING_PATH');
 expectError(()=>sel([['x','1'],['x','2']]),'CONFLICTING_PATH');
});
test('mixed folders and missing relative paths reject',()=>{
 expectError(()=>C.selectedFiles([file('a','a','X/a'),file('b','b','Y/b')],true),'MIXED_FOLDERS');
 expectError(()=>C.selectedFiles([file('a','a')],true),'FOLDER_NOT_SUPPORTED');
 expectError(()=>C.selectedFiles([],true),'EMPTY_SELECTION');
});
test('strict JSON rejects duplicate keys and unsafe sizes before hashing',()=>{
 for(const s of ['{"schema":1,"schema":2}','{"files":[{"size":1,"size":2}]}','{"a":1, "\\u0061":2}'])expectError(()=>C.parseJsonStrict(s),'DUPLICATE_JSON_KEY');
 for(const s of ['{"a":1.0}','{"a":1e2}','{"a":1.5}'])expectError(()=>C.parseJsonStrict(s),'INVALID_ENTRY');
 for(const s of ['[1,]','{"a":01}','{"a":','{} xyz'])expectError(()=>C.parseJsonStrict(s),'INVALID_JSON');
 const o=C.parseJsonStrict('{"__proto__":{"x":1}}');assert.equal(Object.getPrototypeOf(o),null);assert.equal(Object.prototype.x,undefined);
});
test('schema rejects unknown fields and invalid hashes',async()=>{
 const m=await C.snapshot(clean());
 for(const x of [{...m,extra:1},{...m,schema:'wrong'},{...m,scope:'selected'},{...m,files:[{path:'a',size:true,sha256:known}]},{...m,files:[{path:'a',size:9007199254740992,sha256:known}]},{...m,files:[{path:'a',size:1,sha256:'no'}]}])assert.throws(()=>C.validateManifest(x));
});
test('manifest parsing UTF-8 and size limits',async()=>{
 const m=await C.snapshot(clean());const round=await C.readManifest(file('baseline.json',JSON.stringify(m)));
 assert.equal(round.schema,C.V2);
 await assert.rejects(C.readManifest(file('bad.json',Uint8Array.from([0xff,0xfe]))),/INVALID_UTF8/);
 await assert.rejects(C.readManifest({size:C.MAX_MANIFEST+1}),/MANIFEST_TOO_LARGE/);
});
test('oversized files reject before reading; per-file errors never pass',async()=>{
 let reads=0;
 const huge={name:'big',size:C.MAX_FILE+1,arrayBuffer:async()=>{reads++;throw Error('unexpected');}};
 const s=C.selectedFiles([huge],false);
 await assert.rejects(C.snapshot(s),/FILE_TOO_LARGE/);
 assert.equal(reads,0);
 const r=await C.check(s,{schema:C.V1,files:[{path:'big',size:huge.size,sha256:known}]});
 assert.equal(r.summary.error,1);assert.equal(r.ok,false);assert.equal(reads,0);
});
test('read failures aggregate and cancel aborts without reporting a match',async()=>{
 const bad={name:'a.txt',size:3,arrayBuffer:async()=>{throw Error('read failed');}};
 const s=C.selectedFiles([bad,file('b.txt','abc')],false);
 const m={schema:C.V1,files:[{path:'a.txt',size:3,sha256:known},{path:'b.txt',size:3,sha256:known}]};
 const r=await C.check(s,m);assert.equal(r.summary.error,1);assert.equal(r.summary.unchanged,1);assert.equal(r.ok,false);
 const controller=new AbortController();
 await assert.rejects(C.snapshot(clean(),{signal:controller.signal,onProgress:()=>controller.abort()}),/CANCELLED/);
 await assert.rejects(C.check(s,m,{signal:controller.signal}),/CANCELLED/);
});
test('no external network or asset capability; exact script/style CSP hashes',()=>{
 const policy=html.match(/<meta http-equiv="Content-Security-Policy" content="([^"]+)">/)[1];
 assert.ok(policy.includes("default-src 'none'")&&policy.includes("connect-src 'none'")&&policy.includes("form-action 'none'"));
 for(const m of html.matchAll(/<(?:script|style) id="[^"]+">([\s\S]*?)<\/(?:script|style)>/g)){
   assert.ok(policy.includes("'sha256-"+createHash('sha256').update(m[1]).digest('base64')+"'"));
 }
 assert.equal(/<(?:script|img|iframe|link)\b[^>]*(?:src|href)\s*=\s*["']https?:/i.test(html),false);
 assert.ok(html.includes('Copyright (c) 2026 y194275'));
});
test('Python v1/v2 interoperability in both directions',async()=>{
 const d=mkdtempSync(join(tmpdir(),'artifact-web-interop-'));
 try{
   const data=join(d,'folder');mkdirSync(data);mkdirSync(join(data,'sub'));
   for(const [n,v] of fixtures)writeFileSync(join(data,n),v);
   const py=process.env.PYTHON||'python';
   const cli=fileURLToPath(new URL('./manifest_check.py',import.meta.url));
   const run=(...args)=>spawnSync(py,['-B',cli,...args],{encoding:'utf8'});
   const baseline=join(d,'python.json');
   const created=run('snapshot','--root',data,'--output',baseline);assert.equal(created.status,0,created.stderr);
   const fromPython=await C.readManifest(file('python.json',readFileSync(baseline)));
   assert.equal((await C.check(clean(),fromPython)).ok,true);
   const fromWeb=join(d,'web.json');writeFileSync(fromWeb,JSON.stringify(await C.snapshot(clean())));
   const checked=run('check','--root',data,fromWeb,'--json');assert.equal(checked.status,0,checked.stderr);assert.equal(JSON.parse(checked.stdout).ok,true);
   const v1=await C.snapshot(sel([['a.txt','abc']],false));writeFileSync(fromWeb,JSON.stringify(v1));
   assert.equal(run('verify','--root',data,fromWeb).status,0);
 }finally{rmSync(d,{recursive:true,force:true});}
});

test('direct comparison aggregates changed missing and added without a stored baseline',async()=>{
 const original=sel([['same.txt','same'],['old.txt','old'],['nested/changed.txt','old'],['写真.txt','photo']]);
 const copy=sel([['same.txt','same'],['new.txt','new'],['nested/changed.txt','different length'],['写真.txt','photo']]);
 const progress=[];
 const report=await C.compareFolders(original,copy,{onProgress:(n,total)=>progress.push([n,total])});
 assert.equal(report.schema,C.REPORT);assert.equal(report.scope,'directory');assert.equal(report.extra_files_checked,true);
 assert.equal(report.ok,false);
 assert.deepEqual(report.summary,{unchanged:2,changed:1,missing:1,added:1,error:0});
 assert.deepEqual(report.files.map(x=>[x.path,x.status]),[['nested/changed.txt','changed'],['new.txt','added'],['old.txt','missing'],['same.txt','unchanged'],['写真.txt','unchanged']]);
 assert.deepEqual(progress,Array.from({length:8},(_,i)=>[i+1,8]));
 assert.deepEqual(report,await C.check(copy,await C.snapshot(original)));
});
test('direct comparison matches across different folder names',async()=>{
 const a=C.selectedFiles([file('one.txt','same','Original/one.txt')],true);
 const b=C.selectedFiles([file('one.txt','same','Backup/one.txt')],true);
 assert.equal((await C.compareFolders(a,b)).ok,true);
});
test('direct comparison rejects individual-file selections and unsafe paths before reads',async()=>{
 let reads=0;const read={name:'a.txt',size:1,arrayBuffer:async()=>{reads++;throw Error('unexpected');}};
 const a=C.selectedFiles([read],false);
 await assert.rejects(C.compareFolders(a,clean()),/SELECT_TWO_FOLDERS/);
 const bad={scope:'directory',files:new Map([['../bad',read]])};
 await assert.rejects(C.compareFolders(clean(),bad),/INVALID_PATH/);
 assert.equal(reads,0);
});
test('direct comparison handles unreadable source and copy differently',async()=>{
 const bad={name:'bad.txt',size:3,webkitRelativePath:'Original/bad.txt',arrayBuffer:async()=>{throw Error('read failed');}};
 const a=C.selectedFiles([bad],true),b=sel([['bad.txt','abc']]);
 await assert.rejects(C.compareFolders(a,b),/READ_ERROR/);
 const report=await C.compareFolders(b,a);
 assert.equal(report.ok,false);assert.equal(report.summary.error,1);
});
test('direct comparison cancels in both source and copy stages',async()=>{
 const a=clean(),b=clean();
 for(const at of [1,a.files.size+1]){
  const controller=new AbortController();
  await assert.rejects(C.compareFolders(a,b,{signal:controller.signal,onProgress:n=>{if(n===at)controller.abort();}}),/CANCELLED/);
 }
});
test('direct comparison rejects oversized source and reports oversized copy error',async()=>{
 let reads=0;const large={name:'big',size:C.MAX_FILE+1,webkitRelativePath:'Big/big',arrayBuffer:async()=>{reads++;throw Error('unexpected');}};
 const a=C.selectedFiles([large],true),b=sel([['big','small']]);
 await assert.rejects(C.compareFolders(a,b),/FILE_TOO_LARGE/);
 const report=await C.compareFolders(b,a);
 assert.equal(report.ok,false);assert.equal(report.summary.error,1);assert.equal(reads,0);
});

// Generate deterministic file slices without ever allocating a whole large file.
// The original arrayBuffer is deliberately unusable above the chunk size.
function virtualFile(size, name="video.bin"){
 const block=new Uint8Array(C.CHUNK_BYTES);
 for(let i=0;i<block.length;i++)block[i]=(i*17+31)&255;
 const stats={reads:0,max:0,offsets:[],whole:0};
 const f={name,size,webkitRelativePath:"Export/"+name,
   arrayBuffer:async()=>{stats.whole++;if(size>C.CHUNK_BYTES)throw Error("unbounded read");return block.slice(0,size).buffer;},
   slice:(a,b)=>{
     assert.ok(a>=0&&b>a&&b<=size&&a%C.CHUNK_BYTES===0);
     const n=b-a;assert.ok(n<=C.CHUNK_BYTES);stats.reads++;stats.max=Math.max(stats.max,n);stats.offsets.push(a);
     return {size:n,arrayBuffer:async()=>block.slice(0,n).buffer};
   }
 };
 const expected=()=>{const h=createHash("sha256");for(let off=0;off<size;off+=C.CHUNK_BYTES)h.update(block.subarray(0,Math.min(size-off,C.CHUNK_BYTES)));return h.digest("hex");};
 return {f,stats,expected};
}
test('streaming SHA-256 bundle is pinned and licensed',()=>{
 const body=html.match(/\/\* BEGIN_PINNED_SHA256_BUNDLE \*\/\n([\s\S]*?)\/\* END_PINNED_SHA256_BUNDLE \*\//)?.[1];
 assert.ok(body);
 assert.equal(createHash("sha256").update(body).digest("hex"),"330b811dde0b4b5f5e94477e51f3bee690b98c8d13a524119f25707066529fb8");
 assert.ok(html.includes("@noble/hashes 2.5.1")&&html.includes("Original license:")&&html.includes("46049eca89d373665b062ff5f28801736aa0d29c"));
});
test('streaming SHA-256 agrees with native hash at chunk boundaries',async()=>{
 for(const n of [0,1,55,56,63,64,C.CHUNK_BYTES-1,C.CHUNK_BYTES,C.CHUNK_BYTES+1,C.CHUNK_BYTES*2+19]){
   const {f,stats,expected}=virtualFile(n);
   assert.equal(await C.digest(f),expected(),String(n));
   assert.ok(stats.max<=C.CHUNK_BYTES);
   assert.equal(stats.whole,n<=C.CHUNK_BYTES?1:0);
 }
});
test('streaming SHA-256 handles files larger than the previous 128 MiB limit',async()=>{
 const size=129*1024*1024+19;
 const {f,stats,expected}=virtualFile(size);
 const progress=[];
 const h=await C.digest(f,undefined,(n,total)=>progress.push([n,total]));
 assert.equal(h,expected());assert.equal(stats.whole,0);
 assert.equal(stats.reads,Math.ceil(size/C.CHUNK_BYTES));assert.equal(stats.max,C.CHUNK_BYTES);
 assert.deepEqual(progress.at(-1),[size,size]);
 assert.ok(progress.every((x,i)=>x[1]===size&&(!i||x[0]>progress[i-1][0])));
});
test('streaming SHA-256 rejects a short or unreadable slice',async()=>{
 const {f}=virtualFile(C.CHUNK_BYTES+1);
 const slice=f.slice;
 f.slice=(a,b)=>a===0?{size:b-a,arrayBuffer:async()=>new ArrayBuffer(1)}:slice(a,b);
 await assert.rejects(C.digest(f),/READ_ERROR/);
 f.slice=()=>({size:C.CHUNK_BYTES,arrayBuffer:async()=>{throw Error("read failure");}});
 await assert.rejects(C.digest(f),/READ_ERROR/);
});
test('streaming SHA-256 cancels within a large file and never reads the next chunk',async()=>{
 const {f,stats}=virtualFile(3*C.CHUNK_BYTES+1);
 const controller=new AbortController();
 await assert.rejects(C.digest(f,controller.signal,n=>{if(n===C.CHUNK_BYTES)controller.abort();}),/CANCELLED/);
 assert.equal(stats.reads,1);assert.equal(stats.whole,0);
});
test('streaming SHA-256 fallback works for small inputs without Web Crypto',async()=>{
 const original=Object.getOwnPropertyDescriptor(globalThis,"crypto");
 try{
   Object.defineProperty(globalThis,"crypto",{value:undefined,configurable:true});
   assert.equal(await C.digest(file("empty","")),"e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855");
   assert.equal(await C.digest(file("a","abc")),known);
   const large=virtualFile(C.CHUNK_BYTES+1);assert.equal(await C.digest(large.f),large.expected());
 }finally{if(original)Object.defineProperty(globalThis,"crypto",original);else delete globalThis.crypto;}
});
test('streaming SHA-256 is shared by snapshot, check and direct compare',async()=>{
 const {f,expected}=virtualFile(C.CHUNK_BYTES+33);
 const a=C.selectedFiles([f],true),b=C.selectedFiles([virtualFile(f.size).f],true);
 const progress=[];
 const manifest=await C.snapshot(a,{onBytes:(name,n,total)=>progress.push([name,n,total])});
 assert.equal(manifest.files[0].sha256,expected());
 assert.deepEqual(progress.at(-1),[f.name,f.size,f.size]);
 assert.equal((await C.check(b,manifest)).ok,true);
 const stages=[];
 assert.equal((await C.compareFolders(a,b,{onBytes:(name,n,total,stage)=>stages.push(stage)})).ok,true);
 assert.deepEqual([...new Set(stages)],["source","copy"]);
});

test('Unicode case folding is pinned and shares the complete Python table',()=>{
 const raw=html.match(/\/\* BEGIN_UNICODE_CASE_FOLD_JSON \*\/\nconst CASE_FOLD = Object.freeze\(([^\n]+)\);\n\/\* END_UNICODE_CASE_FOLD_JSON \*\//)?.[1];
 assert.ok(raw);
 assert.equal(C.CASE_FOLD_VERSION,'16.0.0');
 assert.equal(createHash('sha256').update(raw).digest('hex'),'2ec4e9893711379017c5d0365e3f703852b06ad6e6afae45009ee40a9c19f7ba');
 assert.ok(html.includes('UNICODE LICENSE V3')&&html.includes('https://www.unicode.org/Public/16.0.0/ucd/CaseFolding.txt'));
 const table=JSON.parse(raw);
 assert.equal(Object.keys(table).length,1557);
 const py=spawnSync(process.env.PYTHON||'python',['-B','-c',
   'import json; from unicode_casefold import CASE_FOLD; print(json.dumps(dict(CASE_FOLD), ensure_ascii=True))'],
   {encoding:'utf8',cwd:fileURLToPath(new URL('.',import.meta.url))});
 assert.equal(py.status,0,py.stderr);
 assert.deepEqual(table,JSON.parse(py.stdout));
 for(const [source,expected] of Object.entries(table)){
   assert.equal(C.fold(source),expected,source);
   assert.equal(C.fold(expected),expected,source);
 }
});

test('Unicode path collision regressions agree with Python and preserve exact names',async()=>{
 const cases=[
  {paths:['Straße.txt','STRAẞE.txt'],accepted:false},
  {paths:['I.txt','\u0131.txt'],accepted:true},
  {paths:['\u00e9.txt','e\u0301.txt'],accepted:true},
  {paths:['\u1c89.txt','\u1c8a.txt'],accepted:false},
  {paths:['\u{10d50}.txt','\u{10d70}.txt'],accepted:false}
 ];
 const py=spawnSync(process.env.PYTHON||'python',['-B','-c',[
  'import json, sys',
  'from manifest_check import validate_entries, SCHEMA',
  'results=[]',
  'for item in json.load(sys.stdin):',
  '    manifest={"schema":SCHEMA,"files":[{"path":p,"size":0,"sha256":"a"*64} for p in item["paths"]]}',
  '    try:',
  '        validate_entries(manifest)',
  '        results.append(True)',
  '    except ValueError:',
  '        results.append(False)',
  'print(json.dumps(results))'
 ].join('\n')],{encoding:'utf8',input:JSON.stringify(cases),cwd:fileURLToPath(new URL('.',import.meta.url))});
 assert.equal(py.status,0,py.stderr);
 assert.deepEqual(JSON.parse(py.stdout),cases.map(item=>item.accepted));
 for(const item of cases){
  const manifest={schema:C.V1,files:item.paths.map(path=>({path,size:0,sha256:'a'.repeat(64)}))};
  if(!item.accepted){
   assert.throws(()=>C.validateManifest(manifest),/CONFLICTING_PATH/);
   assert.throws(()=>sel(item.paths.map(path=>[path,'']),false),/CONFLICTING_PATH/);
  }else{
   assert.deepEqual([...C.validateManifest(manifest).records.keys()],item.paths);
   const result=await C.snapshot(sel(item.paths.map(path=>[path,'']),false));
   assert.deepEqual(new Set(result.files.map(entry=>entry.path)),new Set(item.paths));
  }
 }
 assert.throws(()=>sel([['Straße/a','a'],['STRAẞE/b','b']]),/CONFLICTING_PATH/);
});

test('Unicode default folding handles expansion, Turkic I and Cherokee without normalization',()=>{
 for(const [source,expected] of [
  ['Straße STRAẞE','strasse strasse'],['I ı İ','i ı i\u0307'],
  ['é e\u0301','é e\u0301'],['Σ σ ς','σ σ σ'],['ﬃ','ffi'],
  ['Ꭰ ꭰ','Ꭰ Ꭰ'],['\u{10400}','\u{10428}'],['写真😀','写真😀']
 ])assert.equal(C.fold(source),expected);
});

test('snapshot and report paths use Python code point order for supplementary characters',async()=>{
 const names=['😀.txt','\ue000.txt','\ufffd.txt','\u{10000}.txt','a😀.txt','a\ue000.txt','a.txt','aa.txt'];
 const expected=['a.txt','aa.txt','a\ue000.txt','a😀.txt','\ue000.txt','\ufffd.txt','\u{10000}.txt','😀.txt'];
 const py=spawnSync(process.env.PYTHON||'python',['-B','-c',
  'import json, sys; print(json.dumps(sorted(json.load(sys.stdin))))'],{encoding:'utf8',input:JSON.stringify(names)});
 assert.equal(py.status,0,py.stderr);assert.deepEqual(JSON.parse(py.stdout),expected);
 assert.deepEqual([...names].sort(C.cmp),expected);
 const selection=sel(names.map(name=>[name,'same']),false);
 const baseline=await C.snapshot(selection);
 assert.deepEqual(baseline.files.map(entry=>entry.path),expected);
 const report=await C.check(selection,baseline);
 assert.equal(report.ok,true);assert.deepEqual(report.files.map(entry=>entry.path),expected);
 assert.equal(C.cmp('😀','😀'),0);assert.equal(C.cmp('a','aa'),-1);assert.equal(C.cmp('aa','a'),1);
});

test('streaming SHA-256 preserves order across different chunk contents',async()=>{
 const bytes=new Uint8Array(C.CHUNK_BYTES*2+41);
 for(let i=0;i<bytes.length;i++)bytes[i]=(Math.floor(i/C.CHUNK_BYTES)*71+i*13+19)&255;
 const input=new File([bytes],'distinct.bin');
 assert.equal(await C.digest(input),createHash('sha256').update(bytes).digest('hex'));
});
