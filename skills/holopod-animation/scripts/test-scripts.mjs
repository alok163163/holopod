import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {cpSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {fileURLToPath} from 'node:url';
import {spawnSync} from 'node:child_process';
import {compilePrompt} from './compile-prompt.mjs';
import {validateArtifact, validateArtifacts} from './validate-artifacts.mjs';
import {checkVideoQuality} from './check-video-quality.mjs';

const here = fileURLToPath(new URL('.', import.meta.url));
const bytes = path => readFileSync(new URL(path, import.meta.url));
const fixtures = JSON.parse(bytes('baselines/offline-test-fixtures.json'));
let passed = 0;
function test(label, fn) {
  fn();
  console.log('PASS ' + label);
  passed++;
}
const names = ['character','motion-plan','generation-task','device-profile','quality-report'];
for (const name of names) test(name + ' schema identical (bytes + structure)', () => {
  const bundled = bytes('../schemas/' + name + '.json');
  assert.equal(createHash('sha256').update(bundled).digest('hex'), fixtures.schemaHashes[name + '.json']);
  assert.equal(JSON.parse(bundled).$id, 'urn:holopod:' + name + ':v1');
});
const {character, 'motion-plan':plan, 'device-profile':device, 'quality-report':quality, task} = fixtures;
const manifest = {manifestId:task.manifestId, orderId:task.orderId, batchId:task.batchId, tasks:[task]};
const plans = Object.keys(device.states).map(state => ({...plan, planId:'PLAN-' + state, state,
  impactDelayMs: state === 'BEAT' ? 100 : null}));
const bundle = {character, plans, device, task, quality};
const options = {scope:'internal_preview', modelVersion:'test-model', manifestId:'M', orderId:'O', batchId:'B'};
const compile = (c = character, p = plan, opts = options) => compilePrompt(c,p,device,opts);
const compiled = compile();
const rightsRecord = JSON.parse(bytes('baselines/rights-registry.json')).find(r => r.characterId === character.characterId);
const allowedScopes = ['internal_preview','device_test','commercial_delivery'];
const testRights = [{...rightsRecord, allowedScopes, operationalObligations:[
  '已许可当前用途','允许商用','已批准商业交付','须保留作者署名','许可设备测试','已批准上机'
]}];
function compileWithScope(scope, restriction) {
  return compilePrompt({...character,rights:{...character.rights,scope,restrictions:[restriction]}},plan,device,
    {...options,scope},testRights);
}
for (const path of ['/dir/ file.png','/tmp/ a.mp4','assets/ file.png','/ a/b','/ a','/a/ b','/srv/secret/a.png','/custom/dir','/root/k','/work/p','assets/raw/clip.mp4','foo/bar','foo/bar.ext','dir/sub']) {
  test('unconventional or relative path rejected', () => assert.throws(() => compile(character,{...plan,gaze:path}), /脱敏/));
}
for (const fraction of ['3/4侧转','1/2','16/9','9/21']) {
  test('numeric fraction ' + fraction, () => assert.ok(compile(character,{...plan,gaze:fraction}).promptSnapshot.text.includes(fraction)));
}
for (const value of ['向左 / 向右','中文目录 / 文件','角色素材 / 备份.png']) {
  test('reject spaced slash: ' + value, () => assert.throws(() => compile(character,{...plan,gaze:value}), /脱敏/));
}
for (const scope of allowedScopes) {
  test('approved asset and scope ' + scope, () => compileWithScope(scope,'已许可当前用途'));
}
for (const restriction of ['禁止对外销售','不可售卖','不得盈利','禁止变现','仅限个人','仅限学习','仅限测试','仅作演示','不可对外分发',
  'personal use only','for testing only','demo only','no resale','no monetization','not for sale']) {
  test('conflicting sales restriction ' + restriction, () => assert.throws(() => compileWithScope('commercial_delivery',restriction), /许可边界/));
}
for (const restriction of ['商业交付不在许可范围','商业用途未涵盖','商用需另行审批','商用须单独授权','商业使用除外',
  'commercial delivery requires separate approval','commercial use excluded','对外交付待确认','对外发布排除在外',
  'external distribution subject to prior consent','仅限上机','禁止盈利','不得售卖','仅限非商业展示','不得对外收费交付','禁止商业化变现','不可商用',
  'not for profit','no commercial distribution','不得付费交付','only for personal use']) {
  for (const origin of ['character','registry']) test(origin + ' restriction: ' + restriction, () => {
    const scope = 'commercial_delivery';
    const characterRule = origin === 'character' ? restriction : '允许商用';
    const registryRule = origin === 'registry' ? restriction : '允许商用';
    assert.throws(() => compilePrompt({...character,rights:{...character.rights,scope,restrictions:[characterRule]}},plan,device,
      {...options,scope},[{...testRights[0],restrictions:[registryRule]}]), /许可边界/);
  });
}
test('compatible independent restrictions preserve approved commercial use', () => {
  const scope = 'commercial_delivery';
  compilePrompt({...character,rights:{...character.rights,scope,restrictions:['已批准商业交付']}},plan,device,
    {...options,scope},[{...testRights[0],restrictions:['不得披露个人资料']}]);
});
test('approved commercial use with technical and attribution requirements', () => {
  const scope = 'commercial_delivery';
  compilePrompt({...character,rights:{...character.rights,scope,restrictions:['须保留作者署名']}},plan,device,
    {...options,scope},[{...testRights[0],restrictions:['需以指定帧率导出']}]);
});
const approvedTerms = ['商业交付须保留作者署名','商业交付需以指定帧率导出'];
function compileReviewedTerms(scope, characterTerms, row = {}) {
  return compilePrompt({...character,rights:{...character.rights,scope,restrictions:characterTerms}},plan,device,
    {...options,scope},[{...rightsRecord,allowedScopes:[scope],operationalObligations:approvedTerms,...row}]);
}
test('exactly registered commercial delivery obligations allow a draft', () => {
  const result = compileReviewedTerms('commercial_delivery',approvedTerms);
  assert.equal(result.generationTask.attempts[0].status,'DRAFT');
});
test('legacy internal-preview grant permits a separate commercial prohibition', () => {
  compileReviewedTerms('internal_preview',character.rights.restrictions,{restrictions:['仅限内部预览，禁止商用']});
});
test('trusted denial of the internal preview grant is rejected', () => {
  assert.throws(() => compileReviewedTerms('internal_preview',character.rights.restrictions,{
    restrictions:['Internal preview is barred']}), /登记条款与内部预览许可边界冲突/);
});
for (const [scope, term] of [
  ['commercial_delivery','Commercial use is barred'], ['device_test','Device testing is barred'],
  ['commercial_delivery','商业交付不在许可范围'], ['commercial_delivery','商用需另行审批'],
  ['commercial_delivery','commercial delivery requires separate approval'], ['device_test','上机须经重新核准']
]) {
  test('unregistered character clause: ' + term, () => {
    assert.throws(() => compileReviewedTerms(scope,[term]), /未在登记表/);
  });
  for (const key of ['restrictions','operationalObligations']) test('trusted ' + key + ': ' + term, () => {
    const approved = '须按指定帧率导出';
    const row = {operationalObligations:[approved],[key]:[approved,term]};
    assert.throws(() => compileReviewedTerms(scope,[approved],row), /登记条款.*许可边界冲突/);
  });
}
for (const scope of ['device_test','commercial_delivery']) {
  test('unreviewed addition rejected even alongside an approved obligation: ' + scope, () => {
    assert.throws(() => compileReviewedTerms(scope,[...approvedTerms,'须先取得风铃回响凭据']), /未在登记表/);
  });
}
test('allowed and disallowed scopes must be disjoint even outside requested scope', () => {
  assert.throws(() => compileReviewedTerms('commercial_delivery',approvedTerms,{
    allowedScopes,disallowedScopes:['device_test']}), /用途重叠/);
});
test('legacy restrictions cannot grant an unregistered execution requirement', () => {
  assert.throws(() => compileReviewedTerms('commercial_delivery',['保留原始帧率'],{
    restrictions:['保留原始帧率'],operationalObligations:[]}), /未在登记表/);
});
for (const restriction of ['设备测试不在许可范围','上机须另行授权','device testing subject to prior approval']) {
  for (const origin of ['character','registry']) test(origin + ' device restriction: ' + restriction, () => {
    const scope = 'device_test';
    const characterRule = origin === 'character' ? restriction : '已批准上机';
    const registryRule = origin === 'registry' ? restriction : '已批准上机';
    assert.throws(() => compilePrompt({...character,rights:{...character.rights,scope,restrictions:[characterRule]}},plan,device,
      {...options,scope},[{...testRights[0],restrictions:[registryRule]}]), /许可边界/);
  });
}
for (const limit of ['仅限预览','仅限内部','preview only','internal only']) test('registry restricts device test: ' + limit, () => {
  const scope = 'device_test';
  assert.throws(() => compilePrompt({...character,rights:{...character.rights,scope,restrictions:['许可设备测试']}},plan,device,
    {...options,scope},[{...testRights[0],restrictions:[limit]}]), /许可边界/);
});
for (const restriction of ['仅限内部预览','仅限个人演示']) {
  test('conflicting device restriction ' + restriction, () => assert.throws(() => compileWithScope('device_test',restriction), /许可边界/));
}
for (const basisRef of ['<REDACTED>','[REDACTED]','REDACTED','***','待补','待审','待确认','未登记','UNREGISTERED-01']) {
  test('reject masked or unregistered rights basis', () => assert.throws(() => compile({...character,rights:{...character.rights,basisRef}})));
}
for (const patch of [{allowedScopes:['device_test']},{assetSha256:'1'.repeat(64)},{characterId:'OTHER'},{reviewStatus:'pending'}]) {
  test('registry binding ' + Object.keys(patch)[0], () => assert.throws(() =>
    compilePrompt(character,plan,device,options,[{...rightsRecord,...patch}]), /审权登记/));
}
test('registry cannot be supplied in request options', () => assert.throws(() => compile(character,plan,{...options,rightsRegistry:testRights})));
for (const [source,keys] of [[character,['observableFacts','confirmedPersonality','creativeChoices','visibleClothing','unknownViews','motionLimits']],
  [plan,['observableFacts','confirmedSettings','creativeChoices','actionOrder']]]) {
  for (const key of keys) test('reject blank text in ' + key, () => {
    const invalid = {...source,[key]:['  ']};
    assert.throws(() => source === plan ? compile(character,invalid) : compile(invalid), /空白/);
  });
}
test('section two declares default and first/last input roles', () => {
  assert.ok(compiled.promptSnapshot.text.includes('投喂角色：reference_image'));
  assert.ok(compilePrompt(character,plan,device,{...options,inputRole:'first_last_frame'},
    [{...rightsRecord,sourceViewType:'single_front_anchor'}]).promptSnapshot.text.includes('投喂角色：first_last_frame'));
});
test('invalid input role rejected', () => assert.throws(() => compile(character,plan,{...options,inputRole:'other'})));
for (const sourceViewType of ['three_view','single_front_raw',undefined]) test('first/last requires registered anchor: ' + sourceViewType, () => {
  const row = {...rightsRecord,sourceViewType};
  if (sourceViewType === undefined) delete row.sourceViewType;
  assert.throws(() => compilePrompt(character,plan,device,{...options,inputRole:'first_last_frame'},[row]), /锚点图/);
});
test('character cannot declare source type', () => assert.throws(() => compile({...character,
  reference:{...character.reference,viewType:'single_front_anchor'}},plan,{...options,inputRole:'first_last_frame'})));
for (const playMode of ['loop','loop_or_transition']) {
  test('reject BEAT ' + playMode + ' in validation and compilation', () => {
    const invalid = structuredClone(device);
    invalid.states.BEAT.playMode = playMode;
    assert.throws(() => validateArtifact('device-profile',invalid));
    assert.throws(() => compilePrompt(character,plan,invalid,options));
  });
}
test('SKILL.md built-in JSON examples compile to a valid six-section draft', () => {
  const blocks = [...bytes('../SKILL.md').toString().matchAll(/^`{3}json\s*\n([\s\S]*?)^`{3}/gm)]
    .map(m => JSON.parse(m[1]));
  const character = blocks.find(v => v.rights);
  const plan = blocks.find(v => v.state === 'STRONG');
  assert.ok(plan.depth.includes('3/4'));
  const {promptSnapshot,generationTask} = compile(character, plan);
  validateArtifact('generation-task',generationTask);
  assert.deepEqual(promptSnapshot.text.match(/^【段.*】$/gm), [
    '【段1·设备共用画面约束】','【段2·图源与角色身份锁定】','【段3·空间层次与防刚体约束】',
    '【段4·本态表演剧本】','【段5·本态有形特效】','【段6·精准负向约束】']);
});
for (const restriction of ['禁止商用','禁商用','不可商用','不得用于商业','禁止商业','仅限内部','仅限预览','非商','non-commercial','internal only','仅限设备测试']) {
  test('commercial conflict: ' + restriction, () => assert.throws(() => compileWithScope('commercial_delivery',restriction), /许可边界/));
}
for (const basisRef of ['',' ','TBD','TODO','RIGHTS-PLACEHOLDER-01','待补','待审','NONE','N/A']) {
  test('invalid rights basis: ' + JSON.stringify(basisRef), () => assert.throws(() => compile({...character,
    rights:{...character.rights,basisRef}})));
}
test('unrecognized paid_generation scope rejected', () => assert.throws(() => compile(character,plan,{...options,scope:'paid_generation'})));
for (const privateValue of ['C:/Users/demo','/home/demo/work','\\\\\\\\server\\\\share','wxid_sample','example@example.test','Bearer EXAMPLE','api_key=EXAMPLE']) {
  test('sensitive text rejected', () => assert.throws(() => compile(character,{...plan,gaze:privateValue})));
}
test('fresh authorized media uses its own format and timing', () => {
  const fresh = structuredClone(device);
  Object.assign(fresh,{profileId:'NEW-IP',fps:30,width:960,height:960,codec:'h264',audio:'none'});
  for (const [state,m] of Object.entries(fresh.states)) Object.assign(m,{fileName:state + '-fresh.mp4',
    fileSha256:createHash('sha256').update(state).digest('hex'),exportFrames:150,exportDurationMs:5000,containerDurationMs:5000});
  fresh.states.STRONG.fileName = device.states.STRONG.fileName;
  validateArtifact('device-profile',fresh);
  const bad = structuredClone(fresh);
  bad.states.BEAT.exportFrames++;
  assert.throws(() => validateArtifact('device-profile',bad));
  fresh.profileId = 'thirdEdition';
  assert.throws(() => validateArtifact('device-profile',fresh));
});
test('deterministic text, UTF-8 digest, key and unsigned DRAFT', () => {
  assert.deepEqual(compile(), compiled);
  assert.deepEqual(compile(character, Object.fromEntries(Object.entries(plan).reverse())), compiled);
  const {promptSnapshot, generationTask:t} = compiled;
  assert.equal(createHash('sha256').update(promptSnapshot.text,'utf8').digest('hex'), promptSnapshot.sha256);
  assert.equal(compiled.contentIdempotencyKey,t.idempotencyKey);
  const [a] = t.attempts;
  assert.deepEqual(a.history,[{status:'DRAFT',evidenceRef:null}]);
  assert.equal(a.status,'DRAFT');
  for (const k of ['requestSeal','redrawApproval','providerTaskId']) assert.equal(a[k],null);
  assert.ok(!promptSnapshot.text.includes(character.rights.basisRef));
});
for (const change of [{seed:2},{generateAudio:true},{modelVersion:'model2'},{skillVersion:'1.1'}]) {
  test(Object.keys(change)[0] + ' changes content key', () =>
    assert.notEqual(compile(character,plan,{...options,...change}).contentIdempotencyKey,compiled.contentIdempotencyKey));
}
test('motion changes text hash and key', () => {
  const change = compile(character,{...plan, gaze:'向左'});
  assert.notEqual(change.promptSnapshot.sha256,compiled.promptSnapshot.sha256);
  assert.notEqual(change.contentIdempotencyKey,compiled.contentIdempotencyKey);
});
for (const [label,patch] of [['pending',{reviewStatus:'pending'}],['denied',{reviewStatus:'denied'}],
  ['unauthorized marker',{restrictions:['未经授权']}],['missing scope',{scope:undefined}]]) {
  test('reject ' + label, () => assert.throws(() => compile({...character, rights:{...character.rights,...patch}})));
}
test('reject scope mismatch', () => assert.throws(() => compile(character,plan,{...options,scope:'device_test'})));
test('reject private prompt input', () => assert.throws(() => compile(character,{...plan,gaze:'contact@example.test'})));
test('complete character, seven states and linked report', () => assert.ok(validateArtifacts(bundle).valid));
for (const [label,mutate] of [
  ['missing state', b => b.plans.pop()], ['duplicate state', b => b.plans[0] = b.plans[1]],
  ...['observableFacts','confirmedSettings','creativeChoices'].map(k => ['missing ' + k, b => delete b.plans[1][k]]),
  ['invalid state', b => b.plans[0].state = 'LOUD'], ['foreign character', b => b.plans[1].characterId = 'OTHER'],
  ['invalid task status', b => b.task.attempts[0].status = 'ACCEPTED'],
  ['broken request seal', b => b.task.attempts[0].requestSeal = null],
  ['altered device baseline', b => b.device.states.BEAT.fileSha256 = '0'.repeat(64)],
  ['unlinked quality report', b => b.quality.attemptId = 'OTHER'],
  ['device verdict without recording', b => b.quality.deviceRecordingRef = null]
]) test('reject ' + label, () => {
  const b = structuredClone(bundle);
  mutate(b);
  assert.throws(() => validateArtifacts(b));
});
const probe = {state:'BEAT', ...Object.fromEntries(['container','width','height','fps','codec','audio','pixelFormat']
  .map(k => [k,device[k]])), ...Object.fromEntries(['exportFrames','exportDurationMs','containerDurationMs']
  .map(k => [k,device.states.BEAT[k]])), reportId:'QC', logicalTaskId:task.logicalTaskId,
  attemptId:quality.attemptId, originalClipRef:'CLIP', deviceRecordingRef:null,
  triggerLatencyMs:null, impactLatencyMs:null, devicePlaybackMs:null};
test('linked quality probe uses the completed task and matching state', () => {
  const state = task.identity.state;
  const linked = {...probe, state};
  for (const k of ['exportFrames','exportDurationMs','containerDurationMs']) linked[k] = device.states[state][k];
  assert.equal(checkVideoQuality(linked,device,manifest).issues.length,0);
  assert.throws(() => checkVideoQuality(probe,device,manifest), /探测状态/);
});
const check = (change, registry) => checkVideoQuality({...probe,...change},device,undefined,registry);
test('offline media pass, device pending', () => {
  const q = check({});
  validateArtifact('quality-report',q);
  assert.ok(q.checks.every(c => c.result === (c.source === 'device' ? 'pending' : 'pass')));
});
for (const change of [{width:960},{height:960},{fps:25},{codec:'h264'},{container:'mov'},{audio:'none'},
  {exportFrames:96},{exportDurationMs:4040},{containerDurationMs:4030}]) {
  test('detect ' + Object.keys(change)[0], () => assert.ok(check(change).issues.length));
}
test('reject device measurement without recording', () => assert.throws(() => check({impactLatencyMs:80}), /实拍/));
const captureArchive = {assetAlias:'REC',sha256:createHash('sha256').update('synthetic capture').digest('hex'),
  capturedAt:'2026-12-01T10:00:00Z',deviceModel:'DEMO',firmwareVersion:'1.0'};
const captureRow = {...captureArchive,state:probe.state, originalClipRef:probe.originalClipRef,
  logicalTaskId:probe.logicalTaskId,attemptId:probe.attemptId};
for (const archive of [undefined,{...captureArchive,sha256:'0'.repeat(64)},{...captureArchive,assetAlias:'OTHER'},
  {...captureArchive,capturedAt:'2026-02-30T00:00:00Z'},{...captureArchive,firmwareVersion:''}]) {
  test('reject missing, placeholder or unbound capture metadata', () => assert.throws(() => check({
    captureArchive:archive, deviceRecordingRef:'REC',triggerLatencyMs:80,devicePlaybackMs:100,impactLatencyMs:100})));
}
const registeredCapture = JSON.parse(bytes('baselines/capture-archive-registry.json'))[0];
const metadata = Object.fromEntries(['assetAlias','sha256','capturedAt','deviceModel','firmwareVersion']
  .map(key => [key, registeredCapture[key]]));
const {state} = registeredCapture;
const registeredProbe = {...probe,state,deviceRecordingRef:registeredCapture.assetAlias,originalClipRef:registeredCapture.originalClipRef,
  captureArchive:metadata,triggerLatencyMs:80,impactLatencyMs:95,devicePlaybackMs:100};
for (const key of ['exportFrames','exportDurationMs','containerDurationMs']) registeredProbe[key] = device.states[state][key];
test('five archive fields match registered capture and task state', () =>
  assert.ok(check(registeredProbe).checks.every(c => c.result === 'pass')));
test('nested task fields rejected in five-field archive', () =>
  assert.throws(() => check({...registeredProbe,captureArchive:registeredCapture}), /五项/));
test('standalone capture cannot be reused in another state', () =>
  assert.throws(() => check({...registeredProbe,state:'IDLE'}), /实拍归档与成片归属/));
test('full report binds archive to task state', () =>
  assert.throws(() => validateArtifacts(bundle,'full',[{...registeredCapture,state:'IDLE'}]), /实拍归档与成片归属/));
test('fabricated archive rejected', () => assert.throws(() => check({...registeredProbe,captureArchive,deviceRecordingRef:'REC'})));
for (const key of Object.keys(metadata)) test('capture archive binding ' + key, () => {
  assert.throws(() => check({...registeredProbe,captureArchive:{...metadata,[key]:'OTHER'}}));
});
for (const key of ['logicalTaskId','attemptId','originalClipRef']) test('reject capture replay changing ' + key, () => {
  assert.throws(() => check({...registeredProbe,[key]:'OTHER'}));
});
test('bare ref without measurements also requires archive', () => assert.throws(() => check({deviceRecordingRef:'REC'})));
for (const playback of [100,probe.exportDurationMs + 100]) {
  const end = Math.min(playback,probe.exportDurationMs);
  for (const offset of [-1,0,1,end-1,end,end+1]) {
    test('impact window ' + end + ' ms, offset ' + offset, () => {
      const q = check({captureArchive,deviceRecordingRef:'REC',triggerLatencyMs:80,impactLatencyMs:80+offset,devicePlaybackMs:playback},[captureRow]);
      assert.equal(q.checks.at(-1).result, offset < 0 || offset > end ? 'fail' : 'pass');
      validateArtifact('quality-report',q);
    });
  }
}

const tmp = mkdtempSync(join(tmpdir(),'holopod-selftest-'));
try {
  const install = join(tmp,'installed');
  cpSync(join(here,'..'),install,{recursive:true});
  const put = (name, value) => {
    const path = join(tmp,name + '.json');
    writeFileSync(path,JSON.stringify(value));
    return path;
  };
  const cli = (script,args,expected) => {
    const p = spawnSync(process.execPath,[join(install,'scripts',script + '.mjs'),...args],{encoding:'utf8',cwd:tmp});
    assert.equal(p.status,expected,p.stderr);
    if (expected === 1) { assert.ok(p.stderr.trim()); return; }
    return JSON.parse(p.stdout);
  };
  const c = put('character',character), p = put('single-plan',plan);
  put('motion-plan',plans);
  test('installed draft CLI: seven-state array only', () => assert.ok(cli('validate-artifacts',['--mode','draft',tmp],0).valid));
  const individual = join(tmp,'motion-plans');
  mkdirSync(individual);
  for (const p of plans) writeFileSync(join(individual,p.state + '.json'),JSON.stringify(p));
  test('both equivalent seven-state inputs', () => cli('validate-artifacts',['--mode','draft',tmp],0));
  rmSync(join(tmp,'motion-plan.json'));
  test('installed draft CLI: seven individual files', () => cli('validate-artifacts',['--mode','draft',tmp],0));
  writeFileSync(join(individual,'BEAT.json'),JSON.stringify(plans[0]));
  test('individual duplicate state rejected', () => cli('validate-artifacts',['--mode','draft',tmp],1));
  rmSync(join(individual,'BEAT.json'));
  test('individual missing state rejected', () => cli('validate-artifacts',['--mode','draft',tmp],1));
  put('motion-plan',plans);
  rmSync(individual,{recursive:true});
  const d = put('device-profile',device);
  put('generation-task',manifest);
  put('quality-report',quality);
  test('compiler CLI', () => assert.deepEqual(cli('compile-prompt',[c,p,d,put('options',options)],0), compiled));
  test('validator CLI complete bundle', () => assert.ok(cli('validate-artifacts',[tmp],0).valid));
  test('full CLI rejects handwritten device pass with unregistered label', () => {
    put('quality-report',{...quality,issues:[],checks:[{item:'查看',source:'device',result:'pass'}],deviceRecordingRef:'UNREGISTERED'});
    cli('validate-artifacts',['--mode','full',tmp],1);
    put('quality-report',quality);
  });
  test('documented five-field capture CLI exits zero', () => {
    const report = cli('check-video-quality',[put('probe',registeredProbe),d],0);
    assert.ok(report.checks.every(c => c.result === 'pass'));
  });
  for (const field of ['deviceModel','firmwareVersion']) test('full CLI rejects mismatched ' + field, () => {
    put('device-profile',{...device,[field]:'OTHER'});
    cli('validate-artifacts',['--mode','full',tmp],1);
    put('device-profile',device);
  });
  test('explicit full CLI', () => assert.ok(cli('validate-artifacts',['--mode','full',tmp],0).valid));
  test('validator CLI missing state exits 1', () => {
    put('motion-plan',plans.slice(1));
    cli('validate-artifacts',[tmp],1);
  });
  test('quality CLI schema-valid report', () => validateArtifact('quality-report',
    cli('check-video-quality',[put('probe',probe),d],0)));
  test('quality CLI nonconforming probe exits 2 with report', () => assert.ok(
    cli('check-video-quality',[put('probe',{...probe,fps:30}),d],2).issues.length));
  for (const fileName of ['rights-registry','capture-archive-registry']) test('installed registry digest ' + fileName, () => {
    const file = join(install,'scripts','baselines',fileName + '.json');
    const original = readFileSync(file);
    writeFileSync(file, Buffer.concat([original,Buffer.from(' ')]));
    cli('compile-prompt',[c,p,d,put('options',options)],1);
    writeFileSync(file,original);
  });
} finally {
  rmSync(tmp,{recursive:true,force:true});
}
console.log('OK ' + passed + ' offline tests passed.');
