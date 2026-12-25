import assert from 'node:assert/strict';
import { createHash, createPublicKey, verify } from 'node:crypto';
import { readFileSync, readdirSync } from 'node:fs';

const here = new URL('./', import.meta.url);
const read = path => JSON.parse(readFileSync(new URL(path, here), 'utf8'));
const names = ['character', 'motion-plan', 'generation-task', 'device-profile', 'quality-report'];
const isObject = value => value !== null && typeof value === 'object' && !Array.isArray(value);
const own = (object, key) => Object.hasOwn(object, key);
const uniqueStrings = value => Array.isArray(value) && value.every(x => typeof x === 'string') &&
  new Set(value).size === value.length;
const types = {
  object: isObject, array: Array.isArray, string: x => typeof x === 'string',
  boolean: x => typeof x === 'boolean', null: x => x === null,
  number: Number.isFinite, integer: Number.isInteger
};

// 严格检查仓库所用的 Draft 2020-12 子集；引入未实现关键字必须报错。
function checkSchema(s, path, root = s) {
  assert.ok(isObject(s) && Object.keys(s).length, path);
  for (const [key, v] of Object.entries(s)) {
    const at = path + '/' + key;
    switch (key) {
      case '$schema': assert.equal(v, 'https://json-schema.org/draft/2020-12/schema'); break;
      case '$id': case 'title': case 'description': assert.ok(typeof v === 'string' && v.length, at); break;
      case 'type': assert.ok(own(types, v), at); break;
      case 'allOf': case 'anyOf':
        assert.ok(Array.isArray(v) && v.length, at);
        v.forEach((child, i) => checkSchema(child, at + '/' + i, root));
        break;
      case '$ref':
        if (v === '#' && path.endsWith('/$defs/manifest/properties/tasks/items')) break;
        assert.ok(typeof v === 'string' && /^#\/\$defs\/\w+$/.test(v) &&
          own(root.$defs ?? {}, v.slice(8)), at);
        assert.ok(!path.includes('/$defs/'), '此子集不支持嵌套引用');
        break;
      case '$defs': case 'properties':
        assert.ok(isObject(v), at);
        Object.entries(v).forEach(([name, child]) => checkSchema(child, at + '/' + name, root));
        break;
      case 'required':
        assert.ok(uniqueStrings(v) && v.every(name => own(s.properties ?? {}, name)), at);
        break;
      case 'additionalProperties': assert.equal(v, false, at); break;
      case 'items': checkSchema(v, at, root); break;
      case 'minItems': case 'minLength': assert.ok(Number.isInteger(v) && v >= 0, at); break;
      case 'minimum': case 'maximum': assert.ok(Number.isFinite(v), at); break;
      case 'pattern': assert.equal(typeof v, 'string', at); new RegExp(v, 'u'); break;
      case 'enum': assert.ok(uniqueStrings(v) && v.length, at); break;
      default: throw Error(at + ' 未实现的关键字');
    }
  }
}

function validate(s, v, at = '$', root = s) {
  const fail = what => { throw Error(at + ' ' + what); };
  if (s.$ref) validate(s.$ref === '#' ? root : root.$defs[s.$ref.slice(8)], v, at, root);
  if (s.type && !types[s.type](v)) fail('类型不符 ' + s.type);
  if (s.enum && !s.enum.includes(v)) fail('非法枚举');
  if (typeof v === 'string') {
    if ([...v].length < (s.minLength ?? 0)) fail('字符串过短');
    if (s.pattern && !new RegExp(s.pattern, 'u').test(v)) fail('格式不符');
  }
  if (typeof v === 'number' && (v < (s.minimum ?? -Infinity) || v > (s.maximum ?? Infinity))) fail('超出数值范围');
  if (isObject(v)) {
    for (const key of s.required ?? []) if (!own(v, key)) fail('缺少 ' + key);
    for (const [key, value] of Object.entries(v)) {
      if (own(s.properties ?? {}, key)) validate(s.properties[key], value, at + '.' + key, root);
      else if (s.additionalProperties === false) fail('未知字段 ' + key);
    }
  }
  if (Array.isArray(v)) {
    if (v.length < (s.minItems ?? 0)) fail('条目不足');
    if (s.items) v.forEach((item, i) => validate(s.items, item, at + '[' + i + ']', root));
  }
  for (const branch of s.allOf ?? []) validate(branch, v, at, root);
  if (s.anyOf && !s.anyOf.some(branch => {
    try { validate(branch, v, at, root); return true; } catch { return false; }
  })) fail('不符合任一分支');
}

