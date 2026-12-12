import {test} from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {parseBoard,parsePuzzlink,boardText} from '../docs/board.mjs';
test('19×19 original example round trips through a separately implemented encoder',()=>{
  const saved=readFileSync(new URL('../docs/examples/joseki19.txt',import.meta.url),'utf8');
  const rows=saved.trim().split(/\r?\n/).slice(1);
  const digits=rows.join('').replaceAll('.','0').replaceAll('W','1').replaceAll('B','2').padEnd(Math.ceil(361/3)*3,'0');
  const packed=digits.match(/.{3}/g).map(x=>parseInt(x,3).toString(27)).join('');
  assert.equal(boardText(parseBoard('https://puzz.link/p?yinyang/19/19/'+packed)),saved);
  assert.equal(rows.join('').replaceAll('.','').length,80);
});
test('column dimension comes first and packing crosses line boundaries',()=>{
  assert.deepEqual(parseBoard('https://puzz.link/p?yinyang/4/2/j9l'),['B.WW','..BW']);
  assert.deepEqual(parseBoard('puzz.link/p.html?yinyang/2/2/5i/'),['.W','BB']);
  assert.deepEqual(parseBoard('https://puzz.link/p?type=player&yinyang_play/4/2/J9L#unused'),['B.WW','..BW']);
  assert.deepEqual(parseBoard('https://pzplus.tck.mn/p?yinyang/4/2/j9l'),['B.WW','..BW']);
});
test('reject wrong genre, short payload, invalid characters and non-zero padding without guessing',()=>{
  const base='https://puzz.link/p?';
  assert.throws(()=>parseBoard(base+'slither/4/2/j9l'),/仅支持/);
  assert.throws(()=>parseBoard(base+'yinyang/4/2/j9'),/长度/);
  assert.throws(()=>parseBoard(base+'yinyang/4/2/j9z'),/字符/);
  assert.throws(()=>parseBoard(base+'yinyang/4/2/j9m'),/补位/);
  assert.throws(()=>parseBoard(base+'yinyang/41/2/j9l'),/2～40/);
  assert.throws(()=>parseBoard('https://pzplus.tck.mn/db?type=yinyang'),/具体题目/);
  assert.throws(()=>parsePuzzlink('https://puzz.link@other.invalid/p?yinyang/4/2/j9l'),/请粘贴/);
});
test('existing TXT and JSON inputs remain supported',()=>{
  assert.deepEqual(parseBoard('2 4\nB.WW\n..BW\n'),['B.WW','..BW']);
  assert.deepEqual(parseBoard('{"rows":["B.WW","..BW"]}'),['B.WW','..BW']);
});
