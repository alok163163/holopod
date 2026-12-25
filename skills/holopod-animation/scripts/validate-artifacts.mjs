import assert from 'node:assert/strict';
import {existsSync, readdirSync} from 'node:fs';
import {join} from 'node:path';
import {validateArtifact, states, checkLedger, checkQuality} from './contracts.mjs';
import {readJson, runCli} from './cli.mjs';

export {validateArtifact};

export function validatePlans(character, plans) {
  validateArtifact('character', character);
  assert.ok(Array.isArray(plans) && plans.length === states.length, '动作集合必须覆盖七态');
  const seen = new Set();
  for (const plan of plans) {
    validateArtifact('motion-plan', plan);
    assert.equal(plan.characterId, character.characterId, '动作角色不符');
    assert.ok(!seen.has(plan.state), '动作状态重复');
    seen.add(plan.state);
  }
}

export function validateArtifacts({character, plans, task, device, quality}, mode = 'full', captureRegistry) {
  validatePlans(character, plans);
  if (mode === 'draft') return {valid:true, states:plans.length};
  assert.equal(mode, 'full', '未知校验模式');
  validateArtifact('device-profile', device);
  const manifest = Object.hasOwn(task, 'tasks') ? task : {
    manifestId: task.manifestId, orderId: task.orderId, batchId: task.batchId, tasks: [task]
  };
  const ledger = checkLedger(manifest);
  for (const entry of ledger.values()) {
    assert.ok(entry.characterId === character.characterId &&
      entry.identity.assetSha256 === character.reference.sha256, '任务与角色资产不符');
  }
  validateArtifact('quality-report', quality);
  checkQuality(quality, ledger, device, captureRegistry);
  return {valid: true, states: plans.length, tasks: ledger.size};
}
const usage = 'node validate-artifacts.mjs [--mode draft|full] DIRECTORY';
runCli(import.meta.url, usage, args => {
  assert.ok(args.length === 1 || (args.length === 3 && args[0] === '--mode' && ['full','draft'].includes(args[1])), usage);
  const dir = args.at(-1), mode = args.length === 1 ? 'full' : args[1];
  const read = name => readJson(join(dir, name + '.json'));
  const character = read('character');
  const planDir = join(dir, 'motion-plans');
  let plans = existsSync(join(dir,'motion-plan.json')) ? read('motion-plan') : undefined;
  if (existsSync(planDir)) {
    let entries;
    try { entries = readdirSync(planDir).filter(f => f.endsWith('.json')).sort(); }
    catch { throw Error('无法读取七态动作目录'); }
    const individual = entries.map(f => readJson(join(planDir,f)));
    validatePlans(character, individual);
    if (plans !== undefined) {
      validatePlans(character, plans);
      for (const plan of plans) assert.deepEqual(plan, individual.find(p => p.state === plan.state), '两种动作输入内容冲突');
    }
    plans = individual;
  }
  const bundle = {character, plans};
  if (mode === 'full') Object.assign(bundle, {task:read('generation-task'), device:read('device-profile'), quality:read('quality-report')});
  return validateArtifacts(bundle, mode);
});