function canonical(v) {
  if (Array.isArray(v)) return v.map(canonical);
  if (!isObject(v)) return v;
  return Object.fromEntries(Object.keys(v).sort().map(k => [k, canonical(v[k])]));
}

const transitions = {
  DRAFT: ['APPROVED'], APPROVED: ['SUBMITTING'],
  SUBMITTING: ['SUBMITTING_UNKNOWN', 'SUBMITTED', 'REJECTED'],
  SUBMITTING_UNKNOWN: ['SUBMITTED', 'REJECTED', 'DEDUP_CONFIRMED'],
  DEDUP_CONFIRMED: [], SUBMITTED: ['SUCCEEDED', 'FAILED'], SUCCEEDED: [], FAILED: [], REJECTED: []
};

// Only the public verification keys for these synthetic, role-specific fixtures are distributed.
const trustedHumans = {
  'request-sealer-01': ['seal', "MCowBQYDK2VwAyEAQOM3/+7UJ8h9Krf3+ofcH2RSFGcXBF8i12PKi0F3+9w="],
  'reviewer-07': ['reconciliation', "MCowBQYDK2VwAyEA+Qspb7i03ziPdn8655q3u17zcpER1H2tcokVe/in710="],
  'approver-19': ['redraw', "MCowBQYDK2VwAyEAlLIRb/3ukNn0P9128m3yu+DdbHlsz7Q8NGs/5lo0mHs="]
};
function verifyDecision(record, person, role) {
  const identity = Object.hasOwn(trustedHumans, person) && trustedHumans[person];
  assert.ok(identity && identity[0] === role, '签署人未获独立人工角色授权');
  const key = createPublicKey({key:Buffer.from(identity[1], 'base64'), format:'der', type:'spki'});
  const {signature, ...payload} = record;
  assert.ok(verify(null, Buffer.from(JSON.stringify(canonical(payload)), 'utf8'), key,
    Buffer.from(signature, 'base64')), '签名与核对或审批内容不符');
}
const requestBaselines = read('fixtures/sealed-request-baselines.json');
function sameScope(left, right) {
  return left.manifestId === right.manifestId && left.orderId === right.orderId &&
    left.batchId === right.batchId;
}
function checkSeal(t, a) {
  const baseline = requestBaselines.find(b => sameScope(b,t) &&
    b.logicalTaskId === t.logicalTaskId && b.attemptId === a.attemptId);
  if (!baseline && !a.requestSeal && ['DRAFT','APPROVED'].includes(a.status)) return;
  assert.ok(baseline && a.requestSeal, '缺少该清单尝试的可信封存基线');
  const seal = a.requestSeal;
  verifyDecision(seal,seal.signerId,'seal');
  assert.deepEqual(seal,baseline,'请求封存签单与可信基线不符');
  assert.ok(seal.contentIdempotencyKey === t.idempotencyKey && seal.promptSha256 === a.promptSnapshot.sha256,
    '请求内容与提交前封存基线不符');
}
function checkReconciliation(r, a, t) {
  verifyDecision(r, r.reviewerId, 'reconciliation');
  assert.ok(sameScope(r,t), '对账单清单或订单批次归属不符');
  assert.ok(r.logicalTaskId === t.logicalTaskId && r.attemptId === a.attemptId &&
    r.contentKey === t.idempotencyKey, '对账单绑定错误');
  if (['unverified_timeout','not_found_unverified'].includes(r.verdict)) {
    assert.equal(a.status,'SUBMITTING_UNKNOWN','未确定受理结果，不允许此解冻，必须维持冻结');
  }
  if (r.verdict === 'confirmed_unaccepted') {
    assert.ok(a.providerTaskId === null && r.providerTaskId === null, '持有供应商作业号不可认定未受理');
  }
  if (r.verdict === 'confirmed_accepted_duplicate') {
    assert.ok(r.providerTaskId && r.providerTaskId === a.providerTaskId, '受理号与对账单不符');
    // SUBMITTED is the GET-only polling state in this schema.
    assert.ok(['SUBMITTED','SUCCEEDED','FAILED'].includes(a.status),
      '已确认受理的尝试必须进入续查或已结状态');
  }
}
function checkApproval(a, parent, t) {
  const r = parent.reconciliation;
  assert.equal(parent.providerTaskId, null, '已有供应商作业号，只能核查原任务');
  assert.ok(r && ((parent.status === 'REJECTED' && r.verdict === 'confirmed_unaccepted') ||
    (parent.status === 'DEDUP_CONFIRMED' && r.verdict === 'provider_dedup_guaranteed')),
    '父尝试无可重绘的确定对账结论');
  const approval = a.redrawApproval;
  assert.ok(approval, '缺少独立签署的授权');
  verifyDecision(approval, approval.approverId, 'redraw');
  assert.ok(sameScope(approval,t), '审批单清单或订单批次归属不符');
  assert.ok(approval.approverId !== r.reviewerId && approval.approvedAt >= r.checkedAt,
    '授权须独立且晚于核对');
  assert.ok(approval.logicalTaskId === t.logicalTaskId && approval.contentKey === t.idempotencyKey &&
    approval.parentAttemptId === parent.attemptId && approval.childAttemptId === a.attemptId &&
    approval.recordId === a.redrawApprovalRef && approval.reconciliationId === r.recordId,
    '授权未绑定该任务、内容、对账及父子尝试');
  assert.ok(approval.currency === t.currency && a.spentMinor + a.reservedMinor <= approval.maxCostMinor,
    '超过单次重绘授权金额');
  if (['DRAFT','APPROVED','SUBMITTING','SUBMITTING_UNKNOWN'].includes(a.status)) {
    assert.ok(a.reservedMinor > 0, '重绘缺少预算占款');
  }
}
function checkPrompt(snapshot, expectedHash) {
  const hash = createHash('sha256').update(snapshot.text, 'utf8').digest('hex');
  assert.ok(hash === snapshot.sha256 && hash === expectedHash, '提示词正文与摘要不符');
}

