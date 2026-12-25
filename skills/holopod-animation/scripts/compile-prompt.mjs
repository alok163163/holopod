import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {canonical, validateArtifact, verifyRights} from './contracts.mjs';
import {readJson, runCli} from './cli.mjs';

const hash = text => createHash('sha256').update(text, 'utf8').digest('hex');
const blocked = /未(?:经|获|获得|取得)?授权|无授权|禁止使用|未经许可|unauthori[sz]ed|not[_ -](?:approved|authori[sz]ed)|unapproved|unlicensed|permission[_ -]denied|rights[_ -]denied/i;
function containsPrivatePath(text) {
  const normalized = text.normalize('NFKC');
  // Mask complete numeric ratios only. Slashes inside a longer file token survive.
  const withoutRatios = normalized.replace(/(?<![\w.~/\\-])\d+\/\d+(?![\w./\\-])/g, '');
  return /[\\/]|wxid_[\w-]+/i.test(withoutRatios);
}
const privateText = /[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}|(?:api[_ -]?key|password|secret|token|密钥|密码)\s*[:=]|bearer\s+\S+|(?:sk-|ghp_|AKIA)[-_A-Za-z0-9]{10,}|-----BEGIN .*KEY-----|(?<!\d)1[3-9]\d{9}(?!\d)/i;

function strings(value) {
  if (typeof value === 'string') return [value];
  if (value && typeof value === 'object') return Object.values(value).flatMap(strings);
  return [];
}

export function compilePrompt(character, plan, device, options, rightsRegistry) {
  const inputRole = options?.inputRole === undefined ? 'reference_image' : options.inputRole;
  assert.ok(['reference_image','first_last_frame'].includes(inputRole), '投喂角色无效');
  validateArtifact('character', character);
  validateArtifact('motion-plan', plan);
  validateArtifact('device-profile', device);
  assert.equal(plan.characterId, character.characterId, '动作角色不符');
  const allowed = ['scope','inputRole','modelVersion','skillVersion','seed','generateAudio','manifestId','orderId',
    'batchId','logicalTaskId','attemptId','currency','budgetLimitMinor','maxRedraws'];
  assert.ok(options && Object.keys(options).every(k => allowed.includes(k)), '请求参数无效');
  assert.ok(['internal_preview','device_test','commercial_delivery'].includes(options.scope), '用途不在许可白名单');
  assert.ok(!/(?:^|[._-])(?:redacted|tbd|todo|placeholder|none|null|n-a|na|unknown|pending)(?:$|[._-])/i.test(character.rights.basisRef),
    '审权依据引用为占位符');
  assert.ok(character.rights.reviewStatus === 'approved' && character.rights.scope === options.scope,
    '缺少本次用途的有效授权');
  assert.ok(!strings([character,plan,device,options]).some(t => blocked.test(t)), '输入含未授权标记');
  const sourceViewType = verifyRights(character, options.scope, rightsRegistry);
  assert.ok(inputRole !== 'first_last_frame' || sourceViewType === 'single_front_anchor',
    '首尾帧须由审权登记表确认单人正面锚点图');
  const {reference, characterId} = character;
  const timing = device.states[plan.state];
  const sections = [
    ['设备共用画面约束', '单人全身完整入画，固定镜头，无推拉摇移。角色外、腋下与脚下均匀纯黑。侧前柔光只照角色，保留下巴、发束、远袖和衣褶暗面。', device.background],
    ['图源与角色身份锁定', '投喂角色：' + inputRole, '参考图中的静态表情只用于认形，单人出场。保持服饰，排除旧角色特征，未知视角收敛转身幅度。',
      '可见服饰：' + character.visibleClothing.join('；'), '未知视角：' + character.unknownViews.join('；'),
      '观察事实：' + [...character.observableFacts,...plan.observableFacts].join('；'),
      '确认设定：' + [...character.confirmedPersonality,...plan.confirmedSettings].join('；')],
    ['空间层次与防刚体约束', '以角色动作范围为限，肩胸带动 3/4 侧转（若图源视角受限则收小幅度），近远臂前后遮挡。双脚交代支撑与重心。',
      ...character.motionLimits, plan.depth],
    ['本态表演剧本', plan.state + '，' + plan.beat.bpm + ' BPM，共' + plan.beat.count + '拍，' + timing.modelRequestSeconds + '秒，' + timing.playMode,
      '视线：' + plan.gaze, '表情：' + plan.expression, '重心：' + plan.weight, ...plan.actionOrder,
      '收势：' + plan.settle, '接缝：' + (plan.loopSeam ?? '不适用'), '预期击点：' + (plan.impactDelayMs === null ? '未指定' : plan.impactDelayMs + '毫秒'),
      '创作选择：' + [...character.creativeChoices,...plan.creativeChoices].join('；')],
    ['本态有形特效', plan.effectsTiming, '在主体后方分层，按拍点出现、衰减和消散，保护脸部与袖口黑底暗隙。'],
    ['精准负向约束', '排除灰幕、棚灯光柱、雾化漫散光晕、宽幅缠绕光带、糊脸黏袖、地板倒影、脚下亮台、固定张嘴笑、刚体转台、越界裁切、闪白频闪、三视图分屏和多余道具。']
  ];
  assert.ok(!strings([sections, options, characterId]).some(t => containsPrivatePath(t) || privateText.test(t) ||
    /【段[1-6]·/.test(t)), '请先脱敏文本、路径或凭据，移除内嵌段标记');
  const text = sections.map(([title,...lines], i) => '【段' + (i+1) + '·' + title + '】\n' + lines.join('\n')).join('\n\n');
  const sha256 = hash(text);
  const {modelVersion, skillVersion = '1.0', seed = null, generateAudio = false} = options;
  const identity = {assetSha256: reference.sha256, state: plan.state, modelVersion, skillVersion,
    compilerVersion: '1.3', parameters: {durationSeconds: timing.modelRequestSeconds, ratio: '1:1',
      resolution: '720p', generateAudio, promptSha256: sha256, seed}};
  const contentIdempotencyKey = hash(JSON.stringify(canonical(identity)));
  const {manifestId, orderId, batchId, logicalTaskId = 'TASK-' + contentIdempotencyKey, attemptId = 'ATT-01',
    currency = 'CNY', budgetLimitMinor = 0, maxRedraws = 0} = options;
  const promptSnapshot = {text, sha256};
  const generationTask = {manifestId, orderId, batchId, logicalTaskId, characterId, currency,
    budgetLimitMinor, maxRedraws, redrawCount: 0, identity, idempotencyKey: contentIdempotencyKey,
    promptSnapshot, attempts: [{attemptId, status: 'DRAFT', history: [{status:'DRAFT', evidenceRef:null}],
      reservedMinor:0, spentMinor:0, providerTaskId:null, promptSnapshot:{...promptSnapshot},
      originalTaskId:null, redrawOf:null, redrawApprovalRef:null, redrawApproval:null,
      reconciliation:null, requestSeal:null}]};
  validateArtifact('generation-task', generationTask);
  return {promptSnapshot, contentIdempotencyKey, generationTask};
}
const usage = 'node compile-prompt.mjs CHARACTER.json PLAN.json DEVICE.json OPTIONS.json (scope, modelVersion, manifestId, orderId, batchId)';
runCli(import.meta.url, usage, args => {
  assert.equal(args.length, 4, usage);
  return compilePrompt(...args.map(readJson));
});
