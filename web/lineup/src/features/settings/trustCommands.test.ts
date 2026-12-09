import { describe, expect, it } from 'vitest';
import { trustCommands, validFingerprint, validRequestId } from './trustCommands';

const FP = 'SHA256:7vQ1hY0bH3oXk2mJ9tTqC8sF4dLpW6nRzA5eUiV0cKg';
const ID = '2026-12-09-allow-self-running-handoffs-from-lineup-on-mac';

describe('the lines a computer runs to answer a request', () => {
  it('are built from the fixed template, the id and the fingerprint single-quoted', () => {
    expect(trustCommands(ID, FP)).toEqual({
      approve:
        `bash ~/.claude/skills/handoff/handoff.sh trust lineup '${FP}' && ` +
        `bash ~/.claude/skills/handoff/handoff.sh sign '${ID}' && ` +
        `bash ~/.claude/skills/handoff/handoff.sh done '${ID}'`,
      refuse: `bash ~/.claude/skills/handoff/handoff.sh cancel '${ID}'`,
    });
  });

  it.each([
    'x; rm -rf ~',
    '2026-12-09-a$(id)',
    "2026-12-09-a'b",
    '2026-12-09-a b',
    '2026-12-09-A',
    '2026-12-09-',
    '26-12-09-mac',
    `2026-12-09-${'a'.repeat(101)}`,
    '2026-12-09-mac\nrm -rf ~',
    '',
    null,
    42,
  ])('are never made for the id %j', (id) => {
    expect(validRequestId(id)).toBe(false);
    expect(trustCommands(id, FP)).toBeNull();
  });

  it.each([
    'SHA256:short',
    `SHA256:${'a'.repeat(42)}`,
    `SHA256:${'a'.repeat(42)}'`,
    `MD5:${'a'.repeat(43)}`,
    `SHA256:${'a'.repeat(43)}; id`,
    `SHA256:${'a'.repeat(43)}\n`,
    undefined,
  ])('are never made for the fingerprint %j', (fingerprint) => {
    expect(validFingerprint(fingerprint)).toBe(false);
    expect(trustCommands(ID, fingerprint)).toBeNull();
  });

  it('take a fingerprint with its base64 padding', () => {
    expect(validFingerprint(`${FP}=`)).toBe(true);
  });
});
