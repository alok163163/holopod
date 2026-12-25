import assert from 'node:assert/strict';
import {validateArtifact, checkLedger, checkQuality, verifyCaptureBinding, states} from './contracts.mjs';
import {readJson, runCli} from './cli.mjs';

const encoding = ['container','codec','width','height','fps','audio','pixelFormat'];
const durations = ['exportFrames','exportDurationMs','containerDurationMs'];
const measured = ['triggerLatencyMs','impactLatencyMs','devicePlaybackMs'];
const refs = ['reportId','logicalTaskId','attemptId','originalClipRef','deviceRecordingRef'];

// UTC capture metadata binds the recording alias to its content and hardware.
function checkCapture(probe, device, registry) {
  const archive = probe.captureArchive;
  if (archive === undefined && probe.deviceRecordingRef === null && !measured.some(k => probe[k] !== null)) return;
  assert.ok(archive && archive.assetAlias === probe.deviceRecordingRef &&
    /^[A-Za-z0-9][A-Za-z0-9._-]*$/.test(archive.assetAlias) && typeof archive.assetAlias === 'string', '设备测量缺少绑定的实拍归档');
  const registered = verifyCaptureBinding(probe, device, registry);
  const metadata = Object.fromEntries(['assetAlias','sha256','capturedAt','deviceModel','firmwareVersion']
    .map(key => [key,registered[key]]));
  assert.deepEqual(archive, metadata, '实拍归档须与登记的五项元数据一致');
}

// Probe refs are opaque archive IDs. Time values share a trigger origin and are in milliseconds.
// Unknown device measurements and an absent recording are explicit JSON nulls.
export function checkVideoQuality(probe, device, manifest, registry) {
  validateArtifact('device-profile', device);
  const fields = ['state', ...refs, ...encoding, ...durations, ...measured];
  assert.ok(probe && fields.every(k => Object.hasOwn(probe,k)) &&
    Object.keys(probe).every(k => fields.includes(k) || k === 'captureArchive'), '探测结果字段不完整或存在未知字段');
  assert.ok(states.includes(probe.state), '未知音乐状态');
  const expected = device.states[probe.state];
  for (const k of ['width','height','fps',...durations]) {
    assert.ok(Number.isFinite(probe[k]) && probe[k] > 0 && (k === 'fps' || Number.isSafeInteger(probe[k])),
      '无效探测数值 ' + k);
  }
  for (const k of ['container','codec','audio','pixelFormat']) {
    assert.ok(typeof probe[k] === 'string' && probe[k].trim(), '缺少编码信息 ' + k);
  }
  for (const k of measured) {
    assert.ok(probe[k] === null || (Number.isSafeInteger(probe[k]) && probe[k] >= 0), '无效实测字段 ' + k);
  }
  checkCapture(probe, device, registry);
  const report = Object.fromEntries(refs.map(k => [k, probe[k]]));
  Object.assign(report, {issues:[], checks:[], reworkReasons:[], costs:[], retests:[], failureCaseIds:[]});
  function record(item, ok, source = 'original', timeMs = 0) {
    const result = ok === null ? 'pending' : ok ? 'pass' : 'fail';
    report.checks.push({item, result, source});
    if (result === 'fail') report.issues.push({source, timeMs, detail:item + '不符合设备档案或测量约束'});
  }
  for (const k of encoding) record(k, probe[k] === device[k]);
  for (const k of durations) record(k, probe[k] === expected[k]);
  record('恒帧率导出时长', Math.abs(Math.round(probe.exportFrames * 1000 / probe.fps) - probe.exportDurationMs) <= 1);
  record('容器覆盖视频轨', probe.containerDurationMs + 10 >= probe.exportDurationMs);
  const {deviceRecordingRef, triggerLatencyMs, impactLatencyMs, devicePlaybackMs} = probe;
  assert.ok(deviceRecordingRef !== null || measured.every(k => probe[k] === null), '设备测量缺少实拍引用');
  record('可见播放时长', deviceRecordingRef && devicePlaybackMs !== null ? devicePlaybackMs > 0 : null, 'device');
  record('首次响应测量', deviceRecordingRef && triggerLatencyMs !== null ? true : null, 'device');
  if (probe.state === 'BEAT' || impactLatencyMs !== null) {
    let valid = null;
    if (impactLatencyMs !== null) {
      const offset = impactLatencyMs - triggerLatencyMs;
      valid = triggerLatencyMs !== null && devicePlaybackMs !== null && offset >= 0 &&
        offset <= Math.min(devicePlaybackMs, probe.exportDurationMs);
    }
    record('击点在有效播放时间窗内', valid, 'device', impactLatencyMs ?? 0);
  }
  validateArtifact('quality-report', report);
  if (manifest !== undefined) {
    const ledger = checkLedger(manifest);
    checkQuality(report, ledger, device, registry);
    assert.equal(ledger.get(report.logicalTaskId).identity.state, probe.state, '成片任务状态与探测状态不符');
  }
  return report;
}
const usage = 'node check-video-quality.mjs PROBE.json DEVICE.json [MANIFEST.json]';
runCli(import.meta.url, usage, args => {
  assert.ok(args.length === 2 || args.length === 3, usage);
  const report = checkVideoQuality(...args.map(readJson));
  if (report.issues.length) process.exitCode = 2;
  return report;
});
