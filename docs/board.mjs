const puzzlinkHosts=new Set(['puzz.link','www.puzz.link','pzplus.tck.mn']);
const puzzlinkAlphabet='0123456789abcdefghijklmnopq';
const urlStart=/^[a-z][a-z0-9+.-]*:\/\/|^(?:www\.)?puzz\.link(?:[/:?#]|$)|^pzplus\.tck\.mn(?:[/:?#]|$)/i;

export function parsePuzzlink(input){
  const value=input.replace(/^\uFEFF/,'').trim();
  let body=value;
  if(!/^yinyang(?:_(?:play|edit))?\//i.test(value)){
    let url;
    try{url=new URL(/^[a-z][a-z0-9+.-]*:\/\//i.test(value)?value:'https://'+value);}
    catch{throw new Error('这不是有效的 puzz.link 链接。');}
    if(!['http:','https:'].includes(url.protocol)||!puzzlinkHosts.has(url.hostname)
      ||url.username||url.password||url.port){
      throw new Error('请粘贴 puzz.link 或 pzplus 的阴阳题目链接。');
    }
    if(!/^\/p(?:\.html)?\/?$/.test(url.pathname)||!url.search){
      throw new Error('请粘贴具体题目的链接，不是首页或题库列表。');
    }
    try{body=decodeURIComponent(url.search.slice(1));}
    catch{throw new Error('链接含有无效的转义字符，请重新复制。');}
    if (/^type=(?:player|editor)&/i.test(body))body=body.slice(body.indexOf('&')+1);
  }
  const parts=body.replace(/\/$/,'').split('/');
  if(!/^yinyang(?:_(?:play|edit))?$/i.test(parts[0]))
    throw new Error('仅支持「阴阳」题目（yinyang），这个链接不是阴阳。');
  if(parts.length!==4||!/^\d+$/.test(parts[1])||!/^\d+$/.test(parts[2]))
    throw new Error('链接应包含「阴阳 / 列数 / 行数 / 盘面编码」。');
  const cols=Number(parts[1]),rows=Number(parts[2]),size=cols*rows;
  if(rows<2||rows>40||cols<2||cols>40)throw new Error('盘面须为 2～40 行、2～40 列。');
  const packed=parts[3].toLowerCase();
  if(packed.length!==Math.ceil(size/3))throw new Error('链接编码长度和盘面尺寸不符，请重新复制完整链接。');
  if(!/^[0-9a-q]+$/.test(packed))throw new Error('链接编码有无效字符，只能包含 0–9 和 a–q。');
  // Standard Yin-Yang URLs store row-major triples, with zero-padding
  // in the low trits of the final base-27 character.
  const state=[];
  for(const ch of packed){
    const n=puzzlinkAlphabet.indexOf(ch);
    for(const d of [Math.floor(n/9),Math.floor(n/3)%3,n%3]) state.push('.WB'[d]);
  }
  if(state.slice(size).some(c=>c!=='.'))
    throw new Error('链接最后一组的补位不是空格，请重新复制完整链接。');
  return Array.from({length:rows},(_,r)=>state.slice(r*cols,(r+1)*cols).join(''));
}

export function parseBoard(input){
  const s = input.replace(/^\uFEFF/,'').trim();
  if(!s) throw new Error('请先输入盘面。');
  if(s.length>100000) throw new Error('盘面文本太大。');
  if(urlStart.test(s)||/^yinyang(?:_(?:play|edit))?\//i.test(s))return parsePuzzlink(s);
  let data, dims=null;
  if(s[0]==='['||s[0]==='{'){
    const j=JSON.parse(s);
    data=Array.isArray(j)?j:j?.rows??j?.grid??j?.board;
    if(!Array.isArray(data)) throw new Error('JSON 应为行数组，或包含 rows、grid、board 的对象。');
  }else{
    data=s.split(/\r?\n/).map(x=>x.trim()).filter(Boolean);
    if(/^\d+\s+\d+$/.test(data[0])){
      dims=data.shift().split(/\s+/).map(Number);
    }
  }
  const symbol=x=>{
    if(typeof x==='number') return x===1?'B':x===0?'W':x===-1?'.':'?';
    return ({'●':'B','⚫':'B','黑':'B','○':'W','⚪':'W','白':'W','·':'.','空':'.','_':'.','-':'.'})[x]??x.toUpperCase();
  };
  const rows=data.map(line=>{
    const v=typeof line==='string'?[...line.replace(/\s+/g,'')]:line;
    if(!Array.isArray(v)||v.some(c=>typeof c!=='string'&&typeof c!=='number')) throw new Error('每行应是文本或格子数组。');
    return v.map(symbol).join('');
  });
  if(rows.length<2||rows.length>40||!rows[0]||rows[0].length<2||rows[0].length>40)
    throw new Error('盘面须为 2～40 行、2～40 列。');
  if(rows.some(row=>row.length!==rows[0].length||!/^[BW.]+$/.test(row)))
    throw new Error('各行长度必须一致，只可用 B、W、. 或 ●、○、·。');
  if(dims&&(dims[0]!==rows.length||dims[1]!==rows[0].length))
    throw new Error('首行的尺寸和实际盘面不符。');
  return rows;
}
export const boardText = rows=>rows.length+' '+rows[0].length+'\n'+rows.join('\n')+'\n';