function checkTask(t) {
  checkPrompt(t.promptSnapshot, t.identity.parameters.promptSha256);
  const digest = createHash('sha256').update(JSON.stringify(canonical(t.identity))).digest('hex');
  assert.equal(t.idempotencyKey, digest, '幂等摘要与输入不符');
  assert.equal(t.redrawCount, t.attempts.length - 1, '重绘计数不符');
  assert.ok(t.redrawCount <= t.maxRedraws, '超过重绘授权次数');
  const completed = new Map();
  const attemptIds = new Set();
  const providerIds = new Set();
  const approvals = new Set();
  let total = 0;
  for (const [index, a] of t.attempts.entries()) {
    assert.ok(!attemptIds.has(a.attemptId), '尝试号重复');
    attemptIds.add(a.attemptId);
    checkPrompt(a.promptSnapshot, t.promptSnapshot.sha256);
    checkSeal(t,a);
    if (a.reconciliation) checkReconciliation(a.reconciliation, a, t);
    if (index === 0) assert.equal(a.redrawApproval, null, '首条尝试不可附重绘授权');
    if (index === 0) assert.equal(a.redrawOf, null, '首条尝试不可重绘');
    else {
      assert.equal(completed.size, index, '存在冻结或未结尝试');
      assert.ok(completed.has(a.redrawOf) && a.originalTaskId === t.logicalTaskId, '重绘父任务错误');
      assert.ok(a.redrawApprovalRef && !approvals.has(a.redrawApprovalRef), '重绘缺少独立授权');
      checkApproval(a, completed.get(a.redrawOf), t);
      approvals.add(a.redrawApprovalRef);
    }
    assert.equal(a.history[0].status, 'DRAFT', '起始状态错误');
    assert.equal(a.history.at(-1).status, a.status, '状态日志与快照不符');
    for (let i = 1; i < a.history.length; i++) {
      const prev = a.history[i - 1].status;
      const next = a.history[i];
      assert.ok(transitions[prev].includes(next.status), '非法迁移 ' + prev + ' -> ' + next.status);
      if (next.status === 'REJECTED') {
        assert.ok(a.reconciliation?.verdict === 'confirmed_unaccepted' &&
          next.evidenceRef === a.reconciliation.recordId, '解冻缺少明确未受理的签核依据');
      }
      if (prev === 'SUBMITTING_UNKNOWN') {
        const rec = a.reconciliation;
        assert.ok(rec && next.evidenceRef === rec.recordId, '解冻缺少对账依据');
        const resolvedStates = {confirmed_unaccepted:'REJECTED', confirmed_accepted_duplicate:'SUBMITTED',
          provider_dedup_guaranteed:'DEDUP_CONFIRMED'};
        assert.equal(next.status, resolvedStates[rec.verdict], '该对账结论不允许此解冻迁移');
      }
    }
    if (a.history.some(e => e.status === 'SUBMITTED')) assert.ok(a.providerTaskId, '受理缺少供应商任务号');
    if (a.providerTaskId) {
      assert.ok(!providerIds.has(a.providerTaskId), '供应商任务号重复');
      providerIds.add(a.providerTaskId);
    }
    if (!transitions[a.status].length) completed.set(a.attemptId, a);
    total += a.reservedMinor + a.spentMinor;
    assert.ok(Number.isSafeInteger(total) && total <= t.budgetLimitMinor, '总费用及占款超过预算');
  }
}

