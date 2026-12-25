import assert from 'node:assert/strict';
import { createHash, createPublicKey, verify } from 'node:crypto';
import { readFileSync } from 'node:fs';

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
const requestBaselines = read('baselines/sealed-request-baselines.json');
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
// The installed copy uses archive aliases. Compare old filenames by digest only.
const priorInstalledDigest = '86c0077f1a644a5e9e4e1ba2e3f000f7d1e8a0fa03ecf5eee6508aada97f34b8';
function matchesClipName(clip, name) {
  return name === clip.fileName || createHash('sha256').update(name).digest('hex') === clip.originalNameSha256;
}
const installedDigest = 'ed99cf4b0e8f2321002edf0b0fe1b0086b11cd1e25346ef7effaeb56b7145e23';
const originalSourceHashes = {
  thirdEdition:'ac7727fc298d6a05dd5945e352fa2b66ad10f53cf5435cd3ec4449d0bab3e6d8',
  yixiV4:'22b11c71028b42daf6486dbef1e217786be5d64f3d29897ae687e984a0592896'
};
function checkDevice(p) {
  // In the frozen V1 schema, once is the wire value for a single BEAT event.
  assert.equal(p.states.BEAT.playMode, 'once', 'BEAT 须按单次事件播放（once）');
  assert.ok([mediaBaselineDigest,priorInstalledDigest,installedDigest].includes(p.probeBaselineSha256), '探测基线摘要不符');
  for (const [group, expected] of Object.entries(mediaBaseline.historicalEncodings)) {
    const entry = p.historicalEncodings[group];
    const sourceHash = createHash('sha256').update(entry.source).digest('hex');
    assert.ok(entry.source === expected.source || sourceHash === originalSourceHashes[group], '历史来源与基线不符');
    assert.deepEqual({...entry,source:expected.source}, expected, '历史编码与实测基线不符');
  }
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
  // An explicit group profileId or an exact content hash identifies historical media.
  // The reviewed DEVICE-DRAFT fixture predates explicit group IDs. Recognize its
  // seven-name set so a damaged hash cannot silently reclassify it as new media.
  const legacyBatch = p.profileId === 'DEVICE-DRAFT' && mediaBaseline.clips
    .filter(c => c.group === 'thirdEdition').every(c => matchesClipName(c,p.states[c.state].fileName));
  const group = legacyBatch ? 'thirdEdition' : p.profileId;
  for (const [state, entry] of Object.entries(p.states)) {
    const explicit = Object.hasOwn(originalSourceHashes, group);
    const clip = explicit
      ? mediaBaseline.clips.find(c => c.group === group && matchesClipName(c,entry.fileName))
      : mediaBaseline.clips.find(c => c.fileSha256 === entry.fileSha256);
    if (explicit) assert.ok(clip, '历史档案包含未知素材');
    if (!clip) continue;
    assert.equal(state, clip.state, '历史素材音乐状态不符');
    assert.ok(matchesClipName(clip,entry.fileName), '历史素材文件名与基线不符');
    for (const key of ['fileSha256','exportFrames','exportDurationMs','containerDurationMs']) {
      assert.equal(entry[key],clip[key],'历史素材映射与探测基线不符');
    }
    const reference = mediaBaseline.historicalEncodings[clip.group];
    for (const key of ['container','codec','width','height','audio','fps']) {
      assert.equal(p[key],reference[key],'历史样片编码与基线不符');
    }
    assert.equal(p.pixelFormat, mediaBaseline.pixelFormat, '历史像素格式与基线不符');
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
// These pinned registries contain synthetic demo records. Trusted module callers
// can supply a separate registry; request documents and CLI arguments cannot.
function pinnedRegistry(fileName, digest) {
  const bytes = readFileSync(new URL('baselines/' + fileName + '.json', here));
  assert.equal(createHash('sha256').update(bytes).digest('hex'), digest, fileName + ' 登记表摘要不符');
  return JSON.parse(bytes);
}
const rightsRegistry = pinnedRegistry('rights-registry','1ee1ad9dbf031b9315490159281192b16f88a97fe70349bc74fdd6acde1ddf08');
const captureRegistry = pinnedRegistry('capture-archive-registry','7f56c077adfb7148ad967c2fdb0c74aa4293b97c85d3ae1ce938aaeb3a542a8a');
function uniqueRecord(registry, key, value) {
  assert.ok(Array.isArray(registry), '登记表格式错误');
  const matches = registry.filter(r => r && r[key] === value);
  assert.equal(matches.length, 1, '登记表无唯一匹配条目');
  return matches[0];
}
// This guard detects contradictory statements in trusted records. Authorization
// itself comes from the scope list and exact membership in the reviewed terms.
function checkRestrictions(allowedScopes, restrictions) {
  const exclusive = /仅|只(?:限|供|作|可|用于)|限于|限用|only/;
  const privateUse = /内部|预览|个人|internal|preview|personal/;
  const limitedUse = /测试|上机|学习|演示|展示|非商|test|study|education|demo|noncommercial/;
  const denial = /不|未|无|非|禁|否|拒|免|除外|排除|之外|\b(?:no|not|never|without|ban\w*|bar(?:red|ring|s)?|block\w*|den(?:y|ied)|forbid\w*|prohibit\w*|disallow\w*|restrict\w*|exclud\w*|except\w*|outside|beyond|non)\b|noncommercial|nonprofit|notforcommercial|nocommercial/;
  const approvalZh = /待(?:审|批|确认|授权)|(?:另行|单独|重新|需要?|须)(?:经|要)?(?:另行|单独|重新)?(?:审批|授权|批准|核准)/;
  const approvalEn = /\b(?:separate|prior|pending|subject\s+to|requir(?:e[sd]?|ing))\s+(?:(?:separate|prior|additional)\s+)?(?:approval|authori[sz]ation|consent)\b/;
  const commercial = /非商|商用|商业|营利|盈利|牟利|变现|售卖|销售|出售|转售|收费|付费交付|对外(?:分发|交付|发布)|commercial|profit|moneti[sz]|resale|sell|sale|paid.?delivery|external.?distribut/;
  const deviceUse = /设备|上机|实机|真机|device|hardwaretest/;
  for (const restriction of restrictions) {
    const words = restriction.normalize('NFKC').toLowerCase().replace(/[_-]/g, ' ');
    const text = words.replace(/\s+/g, '');
    const limited = denial.test(words) || approvalZh.test(text) || approvalEn.test(words);
    const privateOnly = exclusive.test(text) && privateUse.test(text);
    if (allowedScopes.includes('internal_preview') && limited) {
      const contradictsPreview = words.split(/[，,。；;！!]/u).some(clause =>
        /内部预览|internal\s*preview/.test(clause) &&
        (denial.test(clause) || approvalZh.test(clause) || approvalEn.test(clause)));
      assert.ok(!contradictsPreview, '登记条款与内部预览许可边界冲突');
    }
    if (allowedScopes.includes('device_test')) {
      assert.ok(!privateOnly && !(limited && deviceUse.test(text)), '登记条款与设备测试许可边界冲突');
    }
    if (allowedScopes.includes('commercial_delivery')) {
      assert.ok(!privateOnly && !(limited && commercial.test(text)) &&
        !(exclusive.test(text) && limitedUse.test(text)), '登记条款与商用许可边界冲突');
    }
  }
}
export function verifyRights(character, scope, registry = rightsRegistry) {
  const r = uniqueRecord(registry, 'basisRef', character.rights.basisRef);
  assert.ok(r.reviewStatus === 'approved' && r.characterId === character.characterId &&
    r.assetSha256 === character.reference.sha256 && Array.isArray(r.allowedScopes) &&
    r.allowedScopes.includes(scope), '审权登记与角色、资产或用途不符');
  const {allowedScopes, disallowedScopes = [], operationalObligations = [], restrictions = []} = r;
  const knownScopes = schemas.character.properties.rights.properties.scope.enum;
  assert.ok(Array.isArray(disallowedScopes) && [...allowedScopes,...disallowedScopes].every(s => knownScopes.includes(s)),
    '登记表用途无效');
  assert.ok(allowedScopes.every(s => !disallowedScopes.includes(s)), '登记表允许与禁止用途重叠');
  for (const terms of [operationalObligations, restrictions]) {
    assert.ok(Array.isArray(terms) && terms.every(t => typeof t === 'string' && t.trim()), '登记表条款格式无效');
    checkRestrictions(allowedScopes, terms);
  }
  if (scope !== 'internal_preview') {
    assert.ok(character.rights.restrictions.every(t => operationalObligations.includes(t)),
      '角色条款超出许可边界：未在登记表中列为已核准执行要求');
  }
  assert.ok(r.sourceViewType === undefined || ['three_view','single_front_anchor','single_front_raw'].includes(r.sourceViewType),
    '登记表图源类型无效');
  return r.sourceViewType;
}
export function verifyCaptureBinding(record, device, registry = captureRegistry) {
  const entry = uniqueRecord(registry, 'assetAlias', record.deviceRecordingRef);
  for (const key of ['logicalTaskId','attemptId','originalClipRef','state']) {
    assert.equal(entry[key],record[key],'实拍归档与成片归属不符');
  }
  assert.ok(Object.keys(entry).length === 9 && typeof entry.sha256 === 'string' &&
    /^[0-9a-f]{64}$/.test(entry.sha256) && !/^(.{1,16})\1+$/i.test(entry.sha256), '实拍归档摘要无效');
  const time = entry.capturedAt;
  assert.ok(typeof time === 'string' && /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{3})?Z$/.test(time) &&
    Number.isFinite(Date.parse(time)) &&
    new Date(time).toISOString() === (time.includes('.') ? time : time.slice(0,-1) + '.000Z'), '实拍归档须含有效 UTC 时间');
  for (const key of ['deviceModel','firmwareVersion']) {
    assert.ok(typeof entry[key] === 'string' && entry[key].trim() &&
      !/^(?:tbd|todo|none|unknown|placeholder|n\/a|待补|待审)$/i.test(entry[key].trim()), '实拍设备或固件归属无效');
  }
  assert.ok(entry.deviceModel === device.deviceModel && entry.firmwareVersion === device.firmwareVersion,
    '实拍设备或固件归属不符');
  return structuredClone(entry);
}
function checkQuality(q, ledger, device, registry) {
  const t = ledger.get(q.logicalTaskId);
  assert.ok(t, '质量报告关联的逻辑任务不存在');
  assert.ok(t.attempts.some(a => a.attemptId === q.attemptId && a.status === 'SUCCEEDED'),
    '质量报告关联的成片尝试不存在');
  assert.ok(q.costs.every(c => t.attempts.some(a => a.attemptId === c.attemptId)),
    '费用尝试号不属于关联任务');
  if (q.deviceRecordingRef !== null || q.issues.some(i => i.source === 'device') ||
      q.checks.some(c => c.source === 'device' && c.result !== 'pending')) {
    verifyCaptureBinding({...q, state:t.identity.state}, device, registry);
  }
}
// Pin the redacted copy separately from the unchanged upstream digest.
const mediaSource = readFileSync(new URL('baselines/historical-media-baseline.json', here), 'utf8').replace(/\r\n/g, '\n');
assert.equal(createHash('sha256').update(mediaSource).digest('hex'), installedDigest, '历史探测夹具被修改');
const mediaBaseline = JSON.parse(mediaSource);
const schemas = Object.fromEntries(names.map(name => {
  const schema = read('../schemas/' + name + '.json');
  assert.equal(schema.$id, 'urn:holopod:' + name + ':v1');
  checkSchema(schema, name);
  return [name, schema];
}));

export function validateArtifact(name, value) {
  assert.ok(own(schemas, name), '未知档案类型');
  validate(schemas[name], value);
  if (name === 'character' || name === 'motion-plan') {
    for (const group of Object.values(value).filter(Array.isArray)) {
      assert.ok(group.every(text => text.trim()), '证据或描述数组含空白正文');
    }
  }
  if (name === 'generation-task') checkTask(value);
  if (name === 'device-profile') checkDevice(value);
}
export const states = Object.freeze([...schemas['motion-plan'].properties.state.enum]);
export {canonical, checkLedger, checkQuality};
