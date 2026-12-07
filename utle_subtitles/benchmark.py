"""Sequential local parameter sweep; never changes server or GOLDEN defaults."""
import argparse
import hashlib
import itertools
import json
from pathlib import Path
import subprocess
import sys
import wave
from .evaluation import evaluate


def digest(path):
    h=hashlib.sha256()
    with open(path,'rb') as f:
        for block in iter(lambda:f.read(1024*1024),b''): h.update(block)
    return h.hexdigest()


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--audio',type=Path,required=True);p.add_argument('--reference',type=Path,required=True)
    p.add_argument('--out',type=Path,required=True);p.add_argument('--lang',default='es')
    p.add_argument('--models',nargs='+',choices=['small','medium'],default=['small'])
    p.add_argument('--thresholds',nargs='+',type=int,default=[10,6,3]);p.add_argument('--repeats',type=int,default=1)
    a=p.parse_args()
    if a.repeats<1 or any(x<0 for x in a.thresholds): p.error('Invalid sweep')
    from .audio_source import validate_wave
    validate_wave(a.audio)
    with wave.open(str(a.audio),'rb') as f: duration=f.getnframes()/f.getframerate()
    if duration>=3850: p.error('Audio exceeds safe limit for current 3900s server session')
    a.out.mkdir(parents=True,exist_ok=False)
    manifest=dict(audio=str(a.audio.resolve()),reference=str(a.reference.resolve()),audio_sha256=digest(a.audio),reference_sha256=digest(a.reference),duration=duration,lang=a.lang,commit=subprocess.check_output(['git','rev-parse','HEAD'],text=True).strip(),git_status=subprocess.check_output(['git','status','--short'],text=True))
    (a.out/'manifest.json').write_text(json.dumps(manifest,indent=2))
    results=[]
    for i,(model,threshold,repeat) in enumerate(itertools.product(a.models,a.thresholds,range(a.repeats)),1):
        folder=a.out/f'{i:03d}-{model}-t{threshold}-r{repeat+1}'; folder.mkdir()
        events=folder/'events.jsonl'
        cmd=[sys.executable,'run_subtitles.py','--port',str({'small':9090,'medium':9091}[model]),'--model',model,'--lang',a.lang,'--source','file','--audio-file',str(a.audio),'--mode','progressive','--agreement','2','--context-seconds','7','--silence-seconds','5','--reading-min-seconds','2.5','--target-cps','14','--same-output-threshold',str(threshold),'--presentation-stats','--events-jsonl',str(events),'--transcript',str(folder/'transcript.txt')]
        (folder/'command.json').write_text(json.dumps(cmd,indent=2))
        print(f'Trial {i}: {model}, threshold={threshold}',flush=True)
        record=dict(model=model,threshold=threshold,repeat=repeat+1,trial=folder.name)
        try:
            with (folder/'console.log').open('w') as log:
                subprocess.run(cmd,stdout=log,stderr=subprocess.STDOUT,check=True,timeout=duration+90)
            report=evaluate(events,a.reference,expected_seconds=duration)
            if not report['complete'] or not report['clean_end'] or report['model']!=model: raise ValueError('Incomplete or mismatched run')
            (folder/'evaluation.json').write_text(json.dumps(report,ensure_ascii=False,indent=2))
            record.update(reward=report['reward'],chrf_proxy=report['chrf_proxy'],p95=report['latency_audio_clock']['p95'])
        except (OSError,ValueError,subprocess.SubprocessError) as exc:
            record['error']=str(exc)
        results.append(record)
        (a.out/'results.json').write_text(json.dumps(results,indent=2))
    ranking=sorted((r for r in results if 'reward' in r),key=lambda r:r['reward'],reverse=True)
    (a.out/'ranking.json').write_text(json.dumps(ranking,indent=2))
    print(json.dumps(ranking,indent=2))
    if not ranking: raise SystemExit(1)

if __name__=='__main__': main()