const mediaBaselineDigest = '10e51720f93cb0bc989d82e763f3f10a6fa70abc6262b374c85d3c9f4858d527';
function checkDevice(p) {
  assert.equal(p.probeBaselineSha256,mediaBaselineDigest,'探测基线摘要不符');
  assert.deepEqual(p.historicalEncodings,mediaBaseline.historicalEncodings,'历史编码或来源与实测基线不符');
  const reference = mediaBaseline.historicalEncodings.thirdEdition;
  for (const key of ['container','codec','width','height','audio','fps']) {
    assert.equal(p[key],reference[key],'播放样片编码与基线不符');
  }
  assert.equal(p.pixelFormat, mediaBaseline.pixelFormat, '历史像素格式与基线不符');
  for (const m of Object.values(p.states)) {
    const durationMs = Math.round(m.exportFrames * 1000 / p.fps);
    assert.ok(Math.abs(durationMs - m.exportDurationMs) <= 1, '导出帧数与恒帧率时长不符');
    // Historical container probes display hundredths of a second.
    assert.ok(m.containerDurationMs + 10 >= m.exportDurationMs, '容器时长短于视频轨');
    if (m.impactLatencyMs !== null) {
      assert.ok(m.triggerLatencyMs !== null && m.impactLatencyMs >= m.triggerLatencyMs,
        '击点不可早于首次响应');
      assert.notEqual(m.devicePlaybackMs, null, '实测击点缺少可见播放时长');
      const impactOffsetMs = m.impactLatencyMs - m.triggerLatencyMs;
      const effectiveDurationMs = Math.min(m.devicePlaybackMs, m.exportDurationMs);
      assert.ok(impactOffsetMs <= effectiveDurationMs, '击点晚于播放或视频时间窗');
    }
  }
  for (const clip of mediaBaseline.clips.filter(x => x.group === 'thirdEdition')) {
    for (const k of ['fileName','fileSha256','exportFrames','exportDurationMs','containerDurationMs']) {
      assert.equal(p.states[clip.state][k],clip[k],'七态素材映射与探测基线不符');
    }
  }
  const a = p.safeArea;
  const bounds = Object.values(a);
  if (p.status === 'confirmed' || bounds.some(v => v !== null)) {
    assert.ok(bounds.every(Number.isFinite) && a.left < a.right && a.top < a.bottom, '可视区无效');
  }
  const files = Object.values(p.states).map(x => x.fileName.toLowerCase());
  assert.equal(new Set(files).size, files.length, '七态文件重名');
  if (p.status === 'confirmed') {
    assert.ok(p.deviceModel && p.firmwareVersion && p.measurementRef, '缺少实测身份或记录');
    for (const m of Object.values(p.states)) {
      assert.ok(m.devicePlaybackMs > 0 && m.triggerLatencyMs !== null, '缺少实机记录');
    }
    assert.ok(p.states.BEAT.impactLatencyMs !== null, '缺少鼓点击点测量');
  }
}

