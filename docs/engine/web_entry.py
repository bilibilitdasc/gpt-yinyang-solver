"""Small JSON adapter for the existing v4 Python engine."""
import json
from yinyang import Config, load_patterns, run


def solve_json(request):
    req = json.loads(request)
    rows = req['rows']
    if not (2 <= len(rows) <= 40 and 2 <= len(rows[0]) <= 40
            and all(len(row) == len(rows[0]) and set(row) <= set('BW.') for row in rows)):
        raise ValueError('盘面尺寸或字符无效')
    cfg = Config(mode=req['mode'], goal=req['goal'], trial=req['trial'],
                 max_level=req['level'], timeout=req['timeout'],
                 limit=req['limit'], top=6, probe_level=int(req.get('probe_level',2)),
                 probe_steps=int(req.get('probe_steps',0)))
    if cfg.trial not in ('none','look','common','dfs','hybrid') or not 1<=cfg.probe_level<=7 or cfg.probe_steps<0:
        raise ValueError('试探配置无效')
    rough, witnesses, summary = run(rows, load_patterns(cfg.max_clues), cfg,
                                    'dfs' if req['verify'] else None)
    m = len(rows[0])
    def grid(values):
        return [''.join('WB'[v] if v >= 0 else '.' for v in values[i*m:(i+1)*m])
                for i in range(len(rows))]
    # Reuse the recorded single-layer probes, never recursive search traces.
    def event(e):
        data={k:e[k] for k in ('application','rule','tier','kind','row','col',
                'colour','cells','different','pattern','exit_pattern','window','block',
                'local_models','premises','known_premises','trial_cell','trial_id',
                'impossible_colour','clue_count','colour_required','component',
                'inside_same_colour','outside_same_colour','anchor','relation_path') if k in e}
        if e.get('rule')=='direct_edge_colour' and 'edge' in e:
            filled=(e['row']-1)*m+e['col']-1
            data['known_premises']=[i for i in rough.edges[e['edge']][:2] if i!=filled]
        return data
    steps=[event(e) for e in rough.log if 'application' in e] if cfg.mode=='score' else []
    active_trials={e['trial_id'] for e in steps if e.get('trial_id')}
    trials=[dict(id=t['id'],cell=t['cell'],
                 branches=[{**b,'steps':[event(e) for e in b['steps'] if e.get('rule')!='trial_assumption']}
                           for b in t['branches']])
            for t in rough.trial_log if t['id'] in active_trials]
    summary.pop('applications',None)
    return json.dumps(dict(summary=summary,derived=grid(rough.cells),
                           solutions=[grid(v) for v in witnesses],steps=steps,trials=trials),ensure_ascii=False)


def solve_gate_json(request):
    """The scores always use the original givens, and only after proving unique."""
    from time import monotonic
    import gate_engine
    from board import Board
    from browser_cnf import BrowserModel
    from prelude import classify_hybrid
    begin=monotonic()
    req=json.loads(request)
    board=Board(tuple(req['rows']))
    actual_model=gate_engine.Model
    gate_engine.Model=BrowserModel
    try:
        gate=classify_hybrid(board,gate_engine.Options(req['timeout']))
    finally:
        gate_engine.Model=actual_model
    raw=gate['status']
    status={'unknown_zero':'unknown','unknown_one':'uniqueness_unknown'}.get(raw,raw)
    unproved=raw.startswith('unknown')
    witnesses=gate['witnesses']
    grade=None
    steps=[]
    if gate['allow_followup'] and req['mode']=='score':
        remain=req['timeout']-(monotonic()-begin)
        if remain>0:
            policy=req.get('trial','look') if req.get('trial','look') in ('none','common','look') else 'look'
            grade=json.loads(solve_json(json.dumps({**req,'trial':policy,'goal':'one','verify':False,'limit':0,'timeout':remain})))
            if grade['summary']['solved'] and grade['solutions'][0]!=witnesses[0]:
                raise RuntimeError('逻辑评分结果与已验证的唯一解不同')
            steps=grade['steps']
    score=grade['summary'] if grade else {}
    diff=gate['differing_cells']
    summary=dict(status=status, stop_reason='time' if unproved else None, goal='unique', mode=req['mode'],
                 solutions_found=len(witnesses), route=gate['route'], prelude=gate['prelude'],
                 sat_checks=gate['sat_checks'], differing_count=len(diff),
                 seconds=monotonic()-begin, difficulty_state=score.get('difficulty_state',
                   'not_requested' if req['mode']!='score' else 'skipped_gate' if not gate['allow_followup'] else 'unknown'),
                 difficulty=score.get('difficulty'), scoring_policy=score.get('scoring_policy'),
                 unknown_cells=score.get('unknown_cells',sum(r.count('.') for r in board.rows)),
                 exhausted=raw in ('unique','unsat'))
    return json.dumps(dict(summary=summary,derived=grade['derived'] if grade else board.rows,
                           solutions=witnesses,steps=steps,trials=grade['trials'] if grade else []),ensure_ascii=False)
