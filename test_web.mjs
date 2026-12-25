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