function checkLedger(manifest) {
  const schema = schemas['generation-task'];
  validate(schema.$defs.manifest,manifest,'manifest',schema);
  const {tasks} = manifest;
  const keys = new Set(), byId = new Map();
  for (const t of tasks) {
    assert.ok(sameScope(t,manifest),'任务与清单或订单批次归属不符');
    checkTask(t);
    assert.ok(!byId.has(t.logicalTaskId), '清单逻辑任务重复');
    assert.ok(!keys.has(t.idempotencyKey), '同清单不同逻辑任务复用内容幂等键');
    keys.add(t.idempotencyKey);
    byId.set(t.logicalTaskId, t);
  }
  return byId;
}
function checkQuality(q, ledger) {
  const t = ledger.get(q.logicalTaskId);
  assert.ok(t, '质量报告关联的逻辑任务不存在');
  assert.ok(t.attempts.some(a => a.attemptId === q.attemptId && a.status === 'SUCCEEDED'),
    '质量报告关联的成片尝试不存在');
  assert.ok(q.costs.every(c => t.attempts.some(a => a.attemptId === c.attemptId)),
    '费用尝试号不属于关联任务');
  if (q.issues.some(i => i.source === 'device') ||
      q.checks.some(c => c.source === 'device' && c.result !== 'pending')) {
    assert.ok(q.deviceRecordingRef, '设备级问题或结论缺少实拍');
  }
}
const schemas = {}, samples = {};
const mediaSource = readFileSync(new URL('fixtures/historical-media-baseline.json',here),'utf8').replace(/\r\n/g,'\n');
assert.equal(createHash('sha256').update(mediaSource).digest('hex'),mediaBaselineDigest,'历史探测夹具被修改');
const mediaBaseline = JSON.parse(mediaSource);
const sampleFile = n => n === 'generation-task' ? n + '.sample.json' : n + '.json';
assert.deepEqual(readdirSync(here).filter(f => f.endsWith('.schema.json')).sort(),
  names.map(n => n + '.schema.json').sort());
assert.deepEqual(readdirSync(new URL('samples/', here)).filter(f => f.endsWith('.json')).sort(),
  names.map(sampleFile).sort());
function check(name, value) {
  validate(schemas[name], value);
  if (name === 'generation-task') checkTask(value);
  if (name === 'device-profile') checkDevice(value);
}
for (const name of names) {
  const s = read(name + '.schema.json');
  assert.equal(s.$schema, 'https://json-schema.org/draft/2020-12/schema');
  assert.equal(s.$id, 'urn:holopod:' + name + ':v1');
  assert.equal(s.type, 'object');
  checkSchema(s, name);
  schemas[name] = s;
  samples[name] = read('samples/' + sampleFile(name));
  check(name, samples[name]);
  console.log('PASS schema + sample', name);
}

const task = 'generation-task';
const reviewed = read('fixtures/reviewed-task.json');
const decisions = read('fixtures/signed-decisions.json');
const fresh = () => structuredClone(samples[task]);
function resolveAttempt(t, verdict = 'confirmed_unaccepted') {
  const a = t.attempts[0];
  const rec = structuredClone(decisions.records[verdict]);
  a.reconciliation = rec;
  // The two inconclusive verdicts intentionally propose an illegal rejection in negative tests.
  a.status = verdict === 'provider_dedup_guaranteed' ? 'DEDUP_CONFIRMED' :
    verdict === 'confirmed_accepted_duplicate' ? 'SUBMITTED' : 'REJECTED';
  a.history.push({status:a.status, evidenceRef:rec.recordId});
  a.providerTaskId = rec.providerTaskId;
  if (a.status !== 'SUBMITTED') a.reservedMinor = 0;
}
function addRedraw(t, verdict = 'confirmed_unaccepted') {
  const parent = t.attempts[0];
  const auth = structuredClone(decisions.approvals[verdict]);
  t.attempts.push({attemptId:'ATT-02', originalTaskId:t.logicalTaskId, redrawOf:parent.attemptId,
    redrawApprovalRef:auth.recordId, redrawApproval:auth, reconciliation:null, requestSeal:null, status:'APPROVED',
    promptSnapshot:structuredClone(parent.promptSnapshot),
    history:['DRAFT','APPROVED'].map(status => ({status,evidenceRef:null})),
    providerTaskId:null, reservedMinor:auth.maxCostMinor, spentMinor:0});
  t.redrawCount++;
}
function redraw(t, verdict = 'confirmed_unaccepted') {
  resolveAttempt(t, verdict);
  addRedraw(t, verdict);
}
function markConfirmed(p) {
  p.status = 'confirmed';
  Object.assign(p,{deviceModel:'SIM',firmwareVersion:'SIM-1',measurementRef:'SIM-TRACE',
    safeArea:{left:0,top:0,right:1,bottom:1}});
  for (const m of Object.values(p.states)) {
    m.devicePlaybackMs = m.exportDurationMs;
    m.triggerLatencyMs = 80;
  }
  p.states.BEAT.impactLatencyMs = 125;
}

