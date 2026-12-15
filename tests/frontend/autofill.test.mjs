import assert from 'node:assert/strict';
import { readdir, readFile } from 'node:fs/promises';
import test from 'node:test';

const FRONTEND = new URL('../../custom_components/nspanel_haui/frontend/', import.meta.url);
const NOT_TYPED = new Set(['checkbox', 'color', 'file', 'number', 'radio', 'range', 'time']);

// A browser takes a password field for a login form: it fills Home Assistant's password in
// the PIN and the user name in the text field before it, often a colour.
test('no field of the editor takes the browser\'s saved login', async () => {
  const files = (await readdir(FRONTEND, { recursive: true }))
    .filter((file) => file.endsWith('.js') && !file.startsWith('vendor'));
  let fields = 0;
  for (const file of files) {
    const source = await readFile(new URL(file, FRONTEND), 'utf8');
    for (const { index } of source.matchAll(/<(?:input|textarea)\b/g)) {
      const tag = source.slice(index, index + 420);
      const type = /\btype="([^"]*)"/.exec(tag.slice(0, 340))?.[1] ?? 'text';
      if (NOT_TYPED.has(type)) continue;
      // Some browsers hide a field's own suggestions along with their autofill.
      if (/\blist=\$\{/.test(tag.slice(0, 200))) continue;
      fields += 1;
      const expected = type === 'password' ? 'new-password' : 'off';
      const line = source.slice(0, index).split('\n').length;
      assert.match(tag, new RegExp(`[^-]autocomplete="${expected}"`), `${file}:${line}`);
    }
  }
  assert.ok(fields > 20, `found ${fields} fields`);
});
