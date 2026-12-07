"""Offline reference evaluation. No model downloads or GPU dependencies."""
import argparse
from collections import Counter
from dataclasses import dataclass
import json
import math
from pathlib import Path
import re
from statistics import median
import unicodedata


@dataclass(frozen=True)
class Cue:
    start: float
    end: float
    text: str


def timestamp(value):
    h, m, s = value.replace(',', '.').split(':')
    return int(h)*3600 + int(m)*60 + float(s)


def read_srt(path):
    cues = []
    for block in re.split(r'\n\s*\n', Path(path).read_text(encoding='utf-8-sig').strip()):
        lines = block.splitlines()
        i = next((i for i, line in enumerate(lines) if '-->' in line), None)
        if i is None:
            raise ValueError('Invalid SRT block')
        a, b = lines[i].split('-->')
        cue = Cue(timestamp(a.strip()), timestamp(b.strip().split()[0]),
                  re.sub(r'<[^>]+>', '', ' '.join(lines[i+1:])).strip())
        if not 0 <= cue.start < cue.end or not cue.text:
            raise ValueError('Invalid SRT cue')
        cues.append(cue)
    if not cues:
        raise ValueError('Empty reference')
    return sorted(cues, key=lambda c: c.start)


def normalized(text):
    return ' '.join(re.findall(r'\w+', unicodedata.normalize('NFKC', text).casefold()))


def chrf(ref, hyp):
    """Character n-gram F2 proxy (1–6, whitespace removed; not SacreBLEU)."""
    ref, hyp = normalized(ref).replace(' ', ''), normalized(hyp).replace(' ', '')
    if not ref or not hyp:
        return 0.0
    scores = []
    for n in range(1, 7):
        r = Counter(ref[i:i+n] for i in range(len(ref)-n+1))
        h = Counter(hyp[i:i+n] for i in range(len(hyp)-n+1))
        if not r and not h:
            continue
        match = sum((r & h).values())
        p = match / max(1, sum(h.values()))
        q = match / max(1, sum(r.values()))
        scores.append(5*p*q/(4*p+q) if p+q else 0)
    return sum(scores)/len(scores)


def percentile(values, p):
    ordered = sorted(values)
    x = (len(ordered)-1)*p
    lo, hi = math.floor(x), math.ceil(x)
    return ordered[lo] + (ordered[hi]-ordered[lo])*(x-lo)


def union(intervals):
    merged = []
    for a,b in sorted(intervals):
        if merged and a <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(b, merged[-1][1]))
        else:
            merged.append((a,b))
    return merged


def evaluate(events, reference, *, expected_seconds=None, offset=0):
    refs = read_srt(reference)
    finals, latencies = [], []
    session = None
    sent = 0.0
    snapshots = 0
    clean_end = False
    for line in Path(events).read_text(encoding='utf-8').splitlines():
        e = json.loads(line)
        audio = float(e['audio_sent'])
        if not math.isfinite(audio) or audio < sent-0.001:
            raise ValueError('Invalid audio clock')
        sent = max(sent, audio)
        if e['kind'] == 'session':
            if session is not None:
                raise ValueError('Multiple sessions')
            session = e
        elif e['kind'] == 'session_end':
            clean_end = e.get('status') == 'complete'
        elif e['kind'] == 'snapshot':
            snapshots += 1
        elif e['kind'] == 'final':
            a,b = float(e['start']),float(e['end'])
            if not 0 <= a <= b <= audio+0.5 or not e['text'].strip():
                raise ValueError('Invalid final event')
            finals.append(Cue(a+offset,b+offset,e['text']))
            latencies.append(audio-b)
    if session is None or not finals:
        raise ValueError('Missing session or final events')
    finals.sort(key=lambda c: (c.start,c.end))
    # Group neighboring reference and hypothesis intervals by overlap. Each cue
    # belongs to exactly one component; unaligned cues remain separate.
    nodes = sorted([(c.start,c.end,0,c.text) for c in refs]+[(c.start,c.end,1,c.text) for c in finals])
    groups = []
    for a,b,side,t in nodes:
        if not groups or a >= groups[-1]['end']:
            groups.append(dict(start=a,end=b,reference=[],hypothesis=[]))
        g=groups[-1]; g['end']=max(g['end'],b)
        g['reference' if side==0 else 'hypothesis'].append(t)
    for g in groups:
        g['reference']=' '.join(g['reference']); g['hypothesis']=' '.join(g['hypothesis'])
        g['chrf_proxy']=chrf(g['reference'],g['hypothesis'])
    ru=union((c.start,c.end) for c in refs); hu=union((c.start,c.end) for c in finals)
    covered=sum(max(0,min(b,d)-max(a,c)) for a,b in ru for c,d in hu)
    coverage=covered/sum(b-a for a,b in ru)
    quality=chrf(' '.join(c.text for c in refs),' '.join(c.text for c in finals))
    p95=percentile(latencies,.95)
    complete=expected_seconds is not None and abs(sent-expected_seconds)<=0.5 and session.get('source')=='file'
    # Provisional objective only; coverage is temporal, not semantic recall.
    score=100*(.65*quality+.20*coverage+.15*max(0,1-max(0,p95)/10))
    return dict(model=session.get('model'),source=session.get('source'),audio_sent=sent,
                expected_seconds=expected_seconds,complete=complete,clean_end=clean_end,offset=offset,
                references=len(refs),finals=len(finals),snapshots=snapshots,
                chrf_proxy=quality,temporal_coverage=coverage,latency_audio_clock=dict(
                    median=median(latencies),p95=p95,max=max(latencies),negative=sum(x<0 for x in latencies)),
                reward=score if complete else None,groups=groups)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--events',required=True);p.add_argument('--reference',required=True)
    p.add_argument('--expected-seconds',type=float);p.add_argument('--offset',type=float,default=0)
    p.add_argument('--output',type=Path)
    a=p.parse_args(); result=evaluate(a.events,a.reference,expected_seconds=a.expected_seconds,offset=a.offset)
    if a.output:
        with a.output.open('x',encoding='utf-8') as f: json.dump(result,f,ensure_ascii=False,indent=2)
    print(json.dumps({k:v for k,v in result.items() if k!='groups'},indent=2))

if __name__=='__main__': main()