const manifest = {manifestId:'MANIFEST-01',orderId:'ORDER-01',batchId:'BATCH-01',tasks:[samples[task],reviewed]};
const ledger = checkLedger(manifest);
const quality = 'quality-report', device = 'device-profile';
checkQuality(samples[quality],ledger);
console.log('PASS 同清单两项独立内容与质检成片、费用尝试关联');
for (const verdict of ['confirmed_unaccepted', 'provider_dedup_guaranteed']) {
  const t = fresh();
  redraw(t,verdict);
  check(task,t);
  console.log('PASS 对账签名、独立人工授权、足额占款与父子尝试绑定', verdict);
}
const accepted = fresh();
resolveAttempt(accepted, 'confirmed_accepted_duplicate');
check(task, accepted);
console.log('PASS 确认已受理，绑定供应商号继续原尝试');
for (const status of ['SUCCEEDED','FAILED']) {
  const t = structuredClone(accepted);
  const a = t.attempts[0];
  a.status = status;
  a.history.push({status, evidenceRef:null});
  check(task,t);
  console.log('PASS 已受理尝试从 SUBMITTED 合法结案', status);
}
const confirmed = structuredClone(samples[device]);
markConfirmed(confirmed);
check(device,confirmed);
console.log('PASS 模拟实测档案，恒帧率导出与击点顺序一致');
for (const impactLatencyMs of [150,180,80]) {
  const p = structuredClone(confirmed);
  Object.assign(p.states.BEAT,{triggerLatencyMs:80, devicePlaybackMs:100, impactLatencyMs});
  check(device,p);
  console.log(`PASS 首响应 80ms，可见播放 100ms，击点 ${impactLatencyMs}ms，偏移 ${impactLatencyMs - 80}ms`);
}
for (const verdict of ['unverified_timeout','not_found_unverified']) {
  const t = fresh();
  t.attempts[0].reconciliation = decisions.records[verdict];
  check(task,t);
  console.log('PASS 有签名但证据不确定，维持冻结与占款',verdict);
}

