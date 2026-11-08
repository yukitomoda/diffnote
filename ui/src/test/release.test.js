// Whether a release is newer than the version serving the page.
import test from 'node:test';
import assert from 'node:assert/strict';
import { isNewer } from '../state/release.ts';

test('a release is newer by its numbers, in order, and anything else is not', () => {
  assert.equal(isNewer('v0.5.8', '0.5.7'), true);
  assert.equal(isNewer('v0.6.0', '0.5.12'), true);
  assert.equal(isNewer('v1.0.0', '0.9.9'), true);
  assert.equal(isNewer('v0.5.7', '0.5.7'), false, 'the same');
  assert.equal(isNewer('v0.5.6', '0.5.7'), false, 'older');
  assert.equal(isNewer('v0.5.10', '0.5.9'), true, 'by number, not as text');
  assert.equal(isNewer('nightly', '0.5.7'), false);
  assert.equal(isNewer('v0.6.0-rc1', '0.5.7'), false, 'not a release of its own');
});