const negatives = [
  ['有效已受理签单与匹配远端号，状态和轨迹截断至 SUBMITTING',task,v => {
    resolveAttempt(v,'confirmed_accepted_duplicate');
    const a = v.attempts[0];
    a.status = 'SUBMITTING';
    a.history = a.history.slice(0,a.history.findIndex(e => e.status === 'SUBMITTING') + 1);
  }, /必须进入续查或已结状态/],
  ['整体替换两份投喂正文、摘要与内容键',task,v => {
    const text = '修改后的完整文本';
    const sha256 = createHash('sha256').update(text,'utf8').digest('hex');
    v.promptSnapshot = {text,sha256};
    v.attempts[0].promptSnapshot = {text,sha256};
    v.identity.parameters.promptSha256 = sha256;
    v.idempotencyKey = createHash('sha256').update(JSON.stringify(canonical(v.identity))).digest('hex');
  }, /提交前封存基线/],
  ['冻结记录无封存签单',task,v => v.attempts[0].requestSeal = null,/不符合任一分支/],
  ['冻结封存签名无效',task,v => {
    v.attempts[0].requestSeal.signature = Buffer.alloc(64).toString('base64');
  }, /签名/],
  ...['unverified_timeout','not_found_unverified'].map(verdict => [
    '跳过冻结直接进入 REJECTED '+verdict,task,v => {
      resolveAttempt(v,verdict);
      v.attempts[0].history.splice(3,1);
    }, /必须维持冻结/
  ]),
  ['有供应商作业号却按未受理授权重绘',task,v => {
    redraw(v);
    v.attempts[0].providerTaskId = 'REMOTE-DEMO-ACCEPTED';
  }, /持有供应商作业号/],
  ['篡改历史编码样本',device,v => v.historicalEncodings.yixiV4.codec = 'hevc',/历史编码或来源/],
  ['篡改历史探测来源',device,v => v.historicalEncodings.thirdEdition.source = 'alternate',/历史编码或来源/],
  ['七态挪用另一态文件与哈希',device,v => {
    for (const key of ['fileName','fileSha256']) {
      [v.states.SOFT[key],v.states.IDLE[key]] = [v.states.IDLE[key],v.states.SOFT[key]];
    }
  }, /七态素材映射/],
  ['恶意抬高 fps 将已确认历史导出压到 1ms',device,v => {
    markConfirmed(v); v.fps = 121000; v.states.IDLE.exportDurationMs = 1;
  }, /超出数值范围/],
  ['击点晚于视频结束',device,v => {
    markConfirmed(v);
    const beat = v.states.BEAT;
    beat.devicePlaybackMs = beat.exportDurationMs + 100;
    beat.impactLatencyMs = beat.triggerLatencyMs + beat.exportDurationMs + 1;
  }, /击点晚于/],
  ['首响应 80ms，可见播放 100ms，击点 181ms，晚于终点 1ms',device,v => {
    markConfirmed(v);
    Object.assign(v.states.BEAT,{devicePlaybackMs:100, impactLatencyMs:181});
  }, /击点晚于/],
  ['缺少角色编号','character', v => delete v.characterId, /缺少 characterId/],
  ['非法音乐状态','motion-plan', v => v.state = 'LOUD', /非法枚举/],
  ['七态映射缺失',device, v => delete v.states.BEAT, /缺少 BEAT/],
  ['负数费用',quality, v => v.costs[0].amountMinor = -1, /超出数值范围/],
  ['冻结后另开授权重绘',task, v => addRedraw(v), /冻结或未结/],
  ['冻结后原尝试再次提交',task, v => {
    const a = v.attempts[0]; a.status = 'SUBMITTING'; a.history.push({status:a.status,evidenceRef:null});
  }, /非法迁移/],
  ['无核对依据解冻',task, v => { resolveAttempt(v); v.attempts[0].history.at(-1).evidenceRef = null; }, /解冻缺少/],
  ['预算超支',task, v => v.budgetLimitMinor = 1, /超过预算/],
  ['替换参数沿用旧键',task, v => v.identity.parameters.durationSeconds++, /摘要与输入不符/],
  ['虚报实机确认',device, v => v.status = 'confirmed', /可视区无效/],
  ['伪造重绘父任务',task, v => { redraw(v); v.attempts[1].originalTaskId = 'other'; }, /父任务错误/],
  ['缺失投喂正文',task, v => delete v.attempts[0].promptSnapshot.text, /缺少 text/],
  ['篡改尝试投喂正文',task, v => v.attempts[0].promptSnapshot.text += '改', /正文与摘要不符/],
  ['任务正文与内容键提示词摘要脱节',task, v => {
    v.promptSnapshot.text += '改';
    v.promptSnapshot.sha256 = createHash('sha256').update(v.promptSnapshot.text).digest('hex');
  }, /正文与摘要不符/],
  ['可信单据仅证实超时即解冻重绘',task, v => redraw(v,'unverified_timeout'), /不允许此解冻/],
  ['可信单据查无记录即解冻重绘',task, v => redraw(v,'not_found_unverified'), /不允许此解冻/],
  ['篡改真实对账单',task, v => { redraw(v); v.attempts[0].reconciliation.channel = 'provider_ledger'; }, /签名/],
  ['仅持审批占位引用',task, v => { redraw(v); v.attempts[1].redrawApproval = null; }, /缺少独立签署|分支/],
  ['自动化冒充人工',task, v => { redraw(v); v.attempts[1].redrawApproval.approverId = 'automation'; }, /人工角色授权/],
  ['冒用真实审批人但篡改授权范围',task, v => { redraw(v); v.attempts[1].redrawApproval.maxCostMinor++; }, /签名/],
  ['授权重绘超过单次上限',task, v => { redraw(v); v.attempts[1].reservedMinor++; }, /超过单次/],
  ['授权重绘超过总预算',task, v => { redraw(v); v.budgetLimitMinor = 199; }, /超过预算/],
  ['授权重绘超过次数',task, v => { redraw(v); v.maxRedraws = 0; }, /超过重绘授权次数/],
  ['已确认受理的任务以重绘代替续查',task,v => { resolveAttempt(v,'confirmed_accepted_duplicate'); addRedraw(v); }, /冻结或未结/],
  ['无实拍记录设备问题',quality, v => v.deviceRecordingRef = null, /实拍|分支/],
  ['无实拍记录设备通过',quality, v => { v.deviceRecordingRef = null; v.issues=[]; v.checks[0].result='pass'; }, /实拍|分支/],
  ['质量报告逻辑任务空白',quality, v => v.logicalTaskId = ' ', /格式不符/],
  ['质检报告尝试不属于成片任务',quality, v => v.attemptId = 'ATT-01', /成片尝试不存在/],
  ['质检费用尝试号跨任务',quality, v => v.costs[0].attemptId = 'ATT-01', /费用尝试号/],
  ['首响应 80ms，可见播放 100ms，击点 79ms，早于起点 1ms',device,v => {
    markConfirmed(v);
    Object.assign(v.states.BEAT,{devicePlaybackMs:100, impactLatencyMs:79});
  }, /击点不可早于/],
  ['1ms 导出报 confirmed',device, v => { markConfirmed(v); v.states.STRONG.exportDurationMs = 1; }, /超出数值范围/],
  ['容器远短于视频轨',device, v => v.states.STRONG.containerDurationMs = 1, /容器时长短于/],
  ['复用签名审批到另一子尝试',task, v => { redraw(v); v.attempts[1].attemptId = 'ATT-03'; }, /授权未绑定/]
];
for (const [label,name,mutate,expected] of negatives) {
  const v = structuredClone(samples[name]);
  mutate(v);
  assert.throws(() => {
    check(name,v);
    if (name === quality) checkQuality(v,ledger);
  }, expected, label);
  console.log('PASS rejected', label);
}
const duplicate = fresh();
duplicate.logicalTaskId = 'TASK-OTHER';
Object.assign(duplicate.attempts[0],{requestSeal:null,status:'DRAFT',history:[{status:'DRAFT',evidenceRef:null}]});
assert.throws(() => checkLedger({...manifest,tasks:[samples[task],duplicate]}), /复用内容幂等键/);
console.log('PASS rejected 同一清单内不同逻辑任务复用内容键');
const target = fresh();
redraw(target);
target.manifestId = 'MANIFEST-02';
const otherManifest = {...manifest, manifestId:target.manifestId,tasks:[target]};
assert.throws(() => checkLedger(otherManifest), /封存签单与可信基线不符/);
console.log('PASS rejected 在第二份清单重放第一份清单的请求封存');
// A genuine seal in the destination manifest isolates the independent decision-signature check.
target.attempts[0].requestSeal = requestBaselines.find(b => b.manifestId === target.manifestId);
assert.throws(() => checkLedger(otherManifest), /对账单清单或订单批次归属不符/);
console.log('PASS rejected 第二份清单有合法封存，重放原签名对账与重绘授权');
assert.throws(() => checkApproval(target.attempts[1],target.attempts[0],target), /审批单清单或订单批次归属不符/);
console.log('PASS rejected 独立审批的跨清单重放');
assert.throws(() => checkLedger({...manifest,batchId:'OTHER-BATCH'}), /任务与清单或订单批次/);
console.log('PASS rejected 清单批次与任务归属不同');
console.log(`OK: ${names.length} schemas, ${names.length} samples, 12 positive scenarios, ${negatives.length+5} expected rejections.`);

// The manifest envelope and every task carry identical manifest, order and batch IDs.
if (process.argv.length > 2) {
  const [flag, path, report, ...extra] = process.argv.slice(2);
  assert.ok(flag === '--ledger' && path && !extra.length, 'Usage: node validate.mjs --ledger tasks.json [quality-report.json]');
  const submitted = checkLedger(JSON.parse(readFileSync(path, 'utf8')));
  if (report) {
    const q = JSON.parse(readFileSync(report, 'utf8'));
    check(quality,q);
    checkQuality(q,submitted);
  }
  console.log('PASS supplied ledger', submitted.size, report ? '+ linked quality report' : '');
}
